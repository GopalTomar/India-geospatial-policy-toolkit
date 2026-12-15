"""State-attribute overrides (economy type and priorities edited on State context)."""


from core.database import session_scope
from core.models import StateAttribute, utcnow


def init_db():
    """No-op: the schema is created by migrations (core.database.migrate)."""
    return None


def set_state_attributes(state_code, economy_type, priorities, updated_by):
    with session_scope() as s:
        row = s.get(StateAttribute, state_code) or StateAttribute(state_code=state_code)
        row.economy_type = economy_type
        row.development_priorities = priorities
        row.updated_by = updated_by or "anonymous"
        row.updated_at = utcnow()
        s.add(row)


def get_state_attributes(state_code):
    with session_scope() as s:
        row = s.get(StateAttribute, state_code)
        if not row:
            return None
        return {"state_code": row.state_code, "economy_type": row.economy_type,
                "development_priorities": row.development_priorities,
                "updated_by": row.updated_by, "updated_at": row.updated_at}
