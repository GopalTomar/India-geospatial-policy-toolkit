"""Review workflow (confirmed decisions §3).

Complete assessment → Check-in / preview → Edit and regenerate → Confirm and generate →
Download and amend. A confirmation stores an immutable snapshot of every input and the hash
of the content generated from it; deliverables are rebuilt from that snapshot. Any later
change that alters the generated content invalidates the confirmation.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from datetime import date, datetime

from sqlalchemy import func, select

from core import clauses as C
from core import questionnaire as Q
from core.database import session_scope
from core.models import Assessment, AssessmentVersion, User, utcnow, utctoday
from services import audit, authz, telemetry, textguards
from services import scoring as S

CONFIRM_TEXT = ("I confirm the contents of this toolkit-generated draft. I understand this is "
                "not formal government approval or adoption.")
STAGES = (("assess", "Complete assessment"), ("preview", "Check-in / preview"),
          ("changes", "Edit and regenerate"), ("confirm", "Confirm and generate"),
          ("download", "Download and amend"))
EVIDENCED = ("verified", "documented_unverified")


class WorkflowError(ValueError):
    pass


# ---------------------------------------------------------------------------
# Invalidation
# ---------------------------------------------------------------------------
def invalidate(s, assessment_id: int, reason: str, actor_id: str | None = None) -> int:
    """Mark every still-valid confirmed version of the assessment as invalidated."""
    rows = s.scalars(select(AssessmentVersion).where(
        AssessmentVersion.assessment_id == assessment_id,
        AssessmentVersion.confirmed_at.is_not(None),
        AssessmentVersion.invalidated_at.is_(None))).all()
    for v in rows:
        v.invalidated_at, v.invalidated_reason = utcnow(), reason[:300]
        audit.record(s, actor_id, "invalidate", "assessment_version", v.id,
                     new={"reason": reason[:300]})
    if rows:
        a = s.get(Assessment, assessment_id)
        if a is not None:
            a.status = "in_progress"
    return len(rows)


def log_invalidation(actor, assessment_id: int, count: int) -> None:
    if count:
        with session_scope() as s:
            a = s.get(Assessment, assessment_id)
            state = a.state_code if a else None
        telemetry.log_event(actor, "confirmation_invalidated", "assessment", assessment_id,
                            state, meta={"versions": count})


def _valid_version(s, assessment_id: int) -> AssessmentVersion | None:
    return s.scalars(select(AssessmentVersion).where(
        AssessmentVersion.assessment_id == assessment_id,
        AssessmentVersion.confirmed_at.is_not(None),
        AssessmentVersion.invalidated_at.is_(None)).order_by(
        AssessmentVersion.version_no.desc())).first()


def recheck(actor, assessment_id: int, reason: str) -> bool:
    """After an authorised change: invalidate the confirmation if the content changed."""
    with session_scope() as s:
        v = _valid_version(s, assessment_id)
        if v is None:
            return False
        confirmed_hash = v.content_hash
    pkg = live_package(assessment_id)
    if content_hash(pkg) == confirmed_hash:
        return False
    with session_scope() as s:
        n = invalidate(s, assessment_id, reason, getattr(actor, "user_id", None))
    log_invalidation(actor, assessment_id, n)
    return bool(n)


# ---------------------------------------------------------------------------
# Snapshot (immutable inputs) and package (generated content)
# ---------------------------------------------------------------------------
_EV_KEYS = ("id", "item_id", "row_key", "evidence_type", "title", "issuer", "date",
            "page_clause", "url", "sha256", "has_file", "excerpt", "status",
            "effective_status", "confidence", "review_by")


def _iso(v):
    return v.isoformat() if isinstance(v, (date, datetime)) else v


def _ans(a: Q.Answer) -> dict:
    return {"state": a.state, "value": a.value, "text": a.text,
            "na_justification": a.na_justification, "respondent_id": a.respondent_id,
            "department": a.department, "reported_at": _iso(a.reported_at)}


def _unans(d: dict) -> Q.Answer:
    t = d.get("reported_at")
    return Q.Answer(d["state"], d.get("value"), d.get("text"), d.get("na_justification"),
                    respondent_id=d.get("respondent_id"), department=d.get("department"),
                    reported_at=datetime.fromisoformat(t) if t else None)


def snapshot(inp, legal_saved: dict, as_of: date) -> dict:
    from services import gaps as G
    from services import roadmap as R
    from services import scoring as S
    q = Q.get()
    return {
        "as_of": as_of.isoformat(),
        "state_code": inp.state_code, "state_name": inp.state_name, "mode": inp.mode,
        "answers": {k: _ans(v) for k, v in sorted(inp.answers.answers.items())},
        "rows": {k: {rk: _ans(a) for rk, a in sorted(rows.items())}
                 for k, rows in sorted(inp.answers.rows.items())},
        "evidence": [{k: _iso(e.get(k)) for k in _EV_KEYS} for e in inp.evidence],
        "gaps": [asdict(g) for g in inp.gaps],
        "organisations": dict(sorted(inp.organisations.items())),
        "disputes": inp.disputes,
        "comments": inp.comments,
        "legal": {rid: {k: _iso(v) for k, v in d.items()} for rid, d in legal_saved.items()},
        "polish": {str(k): v for k, v in sorted((inp.polish or {}).items())},
        "versions": {"questionnaire": q.version, "rubric": S.rubric().version,
                     "gap_rules": G.rules().version, "clauses": C.LIBRARY_STATUS,
                     "actions": R.library().version},
    }


def inputs_from_snapshot(snap: dict):
    from services import gaps as G
    from services import policy_builder as P
    answers = Q.AnswerSet(
        {k: _unans(v) for k, v in snap["answers"].items()},
        {k: {rk: _unans(a) for rk, a in rows.items()} for k, rows in snap["rows"].items()})
    evs = []
    for e in snap["evidence"]:
        e = dict(e)
        for k in ("date", "review_by"):
            if isinstance(e.get(k), str):
                e[k] = date.fromisoformat(e[k])
        evs.append(e)
    gaps = [G.GapResult(**g) for g in snap["gaps"]]
    return P.Inputs(snap["state_code"], snap["state_name"], snap["mode"], answers, evs, gaps,
                    dict(snap["organisations"]), list(snap.get("disputes", [])),
                    list(snap.get("comments", [])),
                    {int(k): v for k, v in snap.get("polish", {}).items()})


def _legal_from(snap: dict) -> dict:
    out = {}
    for rid, d in snap.get("legal", {}).items():
        d = dict(d)
        if isinstance(d.get("confirmed_at"), str):
            d["confirmed_at"] = datetime.fromisoformat(d["confirmed_at"])
        out[rid] = d
    return out


@dataclass
class Package:
    label: str
    inputs: object
    draft: object
    roadmap: object
    scores: object
    register: object
    as_of: date
    version_no: int | None = None
    confirmed_at: datetime | None = None
    legal_saved: dict = field(default_factory=dict)


def build_package(inp, legal_saved: dict, as_of: date, label: str,
                  version_no: int | None = None, confirmed_at=None) -> Package:
    from services import legal_register as L
    from services import policy_builder as P
    from services import roadmap as R
    from services import scoring as S
    draft = P.build(inp)
    draft.label = label
    rm = R.build(inp)
    rm.label = label
    scores = S.compute(Q.get(), S.rubric(), inp.answers, inp.evidence)
    reg = L.assemble(L.proposals(inp.answers, inp.evidence, inp.gaps), legal_saved, as_of)
    textguards.require_clean(draft.full_text(), "policy")
    return Package(label, inp, draft, rm, scores, reg, as_of, version_no, confirmed_at,
                   legal_saved)


def live_package(assessment_id: int, label: str = textguards.DRAFT_LABEL,
                 today: date | None = None) -> Package:
    """Internal (no authorisation)."""
    from services import legal_register as L
    from services import policy_builder as P
    inp = P.load_inputs(assessment_id)
    props = L.proposals(inp.answers, inp.evidence, inp.gaps)
    saved = L.saved_decisions(assessment_id, props)
    return build_package(inp, saved, today or utctoday(), label)


def digest(pkg: Package) -> dict:
    """Canonical content: everything a confirmation covers (labels and dates excluded)."""
    d = pkg.draft
    return {
        "policy": [(p.number, p.text, p.footnote_ids) for p in d.paragraphs()],
        "footnotes": [(f.id, f.text) for f in d.footnotes],
        "data_requests": [(r.item_id, r.row_key, r.reason, r.department, r.official_source)
                          for r in d.data_requests],
        "roadmap": [(a.action_id, a.phase, a.owner_type, a.depends_on,
                     a.order_or_notification_may_be_required, a.relevant_authority_type,
                     [(k.kpi_id, k.baseline_text) for k in a.kpis]) for a in pkg.roadmap.actions],
        "scores": {"dimensions": {n: (x.claimed, x.evidenced, x.coverage, x.evidence_quality,
                                      x.status) for n, x in pkg.scores.dimensions.items()},
                   "composite": (pkg.scores.claimed_composite, pkg.scores.evidenced_composite,
                                 pkg.scores.tier, pkg.scores.tier_status)},
        "register": [(r.requirement.id, r.display_status, r.confirmed, r.reason,
                      r.quoted_state_text, r.quoted_national_text) for r in pkg.register.rows],
        "gaps": [(g.code, g.status, g.selected, g.selection_note) for g in pkg.inputs.gaps],
        "disputes": pkg.inputs.disputes,
        "comments": pkg.inputs.comments,
    }


def content_hash(pkg: Package) -> str:
    raw = json.dumps(digest(pkg), sort_keys=True, default=str, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Status, preview, confirmation
# ---------------------------------------------------------------------------
@dataclass
class Meter:
    asked: int
    answered: int
    documented: int
    verified: int


@dataclass
class VersionInfo:
    id: int
    version_no: int
    confirmed_by: str | None
    confirmed_at: datetime | None
    invalidated_at: datetime | None
    invalidated_reason: str | None
    content_hash: str
    confirmer_role: str | None = None
    confirmer_department: str | None = None

    @property
    def valid(self) -> bool:
        return self.invalidated_at is None

    @property
    def confirmation_text(self) -> str:
        """Role and department, never a personal name (owner decision)."""
        c = self.confirmed_at
        when = f"{c.day} {c:%B %Y}" if c else "an unknown date"
        return (f"Confirmed by {self.confirmer_role or 'State representative'}, "
                f"{self.confirmer_department or '[department not recorded]'}, on {when}")


@dataclass
class WorkflowStatus:
    meter: Meter
    awaiting_decisions: list[str]
    open_disputes: list[str]
    data_requests: int
    outstanding: list[str]
    latest: VersionInfo | None
    can_confirm: bool
    blockers: list[str]

    @property
    def confirmed_and_valid(self) -> bool:
        return self.latest is not None and self.latest.valid


def _item_meter(q, inp, best, i) -> tuple[bool, bool, bool]:
    """(answered, documented or verified, verified) for one visible item."""
    item = q.items[i]
    if item.is_table:
        ok = any(a.state in ("answered", "not_applicable")
                 for a in inp.answers.rows.get(i, {}).values())
    else:
        a = inp.answers.answers.get(i)
        ok = a is not None and a.state in ("answered", "not_applicable")
    sts = best.get(i, set()) if ok else set()
    return ok, bool(sts & {"verified", "documented_unverified"}), "verified" in sts


def meter_by_dimension(inp) -> dict[int, Meter]:
    """Evidence meter per dimension: questions asked, answered, documented, verified."""
    q = Q.get()
    best: dict[str, set] = {}
    for e in inp.evidence:
        best.setdefault(e["item_id"], set()).add(e["effective_status"])
    out = {d: Meter(0, 0, 0, 0) for d in q.dimensions}
    for i in Q.visible_items(q, inp.answers):
        m = out[q.items[i].dimension]
        ok, doc, ver = _item_meter(q, inp, best, i)
        m.asked += 1
        m.answered += ok
        m.documented += doc
        m.verified += ver
    return out


def meter(inp) -> Meter:
    ms = meter_by_dimension(inp).values()
    return Meter(*(sum(getattr(m, f) for m in ms)
                   for f in ("asked", "answered", "documented", "verified")))


@dataclass
class Progress:
    """Light summary for the sidebar stepper (no policy build)."""
    meter: Meter
    by_dimension: dict[int, Meter]
    awaiting_decisions: int
    open_disputes: int
    latest: VersionInfo | None


def progress(actor, assessment_id: int) -> Progress:
    from services import policy_builder as P
    authz.require(actor, "assessment.read", _state(assessment_id))
    inp = P.load_inputs(assessment_id)
    dims = meter_by_dimension(inp)
    awaiting = sum(1 for g in inp.gaps if g.needs_decision and g.selected is None)
    disputes = sum(1 for a in inp.answers.answers.values() if a.state == "disputed") + \
        sum(1 for rows in inp.answers.rows.values() for a in rows.values()
            if a.state == "disputed")
    vs = _versions(assessment_id)
    return Progress(meter(inp), dims, awaiting, disputes, vs[-1] if vs else None)


def _versions(assessment_id: int) -> list[VersionInfo]:
    with session_scope() as s:
        rows = s.scalars(select(AssessmentVersion).where(
            AssessmentVersion.assessment_id == assessment_id,
            AssessmentVersion.confirmed_at.is_not(None)).order_by(
            AssessmentVersion.version_no)).all()
        return [VersionInfo(v.id, v.version_no, v.confirmed_by, v.confirmed_at,
                            v.invalidated_at, v.invalidated_reason, v.content_hash,
                            (v.snapshot or {}).get("confirmation", {}).get("role"),
                            (v.snapshot or {}).get("confirmation", {}).get("department"))
                for v in rows]


def _state(assessment_id: int) -> str:
    with session_scope() as s:
        a = s.get(Assessment, assessment_id)
        if a is None:
            raise WorkflowError("Assessment not found.")
        return a.state_code


def versions(actor, assessment_id: int) -> list[VersionInfo]:
    authz.require(actor, "assessment.read", _state(assessment_id))
    return _versions(assessment_id)


def status(actor, assessment_id: int, pkg: Package | None = None) -> WorkflowStatus:
    state = _state(assessment_id)
    authz.require(actor, "preview.view", state)
    pkg = pkg or live_package(assessment_id)
    inp = pkg.inputs
    awaiting = [g.code for g in inp.gaps if g.needs_decision and g.selected is None]
    disputes = sorted({i for i, a in inp.answers.answers.items() if a.state == "disputed"} |
                      {f"{i} {rk}" for i, rows in inp.answers.rows.items()
                       for rk, a in rows.items() if a.state == "disputed"})
    vs = _versions(assessment_id)
    latest = vs[-1] if vs else None
    blockers = []
    if not authz.allowed(actor, "version.confirm", state):
        blockers.append("Only the State representative of this State/UT can confirm.")
    if awaiting:
        blockers.append(f"{len(awaiting)} gap decision(s) awaiting: " + ", ".join(awaiting))
    if disputes:
        blockers.append("Disputed answers to resolve: " + ", ".join(disputes))
    if latest is not None and latest.valid and latest.content_hash == content_hash(pkg):
        blockers.append(f"Version {latest.version_no} is already confirmed and unchanged.")
    return WorkflowStatus(meter(inp), awaiting, disputes, len(pkg.draft.data_requests),
                          pkg.draft.outstanding, latest, not blockers, blockers)


def preview(actor, assessment_id: int) -> Package:
    state = _state(assessment_id)
    authz.require(actor, "preview.view", state)
    pkg = live_package(assessment_id)
    telemetry.log_event(actor, "preview_opened", "assessment", assessment_id, state)
    return pkg


def confirm(actor, assessment_id: int, statement: str, ticked: bool) -> int:
    """Confirm the current content; returns the new version number."""
    state = _state(assessment_id)
    authz.require(actor, "version.confirm", state)
    if not ticked or statement != CONFIRM_TEXT:
        raise WorkflowError("Tick the confirmation statement to confirm.")
    pkg = live_package(assessment_id)
    st = status(actor, assessment_id, pkg)
    if not st.can_confirm:
        raise WorkflowError(" ".join(st.blockers))
    snap = snapshot(pkg.inputs, pkg.legal_saved, pkg.as_of)
    # the hash is taken from content rebuilt from the snapshot, so the confirmed version and
    # the deliverables generated from it are the same content
    rebuilt = build_package(inputs_from_snapshot(snap), _legal_from(snap), pkg.as_of,
                            textguards.FINAL_LABEL)
    h = content_hash(rebuilt)
    with session_scope() as s:
        n = (s.scalar(select(func.max(AssessmentVersion.version_no)).where(
            AssessmentVersion.assessment_id == assessment_id)) or 0) + 1
        invalidate(s, assessment_id, f"Superseded by version {n}", actor.user_id)
        u = s.get(User, actor.user_id)
        # role and department only; the person's name stays in the audit log
        snap = {**snap, "confirmation": {
            "role": "State representative",
            "department": (u.department or u.organisation) if u else None}}
        v = AssessmentVersion(assessment_id=assessment_id, version_no=n, content_hash=h,
                              snapshot=snap, label=textguards.FINAL_LABEL,
                              confirmed_by=actor.user_id, confirmed_at=utcnow())
        s.add(v)
        s.flush()
        s.get(Assessment, assessment_id).status = "confirmed"
        audit.record(s, actor.user_id, "confirm", "assessment_version", v.id,
                     new={"version_no": n, "content_hash": h, "statement": CONFIRM_TEXT})
    telemetry.log_event(actor, "version_confirmed", "assessment", assessment_id, state,
                        meta={"version_no": n})
    return n


def _package_from_version(v: AssessmentVersion) -> Package:
    snap = dict(v.snapshot)
    return build_package(inputs_from_snapshot(snap), _legal_from(snap),
                         date.fromisoformat(snap["as_of"]), textguards.FINAL_LABEL,
                         v.version_no, v.confirmed_at)


def confirmed_package(actor, assessment_id: int, version_no: int | None = None) -> Package:
    """The confirmed content, rebuilt from its immutable snapshot (FINAL DRAFT label)."""
    state = _state(assessment_id)
    authz.require(actor, "deliverable.download", state)
    with session_scope() as s:
        q = select(AssessmentVersion).where(AssessmentVersion.assessment_id == assessment_id,
                                            AssessmentVersion.confirmed_at.is_not(None))
        q = q.where(AssessmentVersion.version_no == version_no) if version_no else \
            q.where(AssessmentVersion.invalidated_at.is_(None))
        v = s.scalars(q.order_by(AssessmentVersion.version_no.desc())).first()
        if v is None:
            raise WorkflowError("There is no valid confirmed version.")
        pkg, h = _package_from_version(v), v.content_hash
    if content_hash(pkg) != h:
        raise WorkflowError("The confirmed version could not be reproduced exactly; "
                            "contact the administrator.")
    return pkg


# ---------------------------------------------------------------------------
# Edit and regenerate: dependency map and change summary
# ---------------------------------------------------------------------------
def _r(x: float | None) -> str:
    return "—" if x is None else f"{x:.1f}"


def dependency_map() -> dict[str, dict[str, list[str]]]:
    """item → gap codes → clauses → actions (+ requirements and KPIs it feeds)."""
    from core import content
    from services import gaps as G
    from services import roadmap as R
    out: dict[str, dict[str, set]] = {}

    def node(i):
        return out.setdefault(i, {"gaps": set(), "clauses": set(), "actions": set(),
                                  "requirements": set(), "kpis": set()})
    for i, rule in G.rules().items.items():
        n = node(i)
        n["gaps"].add(rule["code"])
        n["clauses"] |= set(rule["clauses"])
        n["actions"] |= set(rule["actions"])
    for c in C.library().clauses.values():
        refs = {c.item} if c.item else set()
        for v in c.variants:
            for t in v.text:
                refs |= {arg for _, kind, arg in C.slots(t) if kind not in ("state", "source")}
        for i in refs:
            node(i)["clauses"].add(c.clause_id)
    for r in content.requirements().values():
        for i in r.tested_by:
            node(i)["requirements"].add(r.id)
    for k in R.library().kpis.values():
        node(k.baseline_item)["kpis"].add(k.id)
    return {i: {k: sorted(v) for k, v in d.items()} for i, d in sorted(out.items())}


@dataclass
class ChangeSummary:
    against_version: int | None
    changed_items: list[str]
    affected: dict[str, list[str]]
    paragraphs_added: list[str]
    paragraphs_removed: list[str]
    actions_added: list[str]
    actions_removed: list[str]
    score_changes: list[str]
    register_changes: list[str]
    gap_changes: list[str]

    @property
    def empty(self) -> bool:
        return not (self.changed_items or self.paragraphs_added or self.paragraphs_removed or
                    self.actions_added or self.actions_removed or self.score_changes or
                    self.register_changes or self.gap_changes)


def _item_fingerprints(inp) -> dict[str, str]:
    fp: dict[str, list] = {}
    for i, a in inp.answers.answers.items():
        fp.setdefault(i, []).append((a.state, repr(a.value), a.text, a.na_justification))
    for i, rows in inp.answers.rows.items():
        for rk, a in sorted(rows.items()):
            fp.setdefault(i, []).append((rk, a.state, repr(a.value), a.text))
    for e in inp.evidence:
        fp.setdefault(e["item_id"], []).append(
            ("ev", e["id"], e["effective_status"], e.get("title"), _iso(e.get("date"))))
    return {i: repr(sorted(v, key=repr)) for i, v in fp.items()}


def _item_key(i: str) -> tuple[int, ...]:
    return tuple(int(x) for x in i.split("."))


def compare(old: Package | None, new: Package) -> ChangeSummary:
    if old is None:
        return ChangeSummary(None, [], {}, [], [], [], [], [], [], [])
    fo, fn = _item_fingerprints(old.inputs), _item_fingerprints(new.inputs)
    changed = sorted({i for i in set(fo) | set(fn) if fo.get(i) != fn.get(i)}, key=_item_key)
    dmap = dependency_map()
    affected: dict[str, set] = {}
    for i in changed:
        for k, v in dmap.get(i, {}).items():
            affected.setdefault(k, set()).update(v)
    po = {p.text: p.number for p in old.draft.paragraphs()}
    pn = {p.text: p.number for p in new.draft.paragraphs()}
    ao = {a.action_id for a in old.roadmap.actions}
    an = {a.action_id for a in new.roadmap.actions}
    scores = []
    for n, d in new.scores.dimensions.items():
        o = old.scores.dimensions.get(n)
        if o and (o.claimed, o.evidenced, o.status) != (d.claimed, d.evidenced, d.status):
            scores.append(f"Dimension {n}: {S.CLAIMED_LABEL} {_r(o.claimed)} → "
                          f"{_r(d.claimed)}; evidenced score {S.evidenced_text(o.evidenced_shown)}"
                          f" → {S.evidenced_text(d.evidenced_shown)}; {o.status} → {d.status}")
    ro = {r.requirement.id: r.display_status for r in old.register.rows}
    regs = [f"{r.requirement.id}: {ro.get(r.requirement.id)} → {r.display_status}"
            for r in new.register.rows if ro.get(r.requirement.id) != r.display_status]

    def label(st):
        if st is None:
            return "no gap"
        status, selected = st
        if status in ("identified", "reported_absence"):
            return {None: "awaiting decision", True: "selected", False: "not selected"}[selected]
        return status.replace("_", " ")
    go = {g.code: (g.status, g.selected) for g in old.inputs.gaps}
    gn = {g.code: (g.status, g.selected) for g in new.inputs.gaps}
    gaps = [f"{c}: {label(go.get(c))} → {label(gn.get(c))}" for c in sorted(set(go) | set(gn))
            if go.get(c) != gn.get(c)]
    return ChangeSummary(old.version_no, changed, {k: sorted(v) for k, v in affected.items()},
                         [f"{pn[t]} {t}" for t in pn if t not in po],
                         [f"{po[t]} {t}" for t in po if t not in pn],
                         sorted(an - ao), sorted(ao - an), scores, regs, gaps)


def change_summary(actor, assessment_id: int) -> ChangeSummary:
    """Changes since the latest confirmed version (valid or invalidated)."""
    state = _state(assessment_id)
    authz.require(actor, "preview.view", state)
    vs = _versions(assessment_id)
    new = live_package(assessment_id)
    if not vs:
        return compare(None, new)
    with session_scope() as s:
        old = _package_from_version(s.get(AssessmentVersion, vs[-1].id))
    return compare(old, new)
