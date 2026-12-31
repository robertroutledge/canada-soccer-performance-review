"""The question: is Canada's shortfall in front of goal finishing, chance quality or luck?

Each shot is followed through three steps, and every step is compared with what the other
teams in the same tournaments would have done with the same shots:

    chance created (xG)  ->  shot on target and well placed (post-shot xG)  ->  goal

Canada's own shots are never used to train the models that judge Canada.
"""
from __future__ import annotations

import json
import warnings

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import log_loss, roc_auc_score
from sklearn.model_selection import GroupKFold, cross_val_predict
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import PolynomialFeatures, StandardScaler

from .common import RESULTS, ROOT
from .db import query

SEED = 20261231
SIMULATIONS = 100_000
SHOT_MAP = ROOT / "data" / "shot_map.json"
SHRINK_XG = 20.0      # club xG at which a player's own record counts as much as the average


def simulate(probabilities, rng) -> np.ndarray:
    """Totals from replaying the shots many times, each going in with its own probability."""
    p = np.asarray(probabilities, float)
    total = np.zeros(SIMULATIONS, dtype=int)
    for value in p:
        total += rng.random(SIMULATIONS) < value
    return total


def prepare_shots(shots: pd.DataFrame) -> pd.DataFrame:
    s = shots[shots["is_penalty"] == 0].copy()
    s["header"] = (s["body_part"] == "Head").astype(int)
    s["women"] = (s["gender"] == "female").astype(int)
    s["direct_free_kick"] = (s["shot_type"] == "Free Kick").astype(int)
    s["in_box"] = ((s["x"] >= 102) & s["y"].between(18, 62)).astype(int)
    s["blocked"] = (s["outcome"] == "Blocked").astype(int)
    s["logit_xg"] = np.log(s["xg"] / (1 - s["xg"]))
    s["set_piece"] = s["play_pattern"].isin(["From Corner", "From Free Kick", "From Throw In"]).astype(int)
    s["volley"] = s["technique"].isin(["Volley", "Half Volley"]).astype(int)
    s["wide_of_centre"] = (s["end_y"] - 40).abs()
    # Distance to the keeper and nearest defender is missing on ~2% of shots with no freeze frame.
    for column in ("nearest_defender", "keeper_distance", "keeper_to_goal"):
        s[column] = s[column].fillna(s[column].median())
    return s.reset_index(drop=True)


def fit_models(s: pd.DataFrame, team: str) -> tuple[pd.DataFrame, dict]:
    """Add own_xg, p_on_target and post_shot_xg columns. Returns out-of-sample quality too."""
    s, others = s.copy(), (s["team"] != team).to_numpy()
    groups = s["match_id"].to_numpy()
    folds, report = GroupKFold(5), {}

    def fit(name, model, columns, target, rows):
        """Cross-validate by match on the other teams, then score everyone."""
        train = rows & others
        x, y = s[columns].to_numpy(float), s[target].to_numpy()
        held_out = cross_val_predict(model, x[train], y[train], groups=groups[train], cv=folds,
                                     method="predict_proba")[:, 1]
        report[name] = dict(shots=int(train.sum()), auc=roc_auc_score(y[train], held_out),
                            log_loss=log_loss(y[train], held_out),
                            predicted=float(held_out.sum()), actual=int(y[train].sum()))
        out = np.zeros(len(s))
        out[rows] = model.fit(x[train], y[train]).predict_proba(x[rows])[:, 1]
        return out

    everything = np.ones(len(s), bool)
    trees = dict(max_depth=3, learning_rate=0.05, random_state=SEED)
    s["own_xg"] = fit("own_xg", HistGradientBoostingClassifier(max_iter=200, min_samples_leaf=60, **trees), [
        "distance", "angle", "blockers", "nearest_defender", "keeper_distance", "keeper_to_goal",
        "under_pressure", "first_time", "open_goal", "header", "volley", "direct_free_kick",
        "set_piece", "women"], "is_goal", everything)
    s["p_on_target"] = fit("on_target", make_pipeline(StandardScaler(), LogisticRegression()), [
        "logit_xg", "distance", "blockers", "under_pressure", "first_time", "header",
        "direct_free_kick", "women", "elo_gap"], "on_target", everything)
    s["end_height"] = s["end_z"].fillna(s["end_z"].median())
    s["post_shot_xg"] = fit("post_shot_xg", HistGradientBoostingClassifier(max_iter=120, min_samples_leaf=40, **trees), [
        "logit_xg", "wide_of_centre", "end_height", "distance", "keeper_to_goal", "open_goal", "women"],
        "is_goal", (s["on_target"] == 1).to_numpy())
    y, sb = s.loc[others, "is_goal"], s.loc[others, "xg"]
    report["statsbomb_xg"] = dict(shots=int(others.sum()), auc=roc_auc_score(y, sb), log_loss=log_loss(y, sb),
                                  predicted=float(sb.sum()), actual=int(y.sum()))
    return s, report


def split_with_other_models(s: pd.DataFrame, team: str) -> dict:
    """Does "most of the gap comes before the keeper" depend on the model? Try two other kinds."""
    columns = ["logit_xg", "wide_of_centre", "end_height", "distance", "keeper_to_goal", "open_goal", "women"]
    hit, ours = s[s["on_target"] == 1], s[s["team"] == team]
    others, scored = hit[hit["team"] != team], ours["is_goal"].sum()
    out = {}
    for name, model in (
            ("logistic", make_pipeline(StandardScaler(), PolynomialFeatures(2), LogisticRegression(C=0.3, max_iter=2000))),
            ("random_forest", RandomForestClassifier(400, min_samples_leaf=15, random_state=SEED))):
        model.fit(others[columns].to_numpy(float), others["is_goal"])
        value = model.predict_proba(hit.loc[hit["team"] == team, columns].to_numpy(float))[:, 1].sum()
        out[name] = (ours["xg"].sum() - value) / (ours["xg"].sum() - scored)
    return out


def profile(d: pd.DataFrame) -> dict:
    """The shape of a set of shots."""
    return dict(shots=len(d), xg=d["xg"].sum(), goals=int(d["is_goal"].sum()), xg_per_shot=d["xg"].mean(),
                on_target=int(d["on_target"].sum()), on_target_rate=d["on_target"].mean(),
                blocked_rate=d["blocked"].mean(),
                wide_rate=d["outcome"].isin(["Off T", "Wayward"]).mean(),
                outside_box_rate=1 - d["in_box"].mean(), under_pressure_rate=d["under_pressure"].mean(),
                distance=d["distance"].mean(), header_rate=d["header"].mean())


def shot_journey(d: pd.DataFrame, rng) -> dict:
    """How many goals were expected at each step, and how likely the result was by chance."""
    goals, on_target = int(d["is_goal"].sum()), int(d["on_target"].sum())
    xg, post = d["xg"].sum(), d["post_shot_xg"].sum()
    return dict(shots=len(d), xg=xg, own_xg=d["own_xg"].sum(), post_shot_xg=post, goals=goals,
                lost_before_keeper=xg - post, lost_at_keeper=post - goals,
                share_before_keeper=(xg - post) / (xg - goals) if xg != goals else None,
                on_target=on_target, expected_on_target=d["p_on_target"].sum(),
                p_goals_or_fewer=float((simulate(d["xg"], rng) <= goals).mean()),
                p_goals_or_fewer_own_xg=float((simulate(d["own_xg"], rng) <= goals).mean()),
                p_on_target_or_fewer=float((simulate(d["p_on_target"], rng) <= on_target).mean()))


def team_accuracy(s: pd.DataFrame, minimum: int = 50) -> pd.DataFrame:
    """Shots on target against expectation for every team, in standard errors."""
    g = s.assign(variance=s["p_on_target"] * (1 - s["p_on_target"])).groupby(["gender", "team"]).agg(
        shots=("xg", "size"), xg=("xg", "sum"), goals=("is_goal", "sum"), on_target=("on_target", "sum"),
        expected=("p_on_target", "sum"), variance=("variance", "sum")).reset_index()
    g = g[g["shots"] >= minimum].copy()
    g["score"] = (g["on_target"] - g["expected"]) / np.sqrt(g["variance"])
    g["gap_points"] = 100 * (g["on_target"] - g["expected"]) / g["shots"]
    return g.sort_values("score").drop(columns="variance").reset_index(drop=True)


def opponent_adjusted(summary: pd.DataFrame, team: str, genders) -> dict:
    """Did the team create and concede what a side of its strength should against those opponents?"""
    out = {}
    for gender in genders:
        d = summary[summary["gender"] == gender]
        rest, ours = d[d["team"] != team], d[d["team"] == team]
        slope, intercept = np.polyfit(rest["elo_gap"], rest["xg_difference_90"], 1)
        spread = (rest["xg_difference_90"] - slope * rest["elo_gap"] - intercept).std(ddof=2)
        expected = slope * ours["elo_gap"] + intercept
        out[gender] = dict(matches=len(ours), elo_gap=ours["elo_gap"].mean(),
                           actual=ours["xg_difference_90"].mean(), expected=expected.mean(),
                           standard_error=spread / np.sqrt(len(ours)),
                           correlation=float(np.corrcoef(rest["elo_gap"], rest["xg_difference_90"])[0, 1]),
                           score_for=int(ours["score_for"].sum()), score_against=int(ours["score_against"].sum()))
    return out


def club_record(s: pd.DataFrame, clubs: pd.DataFrame, players: pd.DataFrame, team: str, genders) -> dict:
    """How do the players who took these shots finish for their clubs?"""
    out = {}
    for gender in genders:
        main = {"male": "mls", "female": "nwsl"}[gender]
        rows = clubs[clubs["league"] == main].set_index("player_group")
        league, nationals = rows.loc["league"], rows.loc["nationals"]
        baseline = league["goals"] / league["xgoals"]
        took = s[(s["team"] == team) & (s["gender"] == gender)].groupby("player_id")["xg"].sum()
        known = players.set_index("player_id").reindex(took.index).dropna()
        found = len(known) > 0
        # Small club samples are pulled towards the league average.
        rating = (known["goals"] + SHRINK_XG * baseline) / (known["xgoals"] + SHRINK_XG)
        weight = took.reindex(known.index)
        out[gender] = dict(
            league=main.upper(), nationals_shots=int(nationals["shots"]), nationals_goals=int(nationals["goals"]),
            nationals_xg=nationals["xgoals"], nationals_ratio=nationals["goals"] / nationals["xgoals"],
            league_ratio=baseline, shooters=len(took), shooters_found=len(known),
            xg_covered=weight.sum() / took.sum(), shooters_goals=int(known["goals"].sum()),
            shooters_xg=known["xgoals"].sum(), shooters_ratio=known["goals"].sum() / known["xgoals"].sum() if found else None,
            weighted_ratio=float((rating * weight).sum() / weight.sum()) if found else None)
    return out


def fifa_check(f: pd.DataFrame, team: str, check: dict | None) -> dict:
    """The later World Cup, from a second provider: did the pattern continue?"""
    ours = f[f["team"] == team].sort_values("match_date")

    def total(d):
        return dict(matches=len(d), attempts=int(d["attempts"].sum()), on_target=int(d["on_target"].sum()),
                    on_target_rate=d["on_target"].sum() / d["attempts"].sum(), goals=int(d["goals"].sum()),
                    xg=None if d["xg"].isna().any() else d["xg"].sum(),
                    distance_km=d["distance_km"].mean(), distance_against_km=d["distance_against_km"].mean(),
                    high_speed_km=d["high_speed_km"].mean(), high_speed_against_km=d["high_speed_against_km"].mean(),
                    ran_further=int((d["distance_km"] > d["distance_against_km"]).sum()),
                    ran_faster=int((d["high_speed_km"] > d["high_speed_against_km"]).sum()),
                    opponents_on_target_rate=d["on_target_against"].sum() / d["attempts_against"].sum())
    groups = {f"{g}_{t.split()[0]}": total(d) for (g, t), d in ours.groupby(["gender", "tournament"])}
    if check:
        rows = ours[ours["gender"] == check["gender"]]
        early, late = (rows[rows["tournament"] == check[k]] for k in ("early", "late"))
        label = f"{check['gender']}_{check['late'].split()[0]}_without_{check['without'].lower()}"
        groups[label] = total(late[late["opponent"] != check["without"]])
        a, b = groups[label], total(early)
        # Two-sided permutation test: is the change in accuracy bigger than reshuffling would give?
        rng = np.random.default_rng(SEED)
        hits = np.r_[np.ones(a["on_target"] + b["on_target"]),
                     np.zeros(a["attempts"] + b["attempts"] - a["on_target"] - b["on_target"])]
        gaps = []
        for _ in range(20_000):
            rng.shuffle(hits)
            gaps.append(abs(hits[:a["attempts"]].mean() - hits[a["attempts"]:].mean()))
        groups["accuracy_change_p"] = float(
            (np.array(gaps) >= abs(a["on_target_rate"] - b["on_target_rate"]) - 1e-12).mean())
    return groups


def shots_to_confirm(seen: float, expected: float) -> int:
    """Shots needed for an 80% chance of confirming a gap this size (two-sided, 5% level)."""
    top = 1.96 * np.sqrt(expected * (1 - expected)) + 0.84 * np.sqrt(seen * (1 - seen))
    return int(np.ceil((top / (expected - seen)) ** 2))


def round_floats(value, digits=4):
    if isinstance(value, dict):
        return {k: round_floats(v, digits) for k, v in value.items()}
    if isinstance(value, list):
        return [round_floats(v, digits) for v in value]
    if isinstance(value, (float, np.floating)):
        return None if np.isnan(value) else round(float(value), digits)
    return value.item() if isinstance(value, np.generic) else value


def run(engine, config: dict) -> dict:
    warnings.filterwarnings("ignore", category=FutureWarning)
    team, rng = config["team"], np.random.default_rng(SEED)
    raw = query(engine, "SELECT * FROM v_shot ORDER BY event_id")
    summary = query(engine, "SELECT * FROM v_match_summary ORDER BY match_id, team")
    side = query(engine, "SELECT * FROM v_match_side WHERE team = :team OR opponent = :team "
                         "ORDER BY match_id, team", team=team)
    s, models = fit_models(prepare_shots(raw), team)
    ours, against = s[s["team"] == team], s[s["opponent"] == team]
    accuracy = team_accuracy(s)
    # A review can cover the men's team, the women's team or both.
    genders = [g for g in ("male", "female") if (ours["gender"] == g).any()]

    result = dict(team=team, simulations=SIMULATIONS, models=models, matches_total=int(summary["match_id"].nunique()),
                  shots_total=len(raw), journey={}, profiles={}, volume={})
    result["journey"]["both"] = shot_journey(ours, rng)
    for g in genders:
        result["journey"][g] = shot_journey(ours[ours["gender"] == g], rng)
        result["profiles"][g] = dict(
            canada=profile(ours[ours["gender"] == g]), opponents=profile(against[against["gender"] == g]),
            benchmark=profile(s[(s["gender"] == g) & (s["team"] != team)]))
        for label, d in (("canada", side[(side["team"] == team) & (side["gender"] == g)]),
                         ("opponents", side[(side["opponent"] == team) & (side["gender"] == g)])):
            result["volume"].setdefault(g, {})[label] = {
                k: int(d[k].sum()) for k in ("progressive_passes", "progressive_carries", "box_entries", "pressures")}
    pens = raw[(raw["is_penalty"] == 1) & (raw["team"] == team)]
    result["penalties"] = dict(taken=len(pens), scored=int(pens["is_goal"].sum()), xg=pens["xg"].sum())
    result["own_goals_for"] = int(side.loc[side["team"] == team, "own_goals_for"].sum())
    accuracy = accuracy.sort_values("gap_points").reset_index(drop=True)
    accuracy["is_team"] = (accuracy["team"] == team).astype(int)
    result["accuracy"] = accuracy.to_dict("records")
    result["accuracy_rank"] = {}
    for g in genders:
        order = accuracy.loc[accuracy["gender"] == g, "team"].tolist()
        # Teams with too few shots are measured but not ranked.
        result["accuracy_rank"][g] = dict(rank=order.index(team) + 1 if team in order else None, teams=len(order))
    result["opponent_adjusted"] = opponent_adjusted(summary, team, genders)
    result["club"] = club_record(s, query(engine, "SELECT * FROM v_club_finishing"),
                                 query(engine, "SELECT * FROM v_club_player"), team, genders)
    fifa = query(engine, "SELECT * FROM v_fifa ORDER BY match_date, team")
    result["fifa"] = fifa_check(fifa, team, config["fifa_reports"].get("later_check"))
    result["robustness"] = split_with_other_models(s, team)
    result["shots_to_confirm"] = shots_to_confirm(ours["on_target"].mean(), ours["p_on_target"].mean())
    result["quality"] = query(engine, "SELECT * FROM v_last_quality ORDER BY check_name").to_dict("records")
    result["run"] = query(engine, "SELECT * FROM v_last_run").to_dict("records")[0]

    result = round_floats(result)
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "summary.json").write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n")
    # StatsBomb's licence forbids redistributing the data, so single shots stay in the
    # git-ignored folder. Only the drawn chart and team totals are published.
    ours[["gender", "end_y", "end_z", "outcome"]].to_json(SHOT_MAP, orient="records")
    accuracy.round(3).to_csv(RESULTS / "team_accuracy.csv", index=False)
    summary[summary["team"] == team].round(3).to_csv(RESULTS / "match_summary.csv", index=False)
    return result
