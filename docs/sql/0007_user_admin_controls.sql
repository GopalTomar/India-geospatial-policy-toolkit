-- Migration 0007 (user administration) as plain SQL, for the Supabase SQL Editor.
--
-- PREFERRED: run `python scripts/migrate.py` instead (docs/DEPLOYMENT.md, step 4); it
-- applies exactly the same changes from migrations/versions/0007_user_admin_controls.py.
-- Use this file only if you cannot run the script. Run it ONCE, as a whole.
--
-- What it does (nothing is dropped, no existing row is changed, user ids are untouched):
--   1. creates the append-only table admin_audit_log (RLS on, no API-role access);
--   2. adds a trigger that refuses any update leaving no approved administrator;
--   3. adds CHECK constraints on users.role / users.status for NEW writes only
--      (NOT VALID: existing rows are not checked or rewritten);
--   4. records schema version 0007 so the app starts.
-- It stops with an error, changing nothing, unless the database is at version 0006.

BEGIN;

DO $$
BEGIN
  IF (SELECT version_num FROM alembic_version) IS DISTINCT FROM '0006' THEN
    RAISE EXCEPTION 'Expected schema version 0006; found %. Nothing was changed.',
      (SELECT version_num FROM alembic_version);
  END IF;
END $$;

CREATE TABLE IF NOT EXISTS admin_audit_log (
  id SERIAL PRIMARY KEY,
  at TIMESTAMP WITH TIME ZONE NOT NULL,
  actor_id VARCHAR(64),
  target_user_id VARCHAR(64),
  action VARCHAR(32) NOT NULL,
  old_role VARCHAR(32),
  new_role VARCHAR(32),
  old_status VARCHAR(16),
  new_status VARCHAR(16),
  old_scope JSON,
  new_scope JSON,
  reason VARCHAR(500)
);
CREATE INDEX IF NOT EXISTS ix_admin_audit_log_actor_id ON admin_audit_log (actor_id);
CREATE INDEX IF NOT EXISTS ix_admin_audit_log_target_user_id ON admin_audit_log (target_user_id);

ALTER TABLE public."admin_audit_log" ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public."admin_audit_log" FROM anon;
REVOKE ALL ON TABLE public."admin_audit_log" FROM authenticated;

CREATE OR REPLACE FUNCTION audit_log_append_only() RETURNS trigger
LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'audit_log is append-only'; END; $$;
DROP TRIGGER IF EXISTS admin_audit_log_no_update_delete ON admin_audit_log;
CREATE TRIGGER admin_audit_log_no_update_delete BEFORE UPDATE OR DELETE
  ON admin_audit_log FOR EACH ROW EXECUTE FUNCTION audit_log_append_only();

CREATE OR REPLACE FUNCTION users_keep_last_admin() RETURNS trigger
LANGUAGE plpgsql AS $$ BEGIN
  IF OLD.role = 'admin' AND OLD.status = 'approved'
     AND (NEW.role IS DISTINCT FROM 'admin' OR NEW.status IS DISTINCT FROM 'approved')
     AND NOT EXISTS (SELECT 1 FROM users u WHERE u.id <> OLD.id
                     AND u.role = 'admin' AND u.status = 'approved') THEN
    RAISE EXCEPTION 'cannot remove or suspend the last active administrator';
  END IF;
  RETURN NEW;
END; $$;
DROP TRIGGER IF EXISTS users_keep_last_admin ON users;
CREATE TRIGGER users_keep_last_admin BEFORE UPDATE ON users
  FOR EACH ROW EXECUTE FUNCTION users_keep_last_admin();

DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_users_role_valid') THEN
    ALTER TABLE users ADD CONSTRAINT ck_users_role_valid CHECK (role IS NULL OR role IN
      ('admin', 'analyst', 'state_representative', 'reviewer', 'viewer')) NOT VALID;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_users_status_valid') THEN
    ALTER TABLE users ADD CONSTRAINT ck_users_status_valid CHECK (status IN
      ('pending', 'approved', 'rejected', 'suspended')) NOT VALID;
  END IF;
END $$;

UPDATE alembic_version SET version_num = '0007';

COMMIT;

-- Optional read-only checks afterwards:
--   SELECT version_num FROM alembic_version;                       -- 0007
--   SELECT relrowsecurity FROM pg_class WHERE relname = 'admin_audit_log';  -- true
--   SELECT id, email, role, status FROM users WHERE role = 'admin'; -- your administrators
--   SELECT status, count(*) FROM users GROUP BY status;            -- unchanged counts
