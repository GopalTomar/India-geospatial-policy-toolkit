"""Row Level Security on every table (Postgres) and append-only audit_log

Supabase exposes the public schema through its REST API. Enabling RLS with no
policies, and revoking table privileges from the API roles, means that API returns
nothing; the app connects server-side only (as the table owner, which RLS does not
restrict). The audit_log trigger blocks UPDATE and DELETE on both dialects.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-15
"""
from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

API_ROLES = ("anon", "authenticated")


def _tables(bind):
    return [t for t in sa.inspect(bind).get_table_names() if t != "alembic_version"]


def upgrade():
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        existing_roles = {r[0] for r in bind.execute(sa.text("SELECT rolname FROM pg_roles"))}
        for table in _tables(bind):
            op.execute(sa.text(f'ALTER TABLE public."{table}" ENABLE ROW LEVEL SECURITY'))
            for role in API_ROLES:
                if role in existing_roles:
                    op.execute(sa.text(f'REVOKE ALL ON TABLE public."{table}" FROM {role}'))
        op.execute(sa.text(
            "CREATE OR REPLACE FUNCTION audit_log_append_only() RETURNS trigger "
            "LANGUAGE plpgsql AS $$ BEGIN "
            "RAISE EXCEPTION 'audit_log is append-only'; END; $$"))
        op.execute(sa.text(
            "CREATE TRIGGER audit_log_no_update_delete BEFORE UPDATE OR DELETE ON audit_log "
            "FOR EACH ROW EXECUTE FUNCTION audit_log_append_only()"))
    else:
        op.execute(sa.text(
            "CREATE TRIGGER audit_log_no_update BEFORE UPDATE ON audit_log "
            "BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END"))
        op.execute(sa.text(
            "CREATE TRIGGER audit_log_no_delete BEFORE DELETE ON audit_log "
            "BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END"))


def downgrade():
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(sa.text("DROP TRIGGER IF EXISTS audit_log_no_update_delete ON audit_log"))
        op.execute(sa.text("DROP FUNCTION IF EXISTS audit_log_append_only()"))
        for table in _tables(bind):
            op.execute(sa.text(f'ALTER TABLE public."{table}" DISABLE ROW LEVEL SECURITY'))
    else:
        op.execute(sa.text("DROP TRIGGER IF EXISTS audit_log_no_update"))
        op.execute(sa.text("DROP TRIGGER IF EXISTS audit_log_no_delete"))
