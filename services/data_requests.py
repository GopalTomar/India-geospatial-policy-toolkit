"""Data Request list: every unknown, with the department (institution type) and the
official source that could fill it. NULL is never zero and never guessed."""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select

from core import questionnaire as Q
from core.database import session_scope
from core.models import DataRequest, utcnow
from services import gaps as G

REASONS = {
    "do_not_know": "Answered 'Do not know'",
    "not_answered": "Not yet answered",
    "headcount": "Headcount not recorded (never estimated)",
    "detail": "Detail required for the policy",
}


@dataclass
class Request:
    item_id: str
    row_key: str
    row_label: str | None
    department: str
    official_source: str
    reason: str

    @property
    def placeholder(self) -> str:
        """The [DATA REQUIRED: item – department – source] text used in deliverables."""
        item = self.item_id + (f" {self.row_label}" if self.row_label else "")
        return f"[DATA REQUIRED: {item} – {self.department} – {self.official_source}]"


def compute(q: Q.Questionnaire, answers: Q.AnswerSet,
            extra: list[tuple[str, str, str]] | None = None) -> list[Request]:
    """extra: (item_id, row_key, reason) added by the policy builder for blank details."""
    gr = G.rules()
    visible = Q.visible_items(q, answers)
    out: dict[tuple[str, str], Request] = {}

    def add(item_id, row_key, reason, row_label=None):
        dr = gr.data_request_for(item_id)
        out.setdefault((item_id, row_key), Request(
            item_id, row_key, row_label, " ".join(dr["department"].split()),
            " ".join(dr["source"].split()), reason))

    for item_id in visible:
        item = q.items[item_id]
        if item.is_table:
            rows = answers.rows.get(item_id, {})
            labels = {r.key: r.label for r in item.table.rows}
            if not rows:
                add(item_id, "", REASONS["not_answered"])
            for row_key, a in rows.items():
                label = (a.value or {}).get("row_label") or labels.get(row_key) or row_key
                if a.state == "do_not_know":
                    add(item_id, row_key, REASONS["do_not_know"], label)
                elif a.state == "skipped":
                    add(item_id, row_key, REASONS["not_answered"], label)
                elif a.state == "answered" and item_id == "4.2" and \
                        "trained_staff_number" not in (a.value or {}):
                    add(item_id, row_key, REASONS["headcount"], label)
            continue
        a = answers.answers.get(item_id)
        if a is None or a.state == "skipped":
            add(item_id, "", REASONS["not_answered"])
        elif a.state == "do_not_know":
            add(item_id, "", REASONS["do_not_know"])
    for pf in Q.pending_follow_ons(q, answers):
        add(pf.item_id, "", pf.note)
    for item_id, row_key, reason in extra or []:
        add(item_id, row_key, reason)
    return list(out.values())


def sync(actor, assessment_id: int, extra=None) -> list[Request]:
    """Compute the list and keep the data_requests table in step (open / closed)."""
    from services import assessments as A

    reqs = compute(Q.get(), A.answer_set(actor, assessment_id), extra)
    wanted = {(r.item_id, r.row_key): r for r in reqs}
    with session_scope() as s:
        rows = {(d.item_id, d.row_key or ""): d for d in s.scalars(
            select(DataRequest).where(DataRequest.assessment_id == assessment_id))}
        for k, d in rows.items():
            if k not in wanted and d.status == "open":
                d.status = "closed"
        for k, r in wanted.items():
            d = rows.get(k) or DataRequest(assessment_id=assessment_id, item_id=r.item_id,
                                           row_key=r.row_key)
            d.department, d.official_source = r.department[:200], r.official_source[:300]
            d.reason, d.status, d.requested_at = r.reason[:300], "open", d.requested_at or utcnow()
            s.add(d)
    return reqs
