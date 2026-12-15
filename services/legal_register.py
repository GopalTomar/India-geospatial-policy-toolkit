"""Legal and Regulatory Alignment Register (WS-I).

One row per requirement (content/requirements.yaml), matched to the State's own answers and
evidence. The engine proposes a status deterministically; a reviewer confirms it, or records
Conflicting (both texts quoted) or Not applicable (reason). Statuses are never added up into a
percentage: a single Conflicting row matters more than several Aligned ones.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy import select

from core import content
from core import questionnaire as Q
from core.database import session_scope
from core.models import Alignment, Assessment, utcnow, utctoday
from core.models import Requirement as RequirementRow
from core.models import Source as SourceRow
from services import audit, authz, telemetry

DISCLAIMER = ("This matrix is an analytical aid, not a legal opinion; confirm with the State "
              "Law Department.")
STATUSES = ("Aligned", "Partially aligned", "Conflicting", "Not addressed",
            "Insufficient evidence", "Not applicable")
ENGINE_STATUSES = ("Aligned", "Partially aligned", "Not addressed", "Insufficient evidence")
REVIEWER_ONLY = ("Conflicting", "Not applicable")
STALE_AFTER_DAYS = 180
EVIDENCED = ("verified", "documented_unverified")


# ---------------------------------------------------------------------------
# Reference data (sources and requirements are seeded from versioned YAML)
# ---------------------------------------------------------------------------
def seed_reference(s) -> None:
    """Upsert sources and requirements from content/*.yaml (idempotent)."""
    for src in content.sources().values():
        row = s.get(SourceRow, src.id) or SourceRow(id=src.id)
        row.title, row.issuer, row.issued, row.url = src.title, src.issuer, src.date, src.url
        row.binding_class, row.checked_on = src.binding, src.checked_on
        row.use = "state_evidence_reference"
        s.add(row)
    s.flush()
    for req in content.requirements().values():
        row = s.get(RequirementRow, req.id) or RequirementRow(id=req.id)
        row.source_id, row.text, row.binding = req.source_id, req.text, req.binding
        row.clause_ref, row.tested_by = req.clause_ref, list(req.tested_by)
        s.add(row)


def stale_sources(today: date | None = None, ids: list[str] | None = None) -> list[content.Source]:
    """Cited sources whose checked_on date is older than 180 days (warn at export)."""
    today = today or utctoday()
    srcs = content.sources()
    pick = [srcs[i] for i in ids] if ids is not None else list(srcs.values())
    return [x for x in pick if today - x.checked_on > timedelta(days=STALE_AFTER_DAYS)]


# ---------------------------------------------------------------------------
# Engine
# ---------------------------------------------------------------------------
@dataclass
class ItemFinding:
    item_id: str
    finding: str     # hidden | excluded | unknown | absent | full | partial
    note: str


@dataclass
class Proposal:
    status: str
    reason: str
    findings: list[ItemFinding]
    evidence_ids: list[int]
    quoted_state_text: str | None


def _finding(q, item_id, answers, visible, score_items, gaps_by_item, evs) -> ItemFinding:
    item = q.items[item_id]
    if item_id not in visible:
        return ItemFinding(item_id, "hidden", "Not asked (its trigger does not apply)")
    if item.is_table:
        rows = answers.rows.get(item_id, {})
        states = {a.state for a in rows.values()}
        if not rows or states <= {"not_applicable"}:
            if rows:
                return ItemFinding(item_id, "excluded", "Not applicable (justified)")
            return ItemFinding(item_id, "unknown", "Not answered")
        if states & {"do_not_know", "skipped", "disputed"}:
            return ItemFinding(item_id, "unknown", "Some rows unknown or disputed")
    else:
        a = answers.answers.get(item_id)
        if a is None or a.state in ("skipped", "do_not_know", "disputed"):
            label = {"do_not_know": "Do not know", "disputed": "Disputed"}.get(
                a.state if a else "", "Not answered")
            return ItemFinding(item_id, "unknown", label)
        if a.state == "not_applicable":
            return ItemFinding(item_id, "excluded", "Not applicable (justified)")
    item_gaps = gaps_by_item.get(item_id, [])
    if item_gaps:
        if item.is_table and len(item_gaps) < len(answers.rows.get(item_id, {})):
            return ItemFinding(item_id, "partial", "Absent for some rows: "
                               + ", ".join(g.code for g in item_gaps))
        return ItemFinding(item_id, "absent", "Arrangement reported absent ("
                           + ", ".join(g.code for g in item_gaps) + ")")
    usable = [e for e in evs if e["effective_status"] in EVIDENCED]
    if not usable:
        return ItemFinding(item_id, "unknown", "No documented or verified evidence")
    sc = score_items.get(item_id)
    if sc is None or sc.score is None:     # registers (e.g. 2.2) are not scored
        return ItemFinding(item_id, "full", "Recorded with documentary evidence")
    if sc.score >= 4:
        return ItemFinding(item_id, "full", "Top of the rubric ladder, documented")
    return ItemFinding(item_id, "partial", f"Partly in place (item score {sc.score:g} of 4)")


def propose(req: content.Requirement, q, answers, score_report, gaps, evidence) -> Proposal:
    visible = set(Q.visible_items(q, answers))
    gaps_by_item: dict[str, list] = {}
    for g in gaps:
        if g.status in ("identified", "reported_absence"):
            gaps_by_item.setdefault(g.item_id, []).append(g)
    findings, ev_ids, quotes = [], [], []
    for item_id in req.tested_by:
        evs = [e for e in evidence if e["item_id"] == item_id]
        findings.append(_finding(q, item_id, answers, visible, score_report.items,
                                 gaps_by_item, evs))
        for e in evs:
            if e["effective_status"] in EVIDENCED:
                ev_ids.append(e["id"])
                if e.get("excerpt"):
                    quotes.append(f"{item_id}: “{e['excerpt']}”")
    considered = [f for f in findings if f.finding not in ("hidden", "excluded")]
    kinds = {f.finding for f in considered}
    quote = " | ".join(quotes)[:1000] or None
    if not considered:
        status = "Insufficient evidence"
        reason = ("None of the tested questions applies; a reviewer may record Not applicable "
                  "with a reason.")
    elif "unknown" in kinds:
        status, reason = "Insufficient evidence", "Unknown or undocumented: " + ", ".join(
            f.item_id for f in considered if f.finding == "unknown")
    elif kinds == {"absent"}:
        status, reason = "Not addressed", "No State instrument reported for " + ", ".join(
            f.item_id for f in considered)
    elif kinds == {"full"}:
        if quote:
            status, reason = "Aligned", "Covered by documented State instruments (quoted)."
        else:
            status = "Insufficient evidence"
            reason = ("Covered according to the answers, but the State's text is not quoted: "
                      "add an excerpt to the evidence.")
    else:
        status, reason = "Partially aligned", "; ".join(
            f"{f.item_id}: {f.note}" for f in considered if f.finding != "full")
    return Proposal(status, reason, findings, sorted(set(ev_ids)), quote)


# ---------------------------------------------------------------------------
# Service layer
# ---------------------------------------------------------------------------
@dataclass
class RegisterRow:
    requirement: content.Requirement
    source: content.Source
    proposal: Proposal
    status: str | None              # reviewer-confirmed status, None until confirmed
    confirmed_by: str | None
    confirmed_at: object
    reason: str | None
    quoted_state_text: str | None
    quoted_national_text: str | None
    stale_confirmation: bool = False

    @property
    def display_status(self) -> str:
        return self.status or self.proposal.status

    @property
    def confirmed(self) -> bool:
        return self.status is not None


@dataclass
class Register:
    rows: list[RegisterRow]
    counts: dict[str, int]
    unresolved: list[RegisterRow]
    for_legal_review: list[RegisterRow]
    stale_sources: list[content.Source]
    disclaimer: str = DISCLAIMER
    notes: list[str] = field(default_factory=list)


def proposals(answers, evidence, gaps) -> dict[str, Proposal]:
    """Engine proposals for every requirement (pure)."""
    from services import scoring as S
    q = Q.get()
    report = S.compute(q, S.rubric(), answers, evidence)
    return {rid: propose(req, q, answers, report, gaps, evidence)
            for rid, req in content.requirements().items()}


def assemble(props: dict[str, Proposal], saved: dict[str, dict],
             today: date | None = None) -> Register:
    """Pure: proposals + stored reviewer decisions → register. A stored confirmation of an
    engine status no longer holds when the proposal has since changed."""
    reqs, srcs = content.requirements(), content.sources()
    rows = []
    for rid, req in reqs.items():
        p, sv = props[rid], saved.get(rid) or {}
        status = sv.get("status")
        stale = bool(sv.get("stale"))
        if status is not None and status not in REVIEWER_ONLY and \
                sv.get("proposed_status") not in (None, p.status):
            status, stale = None, True
        rows.append(RegisterRow(req, srcs[req.source_id], p, status,
                                sv.get("confirmed_by") if status else None,
                                sv.get("confirmed_at") if status else None, sv.get("reason"),
                                sv.get("quoted_state_text") or p.quoted_state_text,
                                sv.get("quoted_national_text"), stale))
    counts = {st: 0 for st in STATUSES}
    for r in rows:
        counts[r.display_status] += 1
    unresolved = [r for r in rows if not r.confirmed or r.display_status in (
        "Conflicting", "Insufficient evidence")]
    legal = [r for r in rows if r.requirement.binding and r.display_status not in (
        "Aligned", "Not applicable")]
    legal += [r for r in rows if r.display_status == "Conflicting" and r not in legal]
    cited = sorted({r.requirement.source_id for r in rows})
    return Register(rows, counts, unresolved, legal, stale_sources(today, cited))


def saved_decisions(assessment_id: int, props: dict[str, Proposal] | None = None) -> dict:
    """Read (and, given fresh proposals, keep in step) the stored reviewer decisions."""
    out = {}
    with session_scope() as s:
        seed_reference(s)
        rows = {a.requirement_id: a for a in s.scalars(
            select(Alignment).where(Alignment.assessment_id == assessment_id))}
        for rid in content.requirements():
            a = rows.get(rid)
            stale = False
            if props is not None:
                p = props[rid]
                if a is None:
                    a = Alignment(assessment_id=assessment_id, requirement_id=rid,
                                  proposed_status=p.status)
                elif a.proposed_status != p.status:
                    if a.status is not None and a.status not in REVIEWER_ONLY:
                        a.status, a.confirmed_by, a.confirmed_at = None, None, None
                        stale = True
                    a.proposed_status = p.status
                a.state_evidence_ids = p.evidence_ids
                a.updated_at = utcnow()
                s.add(a)
            if a is not None:
                out[rid] = {"status": a.status, "proposed_status": a.proposed_status,
                            "reason": a.reason, "quoted_state_text": a.quoted_state_text,
                            "quoted_national_text": a.quoted_national_text,
                            "confirmed_by": a.confirmed_by, "confirmed_at": a.confirmed_at,
                            "stale": stale}
    return out


def load_register(assessment_id: int, answers, evidence, gaps,
                  today: date | None = None) -> Register:
    """Internal (no authorisation)."""
    props = proposals(answers, evidence, gaps)
    return assemble(props, saved_decisions(assessment_id, props), today)


def register(actor, assessment_id: int, today: date | None = None) -> Register:
    from services import assessments as A
    from services import evidence as E
    from services import gaps as G

    answers = A.answer_set(actor, assessment_id)  # authorises assessment.read
    evs = E.evidence_rows(assessment_id)
    gaps = G.compute_gaps(Q.get(), G.rules(), answers, evs)
    return load_register(assessment_id, answers, evs, gaps, today)


def set_status(actor, assessment_id: int, requirement_id: str, status: str, *,
               reason: str | None = None, quoted_state_text: str | None = None,
               quoted_national_text: str | None = None) -> None:
    """Reviewer confirms the engine's proposal or records a reviewer-only status."""
    reason = (reason or "").strip()[:1000] or None
    qs = (quoted_state_text or "").strip()[:1000] or None
    qn = (quoted_national_text or "").strip()[:1000] or None
    if status not in STATUSES:
        raise ValueError("Unknown status.")
    with session_scope() as s:
        a = s.get(Assessment, assessment_id)
        if a is None:
            raise ValueError("Assessment not found.")
        authz.require(actor, "legal.set_status", a.state_code)
        state_code = a.state_code
    reg = register(actor, assessment_id)
    row = next((r for r in reg.rows if r.requirement.id == requirement_id), None)
    if row is None:
        raise ValueError("Unknown requirement.")
    proposed = row.proposal.status
    if status == "Conflicting" and not (qs and qn):
        raise ValueError("Conflicting needs both the State text and the national text quoted.")
    if status == "Not applicable" and not reason:
        raise ValueError("Not applicable needs a reason.")
    if status in ("Not addressed", "Insufficient evidence") and status != proposed:
        raise ValueError(f"'{status}' is assigned by the engine only.")
    if status == "Aligned" and not (qs or row.proposal.quoted_state_text):
        raise ValueError("Aligned needs the State's text quoted.")
    if status != proposed and status not in REVIEWER_ONLY and not reason:
        raise ValueError("Give a reason for changing the proposed status.")
    with session_scope() as s:
        al = s.scalars(select(Alignment).where(Alignment.assessment_id == assessment_id,
                                               Alignment.requirement_id == requirement_id)).one()
        old = {"status": al.status, "reason": al.reason}
        al.status, al.reason = status, reason
        al.quoted_state_text = qs or row.proposal.quoted_state_text
        al.quoted_national_text = qn
        al.confirmed_by, al.confirmed_at, al.updated_at = actor.user_id, utcnow(), utcnow()
        s.flush()
        audit.record(s, actor.user_id, "set_status", "alignment", al.id, field=requirement_id,
                     old=old, new={"status": status, "reason": reason})
        from services import workflow
        n = workflow.invalidate(s, assessment_id, f"Legal register changed ({requirement_id})",
                                actor_id=actor.user_id)
    telemetry.log_event(actor, "legal_status_set", "requirement", requirement_id, state_code,
                        meta={"status": status})
    workflow.log_invalidation(actor, assessment_id, n)
