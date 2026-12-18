"""Administrator user management: admin audit log, last-administrator guard, and
role/status value checks

* ``admin_audit_log``: append-only record of who changed which account, from what to
  what, when and why. RLS on, no API-role privileges (like every other table).
* ``users_keep_last_admin`` trigger: the database refuses any UPDATE that would leave
  no approved administrator, whatever code path issues it.
* Postgres only: CHECK constraints on ``users.role`` and ``users.status``, added
  ``NOT VALID`` so existing rows are never rejected or rewritten; every new write is
  checked.

Nothing is dropped or rewritten; user ids and existing rows are untouched. Safe to run
again (each step checks before it creates).

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-18
"""
import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

API_ROLES = ("anon", "authenticated")
# Value checks for new writes (NOT VALID: existing rows are not re-checked or rewritten).
_CHECKS = (
    "DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint "
    "WHERE conname = 'ck_users_role_valid') THEN ALTER TABLE users "
    "ADD CONSTRAINT ck_users_role_valid CHECK (role IS NULL OR role IN "
    "('admin', 'analyst', 'state_representative', 'reviewer', 'viewer')) NOT VALID; "
    "END IF; END $$",
    "DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint "
    "WHERE conname = 'ck_users_status_valid') THEN ALTER TABLE users "
    "ADD CONSTRAINT ck_users_status_valid CHECK (status IN "
    "('pending', 'approved', 'rejected', 'suspended')) NOT VALID; END IF; END $$",
)


def upgrade():
    bind = op.get_bind()
    pg = bind.dialect.name == "postgresql"
    insp = sa.inspect(bind)

    if not insp.has_table("admin_audit_log"):
        op.create_table(
            "admin_audit_log",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("actor_id", sa.String(64)),
            sa.Column("target_user_id", sa.String(64)),
            sa.Column("action", sa.String(32), nullable=False),
            sa.Column("old_role", sa.String(32)),
            sa.Column("new_role", sa.String(32)),
            sa.Column("old_status", sa.String(16)),
            sa.Column("new_status", sa.String(16)),
            sa.Column("old_scope", sa.JSON()),
            sa.Column("new_scope", sa.JSON()),
            sa.Column("reason", sa.String(500)),
        )
        op.create_index("ix_admin_audit_log_actor_id", "admin_audit_log", ["actor_id"])
        op.create_index("ix_admin_audit_log_target_user_id", "admin_audit_log",
                        ["target_user_id"])

    if pg:
        existing_roles = {r[0] for r in bind.execute(sa.text("SELECT rolname FROM pg_roles"))}
        op.execute(sa.text('ALTER TABLE public."admin_audit_log" ENABLE ROW LEVEL SECURITY'))
        for role in API_ROLES:
            if role in existing_roles:
                op.execute(sa.text(f'REVOKE ALL ON TABLE public."admin_audit_log" FROM {role}'))
        # append-only (reuses the function created in 0002)
        op.execute(sa.text(
            "CREATE OR REPLACE FUNCTION audit_log_append_only() RETURNS trigger "
            "LANGUAGE plpgsql AS $$ BEGIN "
            "RAISE EXCEPTION 'audit_log is append-only'; END; $$"))
        op.execute(sa.text(
            "DROP TRIGGER IF EXISTS admin_audit_log_no_update_delete ON admin_audit_log"))
        op.execute(sa.text(
            "CREATE TRIGGER admin_audit_log_no_update_delete BEFORE UPDATE OR DELETE "
            "ON admin_audit_log FOR EACH ROW EXECUTE FUNCTION audit_log_append_only()"))
        # last active administrator guard
        op.execute(sa.text(
            "CREATE OR REPLACE FUNCTION users_keep_last_admin() RETURNS trigger "
            "LANGUAGE plpgsql AS $$ BEGIN "
            "IF OLD.role = 'admin' AND OLD.status = 'approved' "
            "AND (NEW.role IS DISTINCT FROM 'admin' OR NEW.status IS DISTINCT FROM 'approved') "
            "AND NOT EXISTS (SELECT 1 FROM users u WHERE u.id <> OLD.id "
            "AND u.role = 'admin' AND u.status = 'approved') THEN "
            "RAISE EXCEPTION 'cannot remove or suspend the last active administrator'; "
            "END IF; RETURN NEW; END; $$"))
        op.execute(sa.text("DROP TRIGGER IF EXISTS users_keep_last_admin ON users"))
        op.execute(sa.text(
            "CREATE TRIGGER users_keep_last_admin BEFORE UPDATE ON users "
            "FOR EACH ROW EXECUTE FUNCTION users_keep_last_admin()"))
        for statement in _CHECKS:
            op.execute(sa.text(statement))
    else:
        op.execute(sa.text("DROP TRIGGER IF EXISTS admin_audit_log_no_update"))
        op.execute(sa.text("DROP TRIGGER IF EXISTS admin_audit_log_no_delete"))
        op.execute(sa.text(
            "CREATE TRIGGER admin_audit_log_no_update BEFORE UPDATE ON admin_audit_log "
            "BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END"))
        op.execute(sa.text(
            "CREATE TRIGGER admin_audit_log_no_delete BEFORE DELETE ON admin_audit_log "
            "BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END"))
        op.execute(sa.text("DROP TRIGGER IF EXISTS users_keep_last_admin"))
        op.execute(sa.text(
            "CREATE TRIGGER users_keep_last_admin BEFORE UPDATE OF role, status ON users "
            "FOR EACH ROW WHEN OLD.role = 'admin' AND OLD.status = 'approved' "
            "AND (NEW.role IS NOT 'admin' OR NEW.status IS NOT 'approved') "
            "AND NOT EXISTS (SELECT 1 FROM users u WHERE u.id <> OLD.id "
            "AND u.role = 'admin' AND u.status = 'approved') "
            "BEGIN SELECT RAISE(ABORT, 'cannot remove or suspend the last active "
            "administrator'); END"))


def downgrade():
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(sa.text("ALTER TABLE users DROP CONSTRAINT IF EXISTS ck_users_status_valid"))
        op.execute(sa.text("ALTER TABLE users DROP CONSTRAINT IF EXISTS ck_users_role_valid"))
        op.execute(sa.text("DROP TRIGGER IF EXISTS users_keep_last_admin ON users"))
        op.execute(sa.text("DROP FUNCTION IF EXISTS users_keep_last_admin()"))
        op.execute(sa.text(
            "DROP TRIGGER IF EXISTS admin_audit_log_no_update_delete ON admin_audit_log"))
    else:
        op.execute(sa.text("DROP TRIGGER IF EXISTS users_keep_last_admin"))
        op.execute(sa.text("DROP TRIGGER IF EXISTS admin_audit_log_no_update"))
        op.execute(sa.text("DROP TRIGGER IF EXISTS admin_audit_log_no_delete"))
    op.drop_index("ix_admin_audit_log_target_user_id", "admin_audit_log")
    op.drop_index("ix_admin_audit_log_actor_id", "admin_audit_log")
    op.drop_table("admin_audit_log")
