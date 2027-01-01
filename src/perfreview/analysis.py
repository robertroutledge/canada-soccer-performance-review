"""Read the SQL views and shape them for the page. It organizes the sources' own numbers and adds none of its own."""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from .common import RESULTS
from .db import query

# What each side of a match record holds. The page text defines every one of these.
MEASURES = ("shots", "shots_in_box", "on_target", "xg", "np_xg", "set_piece_xg", "passes", "passes_completed",
            "progressive_passes", "progressive_carries", "box_entries", "crosses", "final_third_passes",
            "line_breaks", "pressures", "high_pressures", "counterpressures", "high_regains", "ppda",
            "distance_km", "high_speed_km", "sprint_km")
TOURNAMENTS = {"FIFA World Cup": "World Cup", "Women's World Cup": "World Cup"}


def tournament_name(name: str) -> str:
    """One name for a tournament across providers, without the year."""
    name = name[5:] if name[:4].isdigit() else name
    return TOURNAMENTS.get(name, name)


def match_records(rows: pd.DataFrame, team: str) -> list[dict]:
    """One entry per match, with the team and its opponent side by side."""
    key = ["match_date", "gender", "team"]
    sides = rows.set_index(key)
    if sides.index.duplicated().any():
        raise RuntimeError("A team has two records for one match")
    out = []
    for r in rows[rows["team"] == team].sort_values("match_date").itertuples():
        other = sides.loc[(r.match_date, r.gender, r.opponent)]
        out.append(dict(
            date=r.match_date, gender=r.gender, year=int(r.season), tournament=tournament_name(r.tournament),
            opponent=r.opponent, goals=int(r.goals), goals_against=int(r.goals_against),
            counts_from=r.counts_from,
            team={m: getattr(r, m) for m in MEASURES}, other={m: other[m] for m in MEASURES}))
    return out


def source_overlap(rows: pd.DataFrame) -> dict:
    """Where both providers covered a match: how far apart are they at most?"""
    both = rows[(rows["counts_from"] == "StatsBomb") & rows["fifa_goals"].notna()]
    gap = {m: (both[f"fifa_{m}"] - both[m]).abs() for m in ("goals", "shots", "on_target", "passes", "crosses")}
    return dict(matches=len(both) // 2, goals=int(gap["goals"].max()), shots=int(gap["shots"].max()),
                on_target=int(gap["on_target"].max()), passes=int(gap["passes"].max()),
                crosses=int(gap["crosses"].max()), passes_share=float((gap["passes"] / both["passes"]).max()),
                lower_passes=int((both["fifa_passes"] < both["passes"]).sum()),
                higher_crosses=int((both["fifa_crosses"] > both["crosses"]).sum()), team_rows=len(both))


def round_floats(value, digits=4):
    if isinstance(value, dict):
        return {k: round_floats(v, digits) for k, v in value.items()}
    if isinstance(value, list):
        return [round_floats(v, digits) for v in value]
    if isinstance(value, (float, np.floating)):
        return None if np.isnan(value) else round(float(value), digits)
    return value.item() if isinstance(value, np.generic) else value


def run(engine, config: dict) -> dict:
    team = config["team"]
    rows = query(engine, "SELECT * FROM v_record WHERE team = :team OR opponent = :team "
                         "ORDER BY match_date, team", team=team)
    results = query(engine, "SELECT COUNT(*) AS matches, MIN(match_date) AS first_day FROM v_result WHERE team = :team",
                    team=team)
    leagues = query(engine, "SELECT COUNT(DISTINCT league) AS n FROM v_club_finishing")

    result = dict(
        team=team, records=match_records(rows, team), overlap=source_overlap(rows),
        results=dict(matches=int(results["matches"][0]), since=results["first_day"][0][:4]),
        club_leagues=int(leagues["n"][0]),
        quality=query(engine, "SELECT * FROM v_last_quality ORDER BY check_name").to_dict("records"),
        run=query(engine, "SELECT * FROM v_last_run").to_dict("records")[0])
    result = round_floats(result)
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "summary.json").write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n")
    return result
