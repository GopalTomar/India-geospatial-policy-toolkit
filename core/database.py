"""Database engine, sessions and migrations (SQLAlchemy 2.x + Alembic).

Production: Supabase Postgres through the connection *pooler* URI, small pool,
``pool_pre_ping``. Local/tests: SQLite. Schema changes only via ``migrate()``
(Alembic), never at page load.
"""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import config

_ENGINE: Engine | None = None
_SESSION: sessionmaker | None = None
_URL: str | None = None

ROOT = Path(__file__).resolve().parents[1]


def normalise_url(url: str) -> str:
    """Use the psycopg 3 driver for Postgres URLs given in Supabase's format."""
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


def _make_engine(url: str) -> Engine:
    url = normalise_url(url)
    if url.startswith("sqlite"):
        kwargs = {"connect_args": {"check_same_thread": False}}
        if url in ("sqlite://", "sqlite:///:memory:"):
            kwargs["poolclass"] = StaticPool
        else:
            Path(url.replace("sqlite:///", "", 1)).parent.mkdir(parents=True, exist_ok=True)
        engine = create_engine(url, **kwargs)

        @event.listens_for(engine, "connect")
        def _fk_on(dbapi_conn, _record):  # pragma: no cover - trivial
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.close()

        return engine
    # prepare_threshold=None: no server-side prepared statements, so the engine works
    # behind Supabase's transaction-mode pooler as well as session mode.
    return create_engine(url, pool_pre_ping=True, pool_size=2, max_overflow=2,
                         pool_recycle=300, connect_args={"prepare_threshold": None})


def init_engine(url: str | None = None) -> Engine:
    """(Re)bind the module to a database URL (default: from settings)."""
    global _ENGINE, _SESSION, _URL
    url = url or config.get_settings().effective_database_url
    if not url:
        raise RuntimeError("No database configured (DATABASE_URL).")
    if _ENGINE is not None and url == _URL:
        return _ENGINE
    if _ENGINE is not None:
        _ENGINE.dispose()
    _ENGINE = _make_engine(url)
    _SESSION = sessionmaker(bind=_ENGINE, expire_on_commit=False)
    _URL = url
    return _ENGINE


def engine() -> Engine:
    return _ENGINE if _ENGINE is not None else init_engine()


@contextmanager
def session_scope() -> Iterator[Session]:
    """Transactional session: commit on success, roll back on error."""
    if _SESSION is None:
        init_engine()
    s = _SESSION()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


def alembic_config():
    from alembic.config import Config

    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.attributes["engine"] = engine()
    return cfg


def migrate(revision: str = "head") -> None:
    """Apply Alembic migrations to the bound database."""
    from alembic import command

    command.upgrade(alembic_config(), revision)


def current_revision() -> str | None:
    with engine().connect() as conn:
        if not inspect(conn).has_table("alembic_version"):
            return None
        return conn.execute(text("SELECT version_num FROM alembic_version")).scalar()


def head_revision() -> str | None:
    from alembic.script import ScriptDirectory

    return ScriptDirectory.from_config(alembic_config()).get_current_head()


def is_up_to_date() -> bool:
    return current_revision() == head_revision()
