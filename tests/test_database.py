"""WS-B: schema via migrations, append-only audit log, RLS (Postgres only)."""
import os

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import DatabaseError, IntegrityError

from core import database
from core.database import session_scope
from core.models import AuditLog, Base, Response

BRIEF_TABLES = {
    "users", "access_requests", "sessions_log", "usage_events", "assessments",
    "assessment_versions", "assignments", "responses", "evidence", "disputes", "sources",
    "requirements", "alignment", "gaps", "gap_selections", "clause_uses", "actions", "kpis",
    "data_requests", "consultation_comments", "exports", "audit_log", "llm_calls",
    "llm_cache", "backups_log",
}


def test_migrations_create_every_model_table(fresh_db):
    tables = set(inspect(fresh_db).get_table_names())
    assert tables >= BRIEF_TABLES
    assert set(Base.metadata.tables) <= tables
    assert database.is_up_to_date()


def test_gap_selections_separate_from_gaps(fresh_db):
    cols = {c["name"] for c in inspect(fresh_db).get_columns("gaps")}
    assert "selected" not in cols
    sel = {c["name"] for c in inspect(fresh_db).get_columns("gap_selections")}
    assert {"selected", "gap_code"} <= sel


def test_kpi_target_column_nullable_and_llm_calls_have_no_text(fresh_db):
    kpi = {c["name"]: c for c in inspect(fresh_db).get_columns("kpis")}
    assert kpi["target"]["nullable"] is True
    llm = {c["name"] for c in inspect(fresh_db).get_columns("llm_calls")}
    assert not ({"prompt", "answer", "output", "text"} & llm)


def test_audit_log_is_append_only(fresh_db):
    with session_scope() as s:
        s.add(AuditLog(actor_id="u1", action="update", entity="response", entity_id="1",
                       field="value", old=None, new="x"))
    with pytest.raises(DatabaseError), session_scope() as s:
        s.execute(text("UPDATE audit_log SET field='y'"))
    with pytest.raises(DatabaseError), session_scope() as s:
        s.execute(text("DELETE FROM audit_log"))


def test_foreign_keys_enforced(fresh_db):
    with pytest.raises(IntegrityError), session_scope() as s:
        s.add(Response(assessment_id=999, item_id="1.1", respondent_id="u",
                       answer_state="answered", value="x"))


def test_url_normalisation():
    assert database.normalise_url("postgres://u:p@h/d").startswith("postgresql+psycopg://")
    assert database.normalise_url("postgresql://u:p@h/d").startswith("postgresql+psycopg://")
    assert database.normalise_url("sqlite:///x.db") == "sqlite:///x.db"


@pytest.mark.skipif(not os.environ.get("TEST_DATABASE_URL"),
                    reason="Postgres-only: set TEST_DATABASE_URL to a disposable database")
def test_rls_enabled_on_every_table_postgres():
    url = database.normalise_url(os.environ["TEST_DATABASE_URL"])
    previous = database._URL
    database.init_engine(url)
    try:
        database.migrate()
        eng = create_engine(url)
        with eng.connect() as conn:
            rows = conn.execute(text(
                "SELECT c.relname, c.relrowsecurity FROM pg_class c "
                "JOIN pg_namespace n ON n.oid=c.relnamespace "
                "WHERE n.nspname='public' AND c.relkind='r' AND c.relname<>'alembic_version'"
            )).all()
            policies = conn.execute(text(
                "SELECT count(*) FROM pg_policies WHERE schemaname='public'")).scalar()
        assert rows and all(r[1] for r in rows), [r[0] for r in rows if not r[1]]
        assert policies == 0
    finally:
        database.init_engine(previous)


def test_postgres_engine_settings_suit_the_supabase_pooler(monkeypatch):
    from core import database
    seen = {}
    monkeypatch.setattr(database, "create_engine", lambda url, **kw: seen.update(url=url, **kw))
    database._make_engine("postgres://user:pw@pooler.example.org:6543/postgres")
    assert seen["url"].startswith("postgresql+psycopg://")
    assert seen["connect_args"] == {"prepare_threshold": None}
    assert seen["pool_pre_ping"] and seen["pool_size"] == 2 and seen["max_overflow"] == 2
