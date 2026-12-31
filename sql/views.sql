-- Reporting views. Written to run unchanged on SQLite and on Azure SQL Database (T-SQL).
-- The analysis reads only these views, so the report's identity never needs table access.

DROP VIEW IF EXISTS v_match_summary;
DROP VIEW IF EXISTS v_match_side;
DROP VIEW IF EXISTS v_shot;
DROP VIEW IF EXISTS v_club_finishing;
DROP VIEW IF EXISTS v_club_player;
DROP VIEW IF EXISTS v_fifa;
DROP VIEW IF EXISTS v_last_run;
DROP VIEW IF EXISTS v_last_quality;

-- One row per team per match, with the strength gap from that team's side.
CREATE VIEW v_match_side AS
SELECT t.match_id, m.competition, m.season, m.gender, m.match_date, m.stage, t.team, t.opponent,
       t.minutes, t.own_goals_for, t.progressive_passes, t.progressive_carries, t.box_entries,
       t.pressures, t.high_pressures, t.ppda, t.passes, t.passes_completed,
       CASE WHEN t.team = m.home_team THEN m.home_score ELSE m.away_score END AS score_for,
       CASE WHEN t.team = m.home_team THEN m.away_score ELSE m.home_score END AS score_against,
       CASE WHEN t.team = m.home_team THEN m.home_elo + m.home_edge - m.away_elo
            ELSE m.away_elo - m.home_elo - m.home_edge END AS elo_gap
FROM sb_team_match t
JOIN sb_matches m ON m.match_id = t.match_id;

-- Every shot outside shoot-outs, with who it was against and the strength gap.
CREATE VIEW v_shot AS
SELECT s.event_id, s.match_id, s.team, v.opponent, v.gender, v.competition, v.season, v.match_date,
       v.elo_gap, s.player_id, s.minute, s.x, s.y, s.distance, s.angle, s.xg, s.outcome, s.is_goal,
       s.on_target, s.is_penalty, s.shot_type, s.play_pattern, s.body_part, s.technique,
       s.first_time, s.open_goal, s.under_pressure, s.blockers, s.nearest_defender,
       s.keeper_distance, s.keeper_to_goal, s.has_frame, s.end_y, s.end_z
FROM sb_shots s
JOIN v_match_side v ON v.match_id = s.match_id AND v.team = s.team;

-- Chances for and against per match, without penalties, scaled to 90 minutes.
CREATE VIEW v_match_summary AS
SELECT v.match_id, v.competition, v.season, v.gender, v.match_date, v.team, v.opponent, v.elo_gap,
       v.score_for, v.score_against,
       COALESCE(f.shots, 0) AS shots, COALESCE(f.goals, 0) AS goals, COALESCE(f.on_target, 0) AS on_target,
       COALESCE(f.xg, 0) AS xg_for, COALESCE(a.xg, 0) AS xg_against,
       (COALESCE(f.xg, 0) - COALESCE(a.xg, 0)) * 90.0 / v.minutes AS xg_difference_90
FROM v_match_side v
LEFT JOIN (SELECT match_id, team, COUNT(*) AS shots, SUM(is_goal) AS goals, SUM(on_target) AS on_target,
                  SUM(xg) AS xg
           FROM sb_shots WHERE is_penalty = 0 GROUP BY match_id, team) f
       ON f.match_id = v.match_id AND f.team = v.team
LEFT JOIN (SELECT match_id, team, SUM(xg) AS xg
           FROM sb_shots WHERE is_penalty = 0 GROUP BY match_id, team) a
       ON a.match_id = v.match_id AND a.team = v.opponent;

CREATE VIEW v_club_finishing AS
SELECT gender, league, player_group, players, shots, shots_on_target, goals, xgoals, xplace FROM club_finishing;

CREATE VIEW v_club_player AS
SELECT player_id, SUM(shots) AS shots, SUM(shots_on_target) AS shots_on_target, SUM(goals) AS goals,
       SUM(xgoals) AS xgoals
FROM club_player_finishing GROUP BY player_id;

CREATE VIEW v_fifa AS
SELECT a.match_date, a.gender, a.tournament, a.team, a.opponent, a.goals, b.goals AS goals_against,
       a.xg, a.attempts, a.on_target, b.attempts AS attempts_against, b.on_target AS on_target_against,
       a.distance_km, b.distance_km AS distance_against_km, a.high_speed_km,
       b.high_speed_km AS high_speed_against_km, a.line_breaks, b.line_breaks AS line_breaks_against
FROM fifa_team_match a
JOIN fifa_team_match b ON b.match_date = a.match_date AND b.gender = a.gender AND b.team = a.opponent;

CREATE VIEW v_last_run AS
SELECT run_id, started_at, finished_at, rows_loaded, code_version, source_fingerprint
FROM pipeline_run
WHERE status = 'succeeded'
  AND finished_at = (SELECT MAX(finished_at) FROM pipeline_run WHERE status = 'succeeded');

CREATE VIEW v_last_quality AS
SELECT q.check_name, q.severity, q.passed, q.detail
FROM quality_result q
JOIN v_last_run r ON r.run_id = q.run_id;
