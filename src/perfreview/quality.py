"""Quality gates. An 'error' stops the load, so a bad run never replaces good data."""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from .schema import DATA_TABLES

PERSONAL = {"player", "player_name", "name", "birth_date", "date_of_birth", "height_ft",
            "height_in", "weight_lb", "nationality", "email"}


@dataclass
class Check:
    check_name: str
    severity: str
    passed: bool
    detail: str


def run_checks(t: dict[str, pd.DataFrame], config: dict) -> list[Check]:
    checks: list[Check] = []

    def add(name, passed, detail, severity="error"):
        checks.append(Check(name, severity, bool(passed), str(detail)[:400]))

    matches, shots, rows, reports = (t[k] for k in (
        "sb_matches", "sb_shots", "sb_team_match", "fifa_team_match"))

    expected = {table.name: {c.name for c in table.columns} for table in DATA_TABLES}
    odd = {n: sorted(set(f.columns) ^ expected[n]) for n, f in t.items() if set(f.columns) ^ expected[n]}
    add("columns_match_schema", not odd, odd or "All tables hold exactly the approved columns")
    leaked = {n: sorted(set(f.columns) & PERSONAL) for n, f in t.items() if set(f.columns) & PERSONAL}
    add("no_personal_columns", not leaked, leaked or "No names, birth dates or body measurements")
    empty = [n for n, f in t.items() if f.empty]
    add("no_empty_tables", not empty, empty or f"{sum(map(len, t.values())):,} rows in {len(t)} tables")

    dupes = {table.name: int(t[table.name].duplicated([c.name for c in table.primary_key]).sum())
             for table in DATA_TABLES}
    add("primary_keys_unique", not any(dupes.values()), dupes)
    add("two_teams_per_match", (rows.groupby("match_id").size() == 2).all()
        and rows["match_id"].nunique() == len(matches), f"{len(matches)} matches")
    add("shot_ranges", shots["xg"].between(0, 1).all() and shots["x"].between(0, 120.5).all()
        and shots["y"].between(-0.5, 80.5).all(), f"{len(shots):,} shots inside the pitch, xG 0 to 1")

    goals = shots.groupby(["match_id", "team"])["is_goal"].sum().add(
        rows.set_index(["match_id", "team"])["own_goals_for"], fill_value=0)
    wrong = [m.match_id for m in matches.itertuples()
             if goals.get((m.match_id, m.home_team), 0) != m.home_score
             or goals.get((m.match_id, m.away_team), 0) != m.away_score]
    add("goals_equal_official_score", not wrong,
        wrong or f"Shots plus own goals equal the final score in all {len(matches)} matches")
    drift = shots["is_goal"].sum() / shots["xg"].sum() - 1
    add("xg_is_calibrated", abs(drift) < 0.05,
        f"{shots['is_goal'].sum()} goals from {shots['xg'].sum():.0f} xG ({drift:+.1%})", "warning")
    known = set()
    for r in t["international_results"].itertuples():
        # The same match can be a day apart between sources because of time zones, or list the teams the other way.
        for day in (pd.Timestamp(r.match_date) + pd.Timedelta(days=d) for d in (-1, 0, 1)):
            key = (day.strftime("%Y-%m-%d"), r.gender)
            known |= {(*key, r.home_team, r.away_team, r.home_score, r.away_score),
                      (*key, r.away_team, r.home_team, r.away_score, r.home_score)}
    unmatched = [m.match_id for m in matches.itertuples() if (
        m.match_date, m.gender, m.home_team, m.away_team, m.home_score, m.away_score) not in known]
    add("scores_agree_with_results_data", not unmatched,
        unmatched or f"All {len(matches)} matches have the same score in the results data")

    n = len(config["fifa_reports"]["files"])
    add("all_fifa_reports_parsed", len(reports) == 2 * n and reports[
        ["attempts", "on_target", "distance_km"]].notna().all().all(), f"{len(reports)} team rows from {n} reports")
    gap = (reports["distance_km"] - reports["distance_from_players_km"]).abs().max()
    add("fifa_player_sum_equals_team_distance", gap <= 0.1, f"Largest gap {gap:.2f} km")

    long = pd.concat([
        matches.rename(columns={f"{a}_team": "team", f"{a}_score": "sb_goals"})[
            ["match_id", "gender", "match_date", "team", "sb_goals"]] for a in ("home", "away")])
    both = reports.merge(long, on=["match_date", "gender", "team"]).merge(
        rows[["match_id", "team", "passes"]], on=["match_id", "team"], suffixes=("", "_sb"))
    add("fifa_and_statsbomb_agree_on_goals", len(both) and (both["goals"] == both["sb_goals"]).all(),
        f"{len(both) // 2} matches are in both sources and every score agrees")
    diff = (both["passes"] / both["passes_sb"] - 1).abs().max()
    add("fifa_and_statsbomb_agree_on_passes", diff < 0.10, f"Largest gap in passes {diff:.1%}", "warning")
    return checks


def gate(checks: list[Check]) -> None:
    failed = [c for c in checks if not c.passed and c.severity == "error"]
    if failed:
        raise RuntimeError("Load stopped by quality checks: " + "; ".join(
            f"{c.check_name} ({c.detail})" for c in failed))
