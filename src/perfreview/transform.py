"""Join the sources and strip anything the review does not need."""
from __future__ import annotations

import pandas as pd

from .extract import asa, fifa, results, statsbomb


def standard_team(name: str, gender: str) -> str:
    """One spelling per country across StatsBomb, FIFA and the results data."""
    name = results.ALIASES.get(name, name)
    return "China" if name == "China PR" and gender == "female" else name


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
