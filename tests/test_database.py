"""The database rules: safe to rerun, all-or-nothing, and nothing personal gets in."""
import numpy as np
import pandas as pd
import pytest
import sqlglot
from sqlalchemy import text
from sqlalchemy.dialects import mssql
from sqlalchemy.schema import CreateTable

from perfreview import db, quality
from perfreview.schema import DATA_TABLES, metadata


def tiny_tables():
    match = dict(match_id=1, competition="Cup", season="2030", gender="male", match_date="2030-06-05",
                 stage="Final", home_team="A", away_team="B", home_score=1, away_score=0)
    shot = {c.name: 0 for c in metadata.tables["sb_shots"].columns} | dict(
        event_id="e1", match_id=1, team="A", x=108.0, y=40.0, xg=0.4, outcome="Goal", is_goal=1, on_target=1,
        shot_type="Open Play", play_pattern="Regular Play", body_part="Head", technique="Normal", end_z=np.nan)
    side = {c.name: 0 for c in metadata.tables["sb_team_match"].columns} | dict(match_id=1, minutes=90.0)
    report = {c.name: 0 for c in metadata.tables["fifa_team_match"].columns} | dict(
        match_date="2030-06-05", gender="male", tournament="Cup", distance_km=100.0,
        distance_from_players_km=100.0)
    return {
        "sb_matches": pd.DataFrame([match]), "sb_shots": pd.DataFrame([shot]),
        "sb_team_match": pd.DataFrame([side | dict(team="A", opponent="B"), side | dict(team="B", opponent="A")]),
        "international_results": pd.DataFrame([dict(
            result_id=1, gender="male", match_date="2030-06-05", home_team="A", away_team="B", home_score=1.0,
            away_score=0.0)]),
        "fifa_team_match": pd.DataFrame([report | dict(team="A", opponent="B", goals=1),
                                         report | dict(team="B", opponent="A", goals=0)]),
        "club_finishing": pd.DataFrame([dict(league="mls", player_group="league", gender="male", players=1,
                                             shots=1.0, shots_on_target=1.0, goals=1.0, xgoals=1.0, xplace=0.0)]),
        "club_player_finishing": pd.DataFrame([dict(player_id=1, league="mls", shots=1.0, shots_on_target=1.0,
                                                    goals=1.0, xgoals=1.0, xplace=0.0)])}


CONFIG = {"fifa_reports": {"files": [None]}}


@pytest.fixture
def engine(tmp_path):
    e = db.get_engine(tmp_path / "test.db")
    db.init_db(e)
    return e


def test_loading_twice_gives_the_same_data(engine):
    t = tiny_tables()
    first = db.load(engine, t, quality.run_checks(t, CONFIG))
    second = db.load(engine, t, quality.run_checks(t, CONFIG))
    assert first != second
    assert db.query(engine, "SELECT COUNT(*) AS n FROM sb_shots")["n"][0] == 1
    log = db.query(engine, "SELECT status, source_fingerprint FROM pipeline_run")
    assert list(log["status"]) == ["succeeded"] * 2 and log["source_fingerprint"].nunique() == 1


def test_rejected_data_leaves_the_last_good_load(engine):
    t = tiny_tables()
    db.load(engine, t, quality.run_checks(t, CONFIG))
    bad = tiny_tables()
    bad["sb_matches"].loc[0, "home_score"] = 4
    checks = quality.run_checks(bad, CONFIG)
    db.load(engine, bad, checks)
    with pytest.raises(RuntimeError, match="goals_equal_official_score"):
        quality.gate(checks)
    assert db.query(engine, "SELECT home_score FROM sb_matches")["home_score"][0] == 1
    assert "rejected" in set(db.query(engine, "SELECT status FROM pipeline_run")["status"])


def test_failed_write_rolls_everything_back(engine):
    t = tiny_tables()
    db.load(engine, t, quality.run_checks(t, CONFIG))
    bad = tiny_tables()
    bad["sb_shots"].loc[0, "match_id"] = 999         # breaks the foreign key half way through
    with pytest.raises(Exception):
        db.load(engine, bad, quality.run_checks(t, CONFIG))
    assert db.query(engine, "SELECT COUNT(*) AS n FROM sb_shots")["n"][0] == 1
    assert "failed" in set(db.query(engine, "SELECT status FROM pipeline_run")["status"])


def test_personal_data_is_refused():
    t = tiny_tables()
    t["sb_shots"]["player_name"] = "Someone"
    failed = {c.check_name for c in quality.run_checks(t, CONFIG) if not c.passed}
    assert {"no_personal_columns", "columns_match_schema"} <= failed
    stored = {c.name for table in DATA_TABLES for c in table.columns}
    assert not stored & quality.PERSONAL


def test_values_are_bound_not_pasted(engine):
    t = tiny_tables()
    db.load(engine, t, quality.run_checks(t, CONFIG))
    attack = "A'; DROP TABLE sb_shots; --"
    assert db.query(engine, "SELECT * FROM v_record WHERE team = :team", team=attack).empty
    assert len(db.query(engine, "SELECT * FROM v_record WHERE team = :team", team="A")) == 1


def test_a_score_that_differs_from_the_results_data_is_refused():
    t = tiny_tables()
    t["international_results"].loc[0, "away_score"] = 2.0
    failed = {c.check_name for c in quality.run_checks(t, CONFIG) if not c.passed and c.severity == "error"}
    assert "scores_agree_with_results_data" in failed


def test_one_record_per_team_and_match(engine):
    """Both providers cover this match. StatsBomb supplies the counts and FIFA the distance."""
    t = tiny_tables()
    db.load(engine, t, quality.run_checks(t, CONFIG))
    rows = db.query(engine, "SELECT * FROM v_record ORDER BY team")
    assert rows["team"].tolist() == ["A", "B"] and set(rows["counts_from"]) == {"StatsBomb"}
    assert rows["distance_km"].tolist() == [100.0, 100.0]


def test_a_new_column_rebuilds_the_tables_and_keeps_the_history(engine):
    t = tiny_tables()
    db.load(engine, t, quality.run_checks(t, CONFIG))
    with engine.begin() as connection:
        connection.execute(text("ALTER TABLE sb_team_match ADD COLUMN old_idea FLOAT"))
    db.init_db(engine)
    assert "old_idea" not in db.query(engine, "SELECT * FROM sb_team_match").columns
    assert len(db.query(engine, "SELECT * FROM pipeline_run")) == 1
    db.load(engine, t, quality.run_checks(t, CONFIG))
    assert len(db.query(engine, "SELECT * FROM v_record")) == 2


def test_sql_is_valid_for_azure():
    """Parses as T-SQL, so a mistake shows up here before a run on the real server."""
    for statement in db.view_statements():
        assert sqlglot.parse_one(statement, read="tsql", error_level=sqlglot.ErrorLevel.RAISE)
        assert " LIMIT " not in statement.upper()
    for table in metadata.sorted_tables:
        assert "CREATE TABLE" in str(CreateTable(table).compile(dialect=mssql.dialect()))


def test_azure_refuses_unexpected_servers(monkeypatch):
    monkeypatch.setenv("AZURE_SQL_SERVER", "evil.example.com")
    monkeypatch.setenv("AZURE_SQL_DATABASE", "x")
    with pytest.raises(ValueError):
        db.get_engine()
