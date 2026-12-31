"""Join the sources and strip anything the review does not need."""
from __future__ import annotations

import pandas as pd

from .extract import asa, fifa, results, statsbomb


def standard_team(name: str, gender: str) -> str:
    """One spelling per country across StatsBomb, FIFA and the results data."""
    name = results.ALIASES.get(name, name)
    return "China" if name == "China PR" and gender == "female" else name


def link_ratings(matches: pd.DataFrame, history: pd.DataFrame) -> pd.DataFrame:
    """Attach pre-match Elo ratings. Sources can differ by a day because of time zones."""
    flipped = history.rename(columns={
        "home_team": "away_team", "away_team": "home_team", "home_score": "away_score",
        "away_score": "home_score", "home_elo": "away_elo", "away_elo": "home_elo"})
    flipped = flipped.assign(home_edge=-history["home_edge"])
    both = pd.concat([history, flipped], ignore_index=True).drop(columns=["home_score", "away_score"])
    linked = []
    for shift in (0, 1, -1):
        day = pd.to_datetime(both["match_date"]) + pd.Timedelta(days=shift)
        linked.append(matches.merge(both.assign(match_date=day.dt.strftime("%Y-%m-%d")),
                                    on=["match_date", "gender", "home_team", "away_team"]))
    ratings = pd.concat(linked).drop_duplicates("match_id")[
        ["match_id", "home_elo", "away_elo", "home_edge"]]
    return matches.merge(ratings, on="match_id", how="left")


def build(config: dict) -> dict[str, pd.DataFrame]:
    """Run every extract and return the tables exactly as they will be stored."""
    team = config["team"]
    sb = statsbomb.extract(config)
    matches, shots, team_match = sb["sb_matches"], sb["sb_shots"], sb["sb_team_match"]
    gender = matches.set_index("match_id")["gender"]
    for column in ("home_team", "away_team"):
        matches[column] = [standard_team(t, g) for t, g in zip(matches[column], matches["gender"])]
    for frame, columns in ((shots, ["team"]), (team_match, ["team", "opponent"])):
        for column in columns:
            frame[column] = [standard_team(t, gender[m]) for t, m in zip(frame[column], frame["match_id"])]

    history = results.extract(config)["international_results"]
    matches = link_ratings(matches, history)

    ours = shots[shots["team"] == team]
    shooters = ours.assign(gender=ours["match_id"].map(gender))[["player_id", "player", "gender"]]
    club = asa.extract(config, shooters.drop_duplicates())

    reports = fifa.extract(config)["fifa_team_match"]
    for column in ("team", "opponent"):
        reports[column] = [standard_team(t, g) for t, g in zip(reports[column], reports["gender"])]

    history.insert(0, "result_id", range(1, len(history) + 1))

    # Data minimisation: names were needed only to match club records. They stop here.
    shots = shots.drop(columns=["player"])
    return {"sb_matches": matches, "sb_shots": shots, "sb_team_match": team_match,
            "international_results": history, "fifa_team_match": reports, **club}
