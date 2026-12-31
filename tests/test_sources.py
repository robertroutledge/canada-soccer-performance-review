"""Parsing rules, on small invented examples. No provider data is stored in this repo."""
import pandas as pd
import pytest

from perfreview.extract import asa, fifa, results, statsbomb as sb


def test_team_names_are_cleaned():
    for raw, clean in [("Canada Women's", "Canada"), ("Cameroon W", "Cameroon"), ("WNT Finland", "Finland"),
                       ("Wales", "Wales")]:
        assert sb.clean_team(raw) == clean


def test_progressive_pass_rule():
    assert sb.is_progressive([60, 40], [80, 40])            # 60 yards out to 40
    assert not sb.is_progressive([60, 40], [70, 40])        # not a quarter closer
    assert not sb.is_progressive([40, 40], [90, 40])        # starts too deep


def test_goal_angle_and_cone():
    assert sb.goal_angle(108, 40) == pytest.approx(36.87, abs=0.01)
    assert sb._inside_cone((114, 40), (108, 40))
    assert not sb._inside_cone((114, 50), (108, 40))


REPORT = """
Northland 2 - 1 Southland
Group A - Match 1
05 June 2030
Match Summary - Key Statistics
  1.49   xG (Expected Goals)   0.76
  13 (4)  Attempts at Goal (On Target)  8 (3)
  412 (316)  Total Passes (Complete)  279 (186)
  21.0 km  Total Distance Covered  10.0 km
Physical Data                     Northland
 9   Ana DE EXAMPLE    10000.0  4000.0  4000.0  1000.0  600.0  400.0  50  20  30.1
10   Bo SAMPLE         11000.0  4000.0  5000.0  1000.0  700.0  300.0  50.0  20.0  31.2
Physical Data                     Southland
 1   Cy INVENTED       10000.0  5000.0  4000.0   500.0  500.0    0    40  0  24.9
"""


def test_fifa_report_is_read_and_summed_to_team_level():
    north, south = fifa.parse_report(REPORT)
    assert (north["goals"], south["goals"]) == (2, 1)
    assert (north["xg"], north["attempts"], north["on_target"]) == (1.49, 13, 4)
    assert north["match_date"] == "2030-06-05"
    assert north["distance_from_players_km"] == north["distance_km"] == 21
    assert north["high_speed_km"] == pytest.approx(2.0)
    assert south["players"] == 1
    assert not any("SAMPLE" in str(v) for v in north.values()), "player names must not leave the parser"


def test_missing_zeros_are_restored_only_when_the_zones_add_up():
    assert fifa.speed_zones([100, 60, 30, 10, 14, 1, 22.8]) == [100, 60, 30, 10, 0, 0]
    assert fifa.speed_zones([100, 50, 30, 10, 6, 4, 20, 5, 30.1]) == [100, 50, 30, 10, 6, 4]
    assert fifa.speed_zones([100, 1, 2, 3, 4, 5]) is None


def test_club_and_country_names_match():
    assert asa.same_player("Tani Oluwaseyi", "Tanitoluwa Oluwaseyi")
    assert asa.same_player("Cloe Lacasse", "Cloé Zoé Eyja Lacasse")
    assert not asa.same_player("Jonathan Osorio", "Jonathan David")
    assert not asa.same_player("Quinn", "Rebecca Quinn"), "one name is not enough to be sure"


def test_elo_uses_only_earlier_results():
    games = pd.DataFrame([
        dict(date="2020-01-01", home_team="A", away_team="B", home_score=3, away_score=0,
             tournament="Friendly", neutral=True),
        dict(date="2020-02-01", home_team="A", away_team="B", home_score=0, away_score=0,
             tournament="Friendly", neutral=False)])
    h = results.elo_history(games)
    assert h.loc[0, "home_elo"] == h.loc[0, "away_elo"] == 1500
    assert h.loc[1, "home_elo"] > 1500 > h.loc[1, "away_elo"]
    assert h.loc[1, "home_elo"] + h.loc[1, "away_elo"] == pytest.approx(3000)
