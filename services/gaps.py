"""Gap identification (deterministic) and gap selection (the State's decision).

Identification and selection are separate: gaps are computed from answers and evidence;
selections live in their own table and never feed back into scores or gap status.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import yaml
from sqlalchemy import select

import config
from core import content
from core import questionnaire as Q
from core.database import session_scope
from core.models import Assessment, Gap, GapSelection, utcnow
from services import audit, authz, telemetry

RULES_FILE = Path(config.CONTENT_DIR) / "gap_rules.yaml"
SELECTION_PROMPT = "Would you like to address this gap in the current policy?"
LEGAL_REVIEW_NOTE = ("Choosing not to address this gap does not remove the obligation or "
                     "establish compliance.")
GAP_STATUSES = ("identified", "reported_absence", "data_required", "excluded")
EVIDENCED = ("verified", "documented_unverified")


@dataclass(frozen=True)
class GapRules:
    version: str
    status: str
    items: dict[str, dict]
    default_data_request: dict
    no_gap_items: dict[str, dict]

    def data_request_for(self, item_id: str) -> dict:
        rule = self.items.get(item_id) or self.no_gap_items.get(item_id) or {}
        return rule.get("data_request") or self.default_data_request


def _check_options(item_id, label, values, allowed):
    bad = [v for v in values if v not in allowed]
    if bad:
        raise ValueError(f"gap rule {item_id} {label}: {bad[0]!r} is not an option")


def load_rules(path: Path | str = RULES_FILE) -> GapRules:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    q = Q.get()
    if raw["selection_prompt"] != SELECTION_PROMPT:
        raise ValueError("The selection prompt must be the confirmed wording.")
    if " ".join(raw["legal_review_note"].split()) != LEGAL_REVIEW_NOTE:
        raise ValueError("The legal review note must be the confirmed wording.")
    reqs = content.requirements()
    for item_id, rule in raw["items"].items():
        item = q.items[item_id]
        if rule["code"] != f"G{item_id}":
            raise ValueError(f"{item_id}: gap code must be G{item_id}")
        kinds = [k for k in ("absent_values", "missing_any", "none_option",
                             "absent_only_values", "rows") if k in rule]
        if len(kinds) != 1:
            raise ValueError(f"{item_id}: exactly one absence rule is required")
        if "absent_values" in rule:
            if item.type != "single":
                raise ValueError(f"{item_id}: absent_values is for single choice")
            _check_options(item_id, "absent_values", rule["absent_values"], item.options)
        for k in ("missing_any", "absent_only_values"):
            if k in rule:
                _check_options(item_id, k, rule[k], item.options)
        if "none_option" in rule:
            _check_options(item_id, "none_option", [rule["none_option"]], item.options)
        if "rows" in rule:
            for spec in (rule["rows"], rule["rows"].get("also")):
                if spec:
                    col = item.table.column(spec["column"])
                    _check_options(item_id, spec["column"], spec["absent_values"], col.options)
        for r in rule.get("requirements", []):
            if r not in reqs:
                raise ValueError(f"{item_id}: unknown requirement {r}")
        for k in ("title", "implications", "clauses", "actions", "data_request"):
            if not rule.get(k):
                raise ValueError(f"{item_id}: {k} is required")
    for item_id, rule in [*raw["items"].items(), *raw.get("no_gap_items", {}).items(),
                          ("default", {"data_request": raw["default_data_request"]})]:
        dr = rule.get("data_request") or {}
        if set(dr) != {"department", "source"} or not all(dr.values()):
            raise ValueError(f"{item_id}: data_request needs exactly a department and a "
                             "source (quote values that contain commas)")
    return GapRules(raw["rules_version"], raw["status"], raw["items"],
                    raw["default_data_request"], raw.get("no_gap_items", {}))


@lru_cache(maxsize=1)
def rules() -> GapRules:
    return load_rules()


@dataclass
class GapResult:
    code: str
    item_id: str
    row_key: str
    row_label: str | None
    status: str
    title: str
    severity: str | None
    binding: bool
    requirement_ids: list[str]
    implications: str
    clauses: list[str]
    actions: list[str]
    detail: str | None = None
    evidence_status: str | None = None
    selected: bool | None = None          # filled from gap_selections
    selection_note: str | None = None

    @property
    def key(self) -> tuple[str, str]:
        return (self.code, self.row_key)

    @property
    def needs_decision(self) -> bool:
        return self.status in ("identified", "reported_absence")


def _evidence_status(evs: list[dict]) -> str:
    st = [e["effective_status"] for e in evs if e["effective_status"] != "returned"]
    for s in ("verified", "documented_unverified", "self_declared", "expired"):
        if s in st:
            return s
    return "self_declared"


def _ladder_bottom(item_id: str):
    from services import scoring
    rule = scoring.rubric().items[item_id]
    if rule["method"] == "ordinal":
        return rule["ladder"][0]
    return rule.get("none_option")


def _row_absent(rule: dict, value: dict) -> tuple[bool, bool]:
    """(absent, worst) for a table row."""
    spec = rule["rows"]
    v = value.get(spec["column"])
    if v in spec["absent_values"]:
        return True, v == spec["absent_values"][0]
    also = spec.get("also")
    if also and value.get(also["column"]) in also["absent_values"]:
        return True, False
    return False, False


def compute_gaps(q: Q.Questionnaire, gr: GapRules, answers: Q.AnswerSet,
                 evidence: list[dict]) -> list[GapResult]:
    reqs = content.requirements()
    by_item: dict[str, list[dict]] = {}
    for e in evidence:
        by_item.setdefault(e["item_id"], []).append(e)
    visible = set(Q.visible_items(q, answers))
    out: list[GapResult] = []
    for item_id in q.order:
        rule = gr.items.get(item_id)
        if rule is None or item_id not in visible:
            continue
        item = q.items[item_id]
        req_ids = list(rule.get("requirements", []))
        binding = any(reqs[r].binding for r in req_ids)
        ev_status = _evidence_status(by_item.get(item_id, []))

        def make(status, row_key="", row_label=None, worst=False, detail=None,
                 rule=rule, item_id=item_id, req_ids=req_ids, binding=binding,
                 ev_status=ev_status):
            absent = status in ("identified", "reported_absence")
            severity = None
            if absent:
                severity = "high" if binding else ("medium" if worst else "low")
            return GapResult(
                code=rule["code"] + (f"/{row_key}" if row_key else ""), item_id=item_id,
                row_key=row_key, row_label=row_label, status=status, title=rule["title"],
                severity=severity, binding=binding and absent, requirement_ids=req_ids,
                implications=" ".join(rule["implications"].split()),
                clauses=list(rule["clauses"]), actions=list(rule["actions"]), detail=detail,
                evidence_status=ev_status if absent else None)

        def absent_status(ev_status=ev_status):
            return "identified" if ev_status in EVIDENCED else "reported_absence"

        if item.is_table:
            labels = {r.key: r.label for r in item.table.rows}
            for row_key, a in answers.rows.get(item_id, {}).items():
                label = (a.value or {}).get("row_label") or labels.get(row_key) or \
                    (a.value or {}).get("system_name") or row_key
                if a.state == "do_not_know":
                    out.append(make("data_required", row_key, label))
                elif a.state == "not_applicable":
                    out.append(make("excluded", row_key, label))
                elif a.state == "answered":
                    absent, worst = _row_absent(rule, a.value or {})
                    if absent:
                        out.append(make(absent_status(), row_key, label, worst))
            continue
        a = answers.answers.get(item_id)
        if a is None or a.state in ("skipped", "disputed"):
            continue
        if a.state == "do_not_know":
            out.append(make("data_required"))
            continue
        if a.state == "not_applicable":
            out.append(make("excluded"))
            continue
        v = a.value
        if "absent_values" in rule and v in rule["absent_values"]:
            out.append(make(absent_status(), worst=v == _ladder_bottom(item_id)))
        elif "none_option" in rule and rule["none_option"] in v:
            out.append(make(absent_status(), worst=True))
        elif "absent_only_values" in rule and set(v) <= set(rule["absent_only_values"]):
            out.append(make(absent_status(), worst=rule["absent_only_values"][0] in v))
        elif "missing_any" in rule:
            missing = [o for o in rule["missing_any"] if o not in v]
            if missing:
                out.append(make(absent_status(), worst=len(missing) == len(rule["missing_any"]),
                                detail="Not in place: " + "; ".join(missing)))
    return out


# ---------------------------------------------------------------------------
# Service layer
# ---------------------------------------------------------------------------
def _selections(s, assessment_id: int) -> dict[tuple[str, str], GapSelection]:
    rows = s.scalars(select(GapSelection).where(GapSelection.assessment_id == assessment_id))
    return {(g.gap_code, g.row_key or ""): g for g in rows}


def _sync_rows(s, assessment_id: int, gaps: list[GapResult]) -> None:
    """Persist the computed gaps (snapshot for reports); stale rows are removed."""
    existing = {(g.gap_code, g.row_key or ""): g for g in s.scalars(
        select(Gap).where(Gap.assessment_id == assessment_id))}
    wanted = {(g.code, g.row_key): g for g in gaps}
    for k, row in existing.items():
        if k not in wanted:
            s.delete(row)
    for k, g in wanted.items():
        row = existing.get(k) or Gap(assessment_id=assessment_id, gap_code=g.code,
                                     row_key=g.row_key, item_id=g.item_id)
        row.status, row.severity, row.binding = g.status, g.severity, g.binding
        row.requirement_ids, row.computed_at = g.requirement_ids, utcnow()
        s.add(row)


def current_gaps(actor, assessment_id: int) -> list[GapResult]:
    """Computed gaps with the State's selections attached (no effect on scores)."""
    from services import assessments as A
    from services import evidence as E

    answers = A.answer_set(actor, assessment_id)  # authorises assessment.read
    return gaps_with_selections(assessment_id, answers, E.evidence_rows(assessment_id))


def gaps_with_selections(assessment_id: int, answers: Q.AnswerSet,
                         evidence: list[dict]) -> list[GapResult]:
    """Internal (no authorisation)."""
    gaps = compute_gaps(Q.get(), rules(), answers, evidence)
    with session_scope() as s:
        _sync_rows(s, assessment_id, gaps)
        sel = _selections(s, assessment_id)
        for g in gaps:
            row = sel.get(g.key)
            if row is not None and g.needs_decision:
                g.selected, g.selection_note = row.selected, row.note
    return gaps


def select_gap(actor, assessment_id: int, code: str, row_key: str, selected: bool,
               note: str | None = None) -> None:
    """Record the State's answer to: 'Would you like to address this gap...?'"""
    if not isinstance(selected, bool):
        raise ValueError("Answer yes or no.")
    note = (note or "").strip()[:1000] or None
    with session_scope() as s:
        a = s.get(Assessment, assessment_id)
        if a is None:
            raise ValueError("Assessment not found.")
        authz.require(actor, "gap.select", a.state_code)
        state_code = a.state_code
    gap = next((g for g in current_gaps(actor, assessment_id)
                if g.code == code and g.row_key == row_key), None)
    if gap is None or not gap.needs_decision:
        raise ValueError("This gap is not open for a decision.")
    with session_scope() as s:
        row = _selections(s, assessment_id).get((code, row_key))
        old = None if row is None else {"selected": row.selected, "note": row.note}
        if old == {"selected": selected, "note": note}:
            return
        if row is None:
            row = GapSelection(assessment_id=assessment_id, gap_code=code, row_key=row_key,
                               selected=selected)
        row.selected, row.note = selected, note
        row.decided_by, row.decided_at = actor.user_id, utcnow()
        s.add(row)
        s.flush()
        audit.record(s, actor.user_id, "select", "gap_selection", row.id, field=code,
                     old=old, new={"selected": selected, "note": note})
        from services import workflow
        n = workflow.invalidate(s, assessment_id, f"Gap selection changed ({code})",
                                actor_id=actor.user_id)
    telemetry.log_event(actor, "gap_selection_changed", "gap", code, state_code,
                        meta={"selected": selected})
    workflow.log_invalidation(actor, assessment_id, n)


@dataclass
class GapReport:
    gaps: list[GapResult]
    awaiting_decision: list[GapResult] = field(default_factory=list)
    selected: list[GapResult] = field(default_factory=list)
    not_selected: list[GapResult] = field(default_factory=list)
    for_legal_review: list[GapResult] = field(default_factory=list)
    data_required: list[GapResult] = field(default_factory=list)
    excluded: list[GapResult] = field(default_factory=list)


def report(actor, assessment_id: int) -> GapReport:
    gaps = current_gaps(actor, assessment_id)
    r = GapReport(gaps=gaps)
    for g in gaps:
        if g.needs_decision:
            (r.awaiting_decision if g.selected is None
             else r.selected if g.selected else r.not_selected).append(g)
            if g.binding:
                r.for_legal_review.append(g)
        elif g.status == "data_required":
            r.data_required.append(g)
        else:
            r.excluded.append(g)
    return r


def selection_label(g: GapResult) -> str:
    if not g.needs_decision:
        return {"data_required": "Data required", "excluded": "Not applicable"}[g.status]
    return {None: "Awaiting decision", True: "Selected", False: "Not selected"}[g.selected]
