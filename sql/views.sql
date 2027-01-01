-- Reporting views. Written to run unchanged on SQLite and on Azure SQL Database (T-SQL).
-- The analysis reads only these views, so the report's identity never needs table access.

DROP VIEW IF EXISTS v_record;
DROP VIEW IF EXISTS v_player_link;
DROP VIEW IF EXISTS v_team_shots;
DROP VIEW IF EXISTS v_result_year;
DROP VIEW IF EXISTS v_result;
DROP VIEW IF EXISTS v_shot;
DROP VIEW IF EXISTS v_match_side;
DROP VIEW IF EXISTS v_club_finishing;
DROP VIEW IF EXISTS v_match_summary;
DROP VIEW IF EXISTS v_club_player;
DROP VIEW IF EXISTS v_fifa;
DROP VIEW IF EXISTS v_last_run;
DROP VIEW IF EXISTS v_last_quality;

-- One row per team per match, with the score from that team's side.
CREATE VIEW v_match_side AS
SELECT t.match_id, m.competition, m.season, m.gender, m.match_date, m.stage, t.team, t.opponent,
       t.minutes, t.own_goals_for, t.progressive_passes, t.progressive_carries, t.box_entries,
       t.crosses, t.final_third_passes, t.pressures, t.high_pressures, t.counterpressures, t.high_regains,
       t.ppda, t.passes, t.passes_completed,
       CASE WHEN t.team = m.home_team THEN m.home_score ELSE m.away_score END AS score_for,
       CASE WHEN t.team = m.home_team THEN m.away_score ELSE m.home_score END AS score_against
FROM sb_team_match t
JOIN sb_matches m ON m.match_id = t.match_id;

-- Shot totals per team per match, penalties included and shoot-outs left out.
CREATE VIEW v_team_shots AS
SELECT match_id, team, COUNT(*) AS shots, SUM(on_target) AS on_target, SUM(xg) AS xg,
       SUM(CASE WHEN is_penalty = 0 THEN xg ELSE 0 END) AS np_xg,
       SUM(CASE WHEN is_penalty = 0 AND play_pattern IN ('From Corner', 'From Free Kick', 'From Throw In')
                THEN xg ELSE 0 END) AS set_piece_xg,
       SUM(CASE WHEN x >= 102 AND y BETWEEN 18 AND 62 THEN 1 ELSE 0 END) AS shots_in_box
FROM sb_shots GROUP BY match_id, team;

-- Every senior result from each team's side.
CREATE VIEW v_result AS
SELECT gender, match_date, home_team AS team, away_team AS opponent, home_score AS goals, away_score AS goals_against
FROM international_results
UNION ALL
SELECT gender, match_date, away_team AS team, home_team AS opponent, away_score AS goals, home_score AS goals_against
FROM international_results;

-- The single record: one row per team per match, whichever provider covered it.
-- Rule: StatsBomb supplies the counts where it covers the match, and FIFA supplies them where it
-- does not. Physical data always comes from FIFA. FIFA's own counts are kept beside StatsBomb's
-- so the two can be compared, and they are never mixed inside one match. Where the two definitions
-- are too far apart (crosses), only StatsBomb's count is used.
CREATE VIEW v_record AS
SELECT v.match_date, v.gender, v.season, v.competition AS tournament, v.team, v.opponent,
       'StatsBomb' AS counts_from, v.score_for AS goals, v.score_against AS goals_against,
       COALESCE(s.shots, 0) AS shots, COALESCE(s.on_target, 0) AS on_target, COALESCE(s.xg, 0) AS xg,
       COALESCE(s.np_xg, 0) AS np_xg, COALESCE(s.set_piece_xg, 0) AS set_piece_xg,
       COALESCE(s.shots_in_box, 0) AS shots_in_box,
       v.passes, v.passes_completed, v.progressive_passes, v.progressive_carries, v.box_entries, v.crosses,
       v.final_third_passes, v.pressures, v.high_pressures, v.counterpressures, v.high_regains, v.ppda,
       f.distance_km, f.high_speed_km, f.sprint_km, f.line_breaks,
       f.goals AS fifa_goals, f.attempts AS fifa_shots, f.on_target AS fifa_on_target, f.passes AS fifa_passes,
       f.crosses AS fifa_crosses
FROM v_match_side v
LEFT JOIN v_team_shots s ON s.match_id = v.match_id AND s.team = v.team
LEFT JOIN fifa_team_match f ON f.match_date = v.match_date AND f.gender = v.gender AND f.team = v.team
UNION ALL
SELECT f.match_date, f.gender, SUBSTRING(f.match_date, 1, 4) AS season, f.tournament, f.team, f.opponent,
       'FIFA' AS counts_from, f.goals, o.goals AS goals_against,
       f.attempts AS shots, f.on_target, f.xg, NULL AS np_xg, NULL AS set_piece_xg, NULL AS shots_in_box,
       f.passes, f.passes_completed, NULL AS progressive_passes, NULL AS progressive_carries, NULL AS box_entries,
       NULL AS crosses, NULL AS final_third_passes, NULL AS pressures, NULL AS high_pressures,
       NULL AS counterpressures, NULL AS high_regains, NULL AS ppda,
       f.distance_km, f.high_speed_km, f.sprint_km, f.line_breaks,
       f.goals AS fifa_goals, f.attempts AS fifa_shots, f.on_target AS fifa_on_target, f.passes AS fifa_passes,
       f.crosses AS fifa_crosses
FROM fifa_team_match f
JOIN fifa_team_match o ON o.match_date = f.match_date AND o.gender = f.gender AND o.team = f.opponent
WHERE NOT EXISTS (SELECT 1 FROM v_match_side v
                  WHERE v.match_date = f.match_date AND v.gender = f.gender AND v.team = f.team);

CREATE VIEW v_club_finishing AS
SELECT gender, league, player_group, players, shots, shots_on_target, goals, xgoals FROM club_finishing;

CREATE VIEW v_last_run AS
SELECT run_id, started_at, finished_at, rows_loaded, code_version, source_fingerprint
FROM pipeline_run
WHERE status = 'succeeded'
  AND finished_at = (SELECT MAX(finished_at) FROM pipeline_run WHERE status = 'succeeded');

CREATE VIEW v_last_quality AS
SELECT q.check_name, q.severity, q.passed, q.detail
FROM quality_result q
JOIN v_last_run r ON r.run_id = q.run_id;
