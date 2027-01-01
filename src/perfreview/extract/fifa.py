"""FIFA Training Centre post-match summary reports (PDF).

Privacy and terms: the PDFs hold physical data for each player. They are read in memory,
summed to team level and checked against FIFA's own team total. No player-level physical
data is stored, and neither the PDFs nor their tables are republished.
"""
from __future__ import annotations

import re
from pathlib import Path

import pandas as pd
import pypdfium2

from ..common import fetch

NUM = r"(\d[\d.]*)"
PAIR = NUM + r"(?:\s*\((\d+)\))?"
STATS = {
    "goals": r"Goals", "xg": r"xG \(Expected Goals\)",
    "attempts": r"Attempts at Goal \(On Target\)", "passes": r"Total Passes \(Complete\)",
    "crosses": r"Crosses",
    "line_breaks": r"Completed Line Breaks", "final_third_receptions": r"Receptions in the Final Third",
    "pressures": r"Defensive Pressures Applied \(Direct Pressures\)",
    "forced_turnovers": r"Forced Turnovers",
}
TITLE = re.compile(r"^\s*(\S.*?)\s+(\d+)\s*-\s*(\d+)\s+(\S.*?)\s*$", re.M)
DATE = re.compile(r"(\d{1,2} [A-Z][a-z]+ \d{4})")
PLAYER = re.compile(r"^\s*(\d{1,2})\s+(\D+?)\s+((?:\d+(?:\.\d+)?\s+){4,8}\d+(?:\.\d+)?)\s*$", re.M)


def pdf_text(body: bytes) -> str:
    document = pypdfium2.PdfDocument(body)
    try:
        pages = [page.get_textpage().get_text_range() for page in document]
    finally:
        document.close()
    return "\n".join(pages).replace("\r\n", "\n")


def speed_zones(values: list[float]) -> list[float] | None:
    """Total distance and five speed zones for one player.

    Some reports draw zeros apart from their row, so a row can be short. The zones must add up to
    the total: once they do, whatever is missing is zero. A row that never adds up is not a player.
    FIFA rounds each zone, so the sum can be a metre or so out.
    """
    if len(values) == 9:
        return values[:6] if abs(sum(values[1:6]) - values[0]) <= 5 else None
    total, zones = values[0], []
    for value in values[1:6]:
        zones.append(value)
        if abs(sum(zones) - total) <= 2:
            return [total, *zones, *[0.0] * (5 - len(zones))]
    return None


def parse_report(text: str) -> tuple[dict, dict]:
    """Return one dict per team from the text of a match report."""
    title = TITLE.search(text)
    teams = [title.group(1), title.group(4)]
    date = pd.to_datetime(DATE.search(text).group(1), format="%d %B %Y").strftime("%Y-%m-%d")
    out = tuple(dict(match_date=date, team=t, opponent=o) for t, o in (teams, teams[::-1]))
    start = text.index("Key Statistics")
    block = text[start:start + 6000]
    for key, label in STATS.items():
        hit = re.search(PAIR + r"\s+" + label + r"\s+" + PAIR, block)
        for side, row in enumerate(out):
            row[key] = float(hit.group(1 + 2 * side)) if hit else None
            if key in ("attempts", "passes"):
                extra = hit.group(2 + 2 * side) if hit else None
                row[{"attempts": "on_target", "passes": "passes_completed"}[key]] = (
                    float(extra) if extra else None)
    # 2026 can print the score on the team line, so the title is the authority for goals.
    out[0]["goals"], out[1]["goals"] = float(title.group(2)), float(title.group(3))
    km = re.search(NUM + r" km\s+Total Distance Covered\s+" + NUM + " km", block)
    for side, row in enumerate(out):
        row["distance_km"] = float(km.group(1 + side))

    # Physical tables: one per team, in title order.
    tables = re.split(r"^\s*Physical Data\b.*$", text, flags=re.M)[1:]
    for row, table in zip(out, tables):
        found = (speed_zones([float(v) for v in m.group(3).split()]) for m in PLAYER.finditer(table))
        players = [p for p in found if p]
        row["players"] = len(players)
        row["distance_from_players_km"] = sum(p[0] for p in players) / 1000
        row["high_speed_km"] = sum(p[4] + p[5] for p in players) / 1000   # zones 4 and 5
        row["sprint_km"] = sum(p[5] for p in players) / 1000              # zone 5
    return out


def extract(config: dict) -> dict[str, pd.DataFrame]:
    settings, rows = config["fifa_reports"], []
    for gender, tournament, path in settings["files"]:
        body = fetch(f"{settings['base']}/{path}", f"fifa/{Path(path).name}")
        for row in parse_report(pdf_text(body)):
            rows.append(dict(tournament=tournament, gender=gender, **row))
    return {"fifa_team_match": pd.DataFrame(rows)}
