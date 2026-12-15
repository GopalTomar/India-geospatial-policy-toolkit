"""Alembic environment. Uses the app's engine; never logs the database URL."""
from alembic import context

from core import database
from core.models import Base

target_metadata = Base.metadata
cfg = context.config


def run_migrations_online():
    engine = cfg.attributes.get("engine") or database.engine()
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata,
                          render_as_batch=connection.dialect.name == "sqlite",
                          compare_type=True)
        with context.begin_transaction():
            context.run_migrations()
        connection.commit()


if context.is_offline_mode():  # pragma: no cover
    raise SystemExit("Offline SQL generation is not supported; run against a database.")
run_migrations_online()
