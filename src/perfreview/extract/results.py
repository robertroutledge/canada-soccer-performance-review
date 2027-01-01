"""Every senior international result since 2018, for the men's and women's game."""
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
FIRST_DAY = "2018-01-01"


def extract(config: dict) -> dict[str, pd.DataFrame]:
    frames = []
    for gender, url in URLS.items():
        raw = pd.read_csv(io.BytesIO(fetch(url, f"results/{gender}.csv")))
        raw = raw.dropna(subset=["home_score", "away_score"])
        raw = raw.rename(columns={"date": "match_date"})[
            ["match_date", "home_team", "away_team", "home_score", "away_score"]]
        frames.append(raw[raw["match_date"] >= FIRST_DAY].sort_values("match_date", kind="stable").assign(gender=gender))
    return {"international_results": pd.concat(frames, ignore_index=True)}
