"""Every senior international result since 1872, turned into an Elo strength rating."""
from __future__ import annotations

import io

import pandas as pd

from ..common import fetch

URLS = {
    "male": "https://raw.githubusercontent.com/martj42/international_results/master/results.csv",
    "female": "https://raw.githubusercontent.com/martj42/womens-international-results/master/results.csv",
}
# StatsBomb and FIFA spellings -> spellings in the results data
ALIASES = {
    "Korea Republic": "South Korea", "Côte d'Ivoire": "Ivory Coast", "Congo DR": "DR Congo",
    "Cape Verde Islands": "Cape Verde", "USA": "United States",
}
HOME_ADVANTAGE = 100


def k_factor(tournament: str) -> int:
    name = tournament.lower()
    if "friendly" in name:
        return 20
    if "qualif" in name or "nations league" in name:
        return 40
    if "world cup" in name or "olympic" in name:
        return 60
    return 50


def expected_score(diff: float) -> float:
    return 1 / (1 + 10 ** (-diff / 400))


def elo_history(results: pd.DataFrame) -> pd.DataFrame:
    """Rating of both teams BEFORE each match, so no rating uses the result it helps explain."""
    rating: dict[str, float] = {}
    rows = []
    for r in results.sort_values("date", kind="stable").itertuples():
        home, away = rating.get(r.home_team, 1500.0), rating.get(r.away_team, 1500.0)
        edge = 0 if r.neutral else HOME_ADVANTAGE
        rows.append((r.date, r.home_team, r.away_team, r.home_score, r.away_score, home, away, edge))
        margin = abs(r.home_score - r.away_score)
        weight = 1 if margin <= 1 else 1.5 if margin == 2 else (11 + margin) / 8
        actual = 0.5 if margin == 0 else float(r.home_score > r.away_score)
        change = k_factor(r.tournament) * weight * (actual - expected_score(home + edge - away))
        rating[r.home_team], rating[r.away_team] = home + change, away - change
    return pd.DataFrame(rows, columns=["match_date", "home_team", "away_team", "home_score",
                                       "away_score", "home_elo", "away_elo", "home_edge"])


def extract(config: dict) -> dict[str, pd.DataFrame]:
    frames = []
    for gender, url in URLS.items():
        raw = pd.read_csv(io.BytesIO(fetch(url, f"results/{gender}.csv")))
        raw = raw.dropna(subset=["home_score", "away_score"])
        raw["neutral"] = raw["neutral"].astype(str).str.upper().eq("TRUE")
        history = elo_history(raw)
        # Older matches only warm the ratings up. Keep what the analysis can join to.
        frames.append(history[history["match_date"] >= "2018-01-01"].assign(gender=gender))
    return {"international_results": pd.concat(frames, ignore_index=True)}
