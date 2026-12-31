-- Least privilege for Azure SQL Database. Run once as the admin, after "perfreview init-db".
-- Not needed when one person runs everything. Use it when a scheduled job or colleagues get access.
-- Replace the two names in [brackets] with Microsoft Entra users, groups or managed identities.

CREATE ROLE perfreview_loader;      -- the pipeline: replaces data, cannot change the design
GRANT SELECT, INSERT, DELETE ON dbo.sb_matches            TO perfreview_loader;
GRANT SELECT, INSERT, DELETE ON dbo.sb_shots              TO perfreview_loader;
GRANT SELECT, INSERT, DELETE ON dbo.sb_team_match         TO perfreview_loader;
GRANT SELECT, INSERT, DELETE ON dbo.international_results TO perfreview_loader;
GRANT SELECT, INSERT, DELETE ON dbo.fifa_team_match       TO perfreview_loader;
GRANT SELECT, INSERT, DELETE ON dbo.club_finishing        TO perfreview_loader;
GRANT SELECT, INSERT, DELETE ON dbo.club_player_finishing TO perfreview_loader;
GRANT SELECT, INSERT, UPDATE ON dbo.pipeline_run          TO perfreview_loader;  -- no DELETE: the audit log stays
GRANT SELECT, INSERT         ON dbo.quality_result        TO perfreview_loader;
GO
CREATE ROLE perfreview_reader;      -- the report: views only, no tables
GRANT SELECT ON dbo.v_match_side     TO perfreview_reader;
GRANT SELECT ON dbo.v_match_summary  TO perfreview_reader;
GRANT SELECT ON dbo.v_shot           TO perfreview_reader;
GRANT SELECT ON dbo.v_club_finishing TO perfreview_reader;
GRANT SELECT ON dbo.v_club_player    TO perfreview_reader;
GRANT SELECT ON dbo.v_fifa           TO perfreview_reader;
GRANT SELECT ON dbo.v_last_run       TO perfreview_reader;
GRANT SELECT ON dbo.v_last_quality   TO perfreview_reader;
GO
CREATE USER [perfreview-pipeline] FROM EXTERNAL PROVIDER;
ALTER ROLE perfreview_loader ADD MEMBER [perfreview-pipeline];
CREATE USER [perfreview-analysts] FROM EXTERNAL PROVIDER;
ALTER ROLE perfreview_reader ADD MEMBER [perfreview-analysts];
GO
