"""Apply database migrations: python scripts/migrate.py

Uses DATABASE_URL from .streamlit/secrets.toml or the environment (local SQLite
when unset and APP_ENV=local). Prints revisions only, never the database URL.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import database  # noqa: E402


def main():
    database.init_engine()
    before = database.current_revision()
    database.migrate()
    after = database.current_revision()
    print(f"Database schema: {before or 'empty'} -> {after} (head {database.head_revision()})")


if __name__ == "__main__":
    main()
