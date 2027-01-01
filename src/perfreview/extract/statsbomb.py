"""StatsBomb open data: match list, shots and team-level match metrics.

Events are read one match at a time and reduced to the columns the analysis uses,
so about 1.6 GB of JSON becomes a few megabytes of tables.
"""
from __future__ import annotations

import gzip
import json
import math
from concurrent.futures import ProcessPoolExecutor

import pandas as pd

from ..common import CACHE, fetch

BASE = "https://raw.githubusercontent.com/statsbomb/open-data/master/data"
GOAL = (120.0, 40.0)
POSTS = ((120.0, 36.0), (120.0, 44.0))
ON_TARGET = {"Goal", "Saved", "Saved to Post"}
DEAD_BALL_PASSES = {"Corner", "Free Kick", "Throw-in", "Goal Kick", "Kick Off"}
DEFENSIVE_ACTIONS = {"Interception", "Foul Committed"}


def clean_team(name: str) -> str:
    """Return the plain country name: "Canada Women's", "Cameroon W" and "WNT Finland" lose their labels."""
    name = name.removeprefix("WNT ")
    for suffix in (" Women's", " Women", " W"):
        if name.endswith(suffix):
            return name[: -len(suffix)]
    return name


def distance_to_goal(x: float, y: float) -> float:
    return math.hypot(GOAL[0] - x, GOAL[1] - y)


def is_progressive(start, end) -> bool:
    """Starts beyond the team's own 40% of the pitch and ends at least 25% closer to goal."""
    return start[0] >= 48 and distance_to_goal(*end[:2]) <= 0.75 * distance_to_goal(*start[:2])


def won_ball(event) -> bool:
    """A loose ball recovered, a pass intercepted or a tackle won, with the ball kept."""
    kind = event["type"]["name"]
    if kind == "Ball Recovery":
        return not event.get("ball_recovery", {}).get("recovery_failure", False)
    detail = event.get(kind.lower(), {})
    won = detail.get("outcome", {}).get("name") in ("Won", "Success", "Success In Play")
    return won and (kind == "Interception" or kind == "Duel" and detail["type"]["name"] == "Tackle")


def in_box(x: float, y: float) -> bool:
    return x >= 102 and 18 <= y <= 62


def goal_angle(x: float, y: float) -> float:
    """Angle in degrees that the goal mouth takes up from the shot location."""
    a = math.atan2(POSTS[0][1] - y, POSTS[0][0] - x)
    b = math.atan2(POSTS[1][1] - y, POSTS[1][0] - x)
    return math.degrees(abs(b - a))


def _inside_cone(p, shot) -> bool:
    """Is point p inside the triangle formed by the shot and the two posts?"""
    def side(a, b, c):
        return (a[0] - c[0]) * (b[1] - c[1]) - (b[0] - c[0]) * (a[1] - c[1])
    d = [side(p, shot, POSTS[0]), side(p, POSTS[0], POSTS[1]), side(p, POSTS[1], shot)]
    return not (min(d) < 0 < max(d))


def parse_shot(event: dict, match_id: int) -> dict:
    shot = event["shot"]
    x, y = event["location"][:2]
    blockers, keeper, nearest = 0, None, None
    for p in shot.get("freeze_frame", []):
        if p["teammate"]:
            continue
        if p["position"]["name"] == "Goalkeeper":
            keeper = p["location"]
            continue
        gap = math.hypot(p["location"][0] - x, p["location"][1] - y)
        nearest = gap if nearest is None else min(nearest, gap)
        blockers += _inside_cone(p["location"], (x, y))
    end = shot["end_location"] + [None]
    return dict(
        event_id=event["id"], match_id=match_id, team=clean_team(event["team"]["name"]),
        player_id=event["player"]["id"], player=event["player"]["name"],
        period=event["period"], minute=event["minute"], x=x, y=y,
        distance=distance_to_goal(x, y), angle=goal_angle(x, y),
        xg=shot["statsbomb_xg"], outcome=shot["outcome"]["name"],
        is_goal=int(shot["outcome"]["name"] == "Goal"),
        on_target=int(shot["outcome"]["name"] in ON_TARGET),
        is_penalty=int(shot["type"]["name"] == "Penalty"),
        shot_type=shot["type"]["name"], play_pattern=event["play_pattern"]["name"],
        body_part=shot["body_part"]["name"], technique=shot["technique"]["name"],
        first_time=int(shot.get("first_time", False)),
        open_goal=int(shot.get("open_goal", False)),
        under_pressure=int(event.get("under_pressure", False)),
        blockers=blockers, nearest_defender=nearest,
        keeper_distance=None if keeper is None else math.hypot(keeper[0] - x, keeper[1] - y),
        keeper_to_goal=None if keeper is None else distance_to_goal(*keeper[:2]),
        has_frame=int(bool(shot.get("freeze_frame"))),
        end_y=end[1], end_z=end[2],
    )


def parse_match(args) -> tuple[list[dict], list[dict]]:
    """Return (shots, two team rows) for one match. Penalty shoot-outs are left out."""
    match_id, teams = args
    path = CACHE / "statsbomb" / f"{match_id}.json.gz"
    if path.exists():
        events = json.loads(gzip.decompress(path.read_bytes()))
    else:
        raw = fetch(f"{BASE}/events/{match_id}.json")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(gzip.compress(raw, 5))
        events = json.loads(raw)
    events = [e for e in events if e["period"] <= 4]

    minutes = 0.0
    for period in {e["period"] for e in events}:
        h, m, s = max(e["timestamp"] for e in events if e["period"] == period).split(":")
        minutes += int(h) * 60 + int(m) + float(s) / 60

    keys = ("own_goals_for passes passes_completed progressive_passes progressive_carries "
            "box_entries crosses final_third_passes pressures high_pressures counterpressures "
            "high_regains buildup_passes high_def_actions").split()
    rows = {t: dict.fromkeys(keys, 0) for t in teams}
    shots = []
    for e in events:
        kind, team = e["type"]["name"], clean_team(e["team"]["name"])
        r, loc = rows[team], e.get("location")
        if kind == "Shot":
            shots.append(parse_shot(e, match_id))
        elif kind == "Own Goal For":
            r["own_goals_for"] += 1
        elif kind == "Pass":
            p = e["pass"]
            end, done = p["end_location"], "outcome" not in p
            open_play = p.get("type", {}).get("name") not in DEAD_BALL_PASSES
            r["passes"] += 1
            r["passes_completed"] += done
            r["final_third_passes"] += loc[0] >= 80
            r["crosses"] += bool(open_play and p.get("cross"))
            r["buildup_passes"] += loc[0] < 72          # own 60%: the other side's pressing area
            if done and open_play:
                r["progressive_passes"] += is_progressive(loc, end)
                r["box_entries"] += in_box(*end) and not in_box(*loc[:2])
        elif kind == "Carry":
            end = e["carry"]["end_location"]
            r["progressive_carries"] += is_progressive(loc, end) and math.dist(loc[:2], end[:2]) >= 5
            r["box_entries"] += in_box(*end) and not in_box(*loc[:2])
        elif kind == "Pressure":
            r["pressures"] += 1
            r["high_pressures"] += loc[0] >= 80
            r["counterpressures"] += bool(e.get("counterpress"))
        r["high_regains"] += bool(loc) and loc[0] >= 80 and won_ball(e)
        if loc and loc[0] >= 48 and (
            kind in DEFENSIVE_ACTIONS or kind == "Duel" and e["duel"]["type"]["name"] == "Tackle"
        ):
            r["high_def_actions"] += 1
    a, b = teams
    out = []
    for team, opponent in ((a, b), (b, a)):
        r = rows[team]
        r["ppda"] = rows[opponent]["buildup_passes"] / max(r["high_def_actions"], 1)
        out.append(dict(match_id=match_id, team=team, opponent=opponent, minutes=minutes, **r))
    return shots, out


def extract(config: dict, workers: int = 4) -> dict[str, pd.DataFrame]:
    names = {(c["competition_id"], c["season_id"]): c
             for c in json.loads(fetch(f"{BASE}/competitions.json", "statsbomb/competitions.json"))}
    matches = []
    for c in config["statsbomb"]["competitions"]:
        cid, sid = c["competition_id"], c["season_id"]
        meta = names[(cid, sid)]
        for m in json.loads(fetch(f"{BASE}/matches/{cid}/{sid}.json", f"statsbomb/matches_{cid}_{sid}.json")):
            matches.append(dict(
                match_id=m["match_id"], competition=meta["competition_name"], season=meta["season_name"],
                gender=meta["competition_gender"], match_date=m["match_date"],
                stage=m["competition_stage"]["name"],
                home_team=clean_team(m["home_team"]["home_team_name"]),
                away_team=clean_team(m["away_team"]["away_team_name"]),
                home_score=m["home_score"], away_score=m["away_score"]))
    jobs = [(m["match_id"], (m["home_team"], m["away_team"])) for m in matches]
    shots, team_rows = [], []
    with ProcessPoolExecutor(workers) as pool:
        for s, t in pool.map(parse_match, jobs, chunksize=4):
            shots += s
            team_rows += t
    return {"sb_matches": pd.DataFrame(matches), "sb_shots": pd.DataFrame(shots),
            "sb_team_match": pd.DataFrame(team_rows)}
