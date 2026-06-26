"""SQLite persistence. Readiness scores exist ONLY as real user submissions."""
import json
import sqlite3
from datetime import datetime, timezone

import config


def _conn():
    c = sqlite3.connect(config.DB_PATH)
    c.row_factory = sqlite3.Row
    return c


def init_db():
    with _conn() as c:
        c.executescript(
            """
            CREATE TABLE IF NOT EXISTS assessments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                state_code TEXT NOT NULL,
                state_name TEXT NOT NULL,
                composite_score REAL NOT NULL,
                tier TEXT NOT NULL,
                dimension_scores TEXT NOT NULL,   -- json
                responses TEXT NOT NULL,          -- json
                created_by TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS state_attributes (
                state_code TEXT PRIMARY KEY,
                economy_type TEXT,
                development_priorities TEXT,
                updated_by TEXT,
                updated_at TEXT
            );
            """
        )


def save_assessment(state_code, state_name, composite, tier, dim_scores, responses, created_by):
    ts = datetime.now(timezone.utc).isoformat()
    with _conn() as c:
        c.execute(
            """INSERT INTO assessments
               (state_code,state_name,composite_score,tier,dimension_scores,responses,created_by,created_at)
               VALUES (?,?,?,?,?,?,?,?)""",
            (state_code, state_name, composite, tier, json.dumps(dim_scores),
             json.dumps(responses), created_by or "anonymous", ts),
        )
    return ts


def latest_assessment(state_code):
    with _conn() as c:
        r = c.execute(
            "SELECT * FROM assessments WHERE state_code=? ORDER BY created_at DESC LIMIT 1",
            (state_code,),
        ).fetchone()
    if not r:
        return None
    d = dict(r)
    d["dimension_scores"] = json.loads(d["dimension_scores"])
    d["responses"] = json.loads(d["responses"])
    return d


def assessed_states():
    """Return latest assessment per assessed state — drives Comparison/Roadmap."""
    with _conn() as c:
        rows = c.execute(
            """SELECT a.* FROM assessments a
               JOIN (SELECT state_code, MAX(created_at) mx FROM assessments GROUP BY state_code) m
               ON a.state_code=m.state_code AND a.created_at=m.mx
               ORDER BY a.composite_score DESC"""
        ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["dimension_scores"] = json.loads(d["dimension_scores"])
        out.append(d)
    return out


def set_state_attributes(state_code, economy_type, priorities, updated_by):
    ts = datetime.now(timezone.utc).isoformat()
    with _conn() as c:
        c.execute(
            """INSERT INTO state_attributes(state_code,economy_type,development_priorities,updated_by,updated_at)
               VALUES(?,?,?,?,?)
               ON CONFLICT(state_code) DO UPDATE SET
                 economy_type=excluded.economy_type,
                 development_priorities=excluded.development_priorities,
                 updated_by=excluded.updated_by,
                 updated_at=excluded.updated_at""",
            (state_code, economy_type, priorities, updated_by or "anonymous", ts),
        )


def get_state_attributes(state_code):
    with _conn() as c:
        r = c.execute("SELECT * FROM state_attributes WHERE state_code=?", (state_code,)).fetchone()
    return dict(r) if r else None


# Ensure the schema exists as soon as the module is used (idempotent).
try:
    init_db()
except Exception:
    pass
