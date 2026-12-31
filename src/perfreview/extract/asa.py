"""American Soccer Analysis: how Canadians finish at club level.

Privacy: the API returns names, birth dates and body measurements. Only nationality and
the shot totals are used, and names are matched in memory. Nothing personal is stored.
"""
from __future__ import annotations

import json
import re
import unicodedata

import pandas as pd

from ..common import fetch

API = "https://app.americansocceranalysis.com/api/v1"
TOTALS = ["shots", "shots_on_target", "goals", "xgoals", "xplace"]


def name_tokens(name: str) -> frozenset[str]:
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return frozenset(re.findall(r"[a-z]+", text))


def same_player(club_name: str, full_name: str) -> bool:
    """Club data uses short names, StatsBomb full legal names.

    Every club token must appear in the full name, or be a 4+ letter start of one (Tani, Tanitoluwa).
    """
    short, full = name_tokens(club_name), name_tokens(full_name)
    return len(short) >= 2 and all(
        a in full or (len(a) >= 4 and any(b.startswith(a) for b in full)) for a in short)


def extract(config: dict, shooters: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """shooters: player_id, player, gender of everyone who took a shot for the reviewed team."""
    settings = config["club_finishing"]
    league_rows, player_rows = [], []
    for league in settings["leagues"]:
        def get(path, name):
            return json.loads(fetch(f"{API}/{league}/{path}", f"asa/{league}_{name}.json"))
        nationals = {p["player_id"]: p["player_name"] for p in get("players", "players")
                     if p.get("nationality") == settings["nationality"]}
        every = pd.DataFrame(get("players/xgoals", "xgoals")).set_index("player_id")[TOTALS]
        pens = pd.DataFrame(get("players/xgoals?shot_pattern=Penalty", "penalties")).set_index("player_id")[TOTALS]
        open_play = every.sub(pens, fill_value=0).clip(lower=0).assign(xplace=every["xplace"])
        gender = "female" if league in ("nwsl", "usls") else "male"
        for group, rows in (("league", open_play), ("nationals", open_play[open_play.index.isin(nationals)])):
            league_rows.append(dict(league=league, gender=gender, player_group=group,
                                    players=int((rows["shots"] > 0).sum()), **rows.sum().to_dict()))
        for pid, name in nationals.items():
            if pid not in open_play.index:
                continue
            for s in shooters[shooters["gender"] == gender].itertuples():
                if same_player(name, s.player):
                    player_rows.append(dict(player_id=int(s.player_id), league=league,
                                            **open_play.loc[pid].to_dict()))
    # The API's fourth decimal changes from call to call. One decimal keeps reruns identical.
    return {"club_finishing": pd.DataFrame(league_rows).round(1),
            "club_player_finishing": pd.DataFrame(player_rows).round(1)}
