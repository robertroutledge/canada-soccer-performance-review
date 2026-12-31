"""Table definitions. The same code creates them in SQLite and in Azure SQL Database."""
from sqlalchemy import (CheckConstraint, Column, Float, ForeignKey, Integer, MetaData, String,
                        Table, Unicode)

metadata = MetaData()


def _f(*names):
    return [Column(n, Float) for n in names]


def _i(*names):
    return [Column(n, Integer, nullable=False) for n in names]


def _team(name, **kw):
    return Column(name, Unicode(60), nullable=False, **kw)


pipeline_run = Table(
    "pipeline_run", metadata,
    Column("run_id", String(36), primary_key=True),
    Column("started_at", String(32), nullable=False), Column("finished_at", String(32)),
    Column("status", String(20), nullable=False), Column("code_version", String(40)),
    Column("rows_loaded", Integer), Column("source_fingerprint", String(64)))

quality_result = Table(
    "quality_result", metadata,
    Column("run_id", String(36), ForeignKey("pipeline_run.run_id"), primary_key=True),
    Column("check_name", String(80), primary_key=True),
    Column("severity", String(10), nullable=False), Column("passed", Integer, nullable=False),
    Column("detail", Unicode(400)))

sb_matches = Table(
    "sb_matches", metadata,
    Column("match_id", Integer, primary_key=True, autoincrement=False),
    Column("competition", Unicode(60), nullable=False), Column("season", String(10), nullable=False),
    Column("gender", String(6), CheckConstraint("gender IN ('male','female')"), nullable=False),
    Column("match_date", String(10), nullable=False), Column("stage", String(40)),
    _team("home_team"), _team("away_team"), *_i("home_score", "away_score"),
    *_f("home_elo", "away_elo", "home_edge"))

sb_shots = Table(
    "sb_shots", metadata,
    Column("event_id", String(36), primary_key=True),
    Column("match_id", Integer, ForeignKey("sb_matches.match_id"), nullable=False, index=True),
    _team("team"), *_i("player_id", "period", "minute"),
    *_f("x", "y", "distance", "angle"),
    Column("xg", Float, CheckConstraint("xg >= 0 AND xg <= 1"), nullable=False),
    Column("outcome", String(20), nullable=False),
    *_i("is_goal", "on_target", "is_penalty"),
    Column("shot_type", String(20)), Column("play_pattern", String(30)),
    Column("body_part", String(20)), Column("technique", String(20)),
    *_i("first_time", "open_goal", "under_pressure", "blockers"),
    *_f("nearest_defender", "keeper_distance", "keeper_to_goal"), *_i("has_frame"),
    *_f("end_y", "end_z"))

sb_team_match = Table(
    "sb_team_match", metadata,
    Column("match_id", Integer, ForeignKey("sb_matches.match_id"), primary_key=True, autoincrement=False),
    _team("team", primary_key=True), _team("opponent"), *_f("minutes"),
    *_i("own_goals_for", "passes", "passes_completed", "progressive_passes", "progressive_carries",
        "box_entries", "pressures", "high_pressures", "buildup_passes", "high_def_actions"),
    *_f("ppda"))

international_results = Table(
    "international_results", metadata,
    Column("result_id", Integer, primary_key=True, autoincrement=False),
    Column("gender", String(6), nullable=False), Column("match_date", String(10), nullable=False),
    _team("home_team"), _team("away_team"), *_f("home_score", "away_score", "home_elo", "away_elo"),
    *_i("home_edge"))

fifa_team_match = Table(
    "fifa_team_match", metadata,
    Column("match_date", String(10), primary_key=True), Column("gender", String(6), primary_key=True),
    _team("team", primary_key=True), _team("opponent"), Column("tournament", String(30), nullable=False),
    *_f("goals", "xg", "attempts", "on_target", "passes", "passes_completed", "line_breaks",
        "final_third_receptions", "pressures", "forced_turnovers", "distance_km",
        "distance_from_players_km", "high_speed_km", "sprint_km"), *_i("players"))

club_finishing = Table(
    "club_finishing", metadata,
    Column("league", String(10), primary_key=True), Column("player_group", String(12), primary_key=True),
    Column("gender", String(6), nullable=False), *_i("players"),
    *_f("shots", "shots_on_target", "goals", "xgoals", "xplace"))

club_player_finishing = Table(
    "club_player_finishing", metadata,
    Column("player_id", Integer, primary_key=True, autoincrement=False),
    Column("league", String(10), primary_key=True),
    *_f("shots", "shots_on_target", "goals", "xgoals", "xplace"))

# Parents first. Loading deletes in reverse order.
DATA_TABLES = [sb_matches, sb_shots, sb_team_match, international_results, fifa_team_match,
               club_finishing, club_player_finishing]
