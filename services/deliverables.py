"""The six deliverables (confirmed decisions §1), built from a workflow package.

1 State Geospatial Assessment Report        DOCX, PDF
2 Draft State Geospatial Policy             DOCX (editable), PDF, MD
3 Legal and Regulatory Alignment Register   XLSX, PDF
4 Geospatial Data and Institutional Register XLSX, PDF
5 Implementation Roadmap                    XLSX, PDF
6 Evidence and Consultation Annex           XLSX, PDF
plus package.json and a ZIP with MANIFEST.txt. Files are generated in memory; only their
hashes and metadata are stored.
"""
from __future__ import annotations

import hashlib
import io
import json
import zipfile
from dataclasses import dataclass, field
from datetime import UTC, datetime

import config
from core import questionnaire as Q
from core.database import session_scope
from core.models import Export
from exporters import docx_writer, md_writer, pdf_writer, xlsx_writer
from exporters.model import (
    Bullets,
    Document,
    Heading,
    Para,
    Sheet,
    Table,
    Workbook,
    cell,
    workbook_as_document,
)
from services import authz, telemetry, textguards
from services import gaps as G
from services import legal_register as L
from services import scoring as S
from services import workflow as W

EVIDENCED = ("verified", "documented_unverified")
UNVERIFIED_NOTE = "DRAFT – contains unverified items"
RANKED_ITEMS = ("1.9", "2.8", "3.8", "4.8", "5.9", "6.8")
DELIVERABLES = (
    ("assessment_report", "State Geospatial Assessment Report", ("docx", "pdf")),
    ("draft_policy", "Draft State Geospatial Policy", ("docx", "pdf", "md")),
    ("legal_register", "Legal and Regulatory Alignment Register", ("xlsx", "pdf")),
    ("data_register", "Geospatial Data and Institutional Register", ("xlsx", "pdf")),
    ("roadmap", "Implementation Roadmap", ("xlsx", "pdf")),
    ("annex", "Evidence and Consultation Annex", ("xlsx", "pdf")),
)


# ---------------------------------------------------------------------------
# Evidence helpers
# ---------------------------------------------------------------------------
class _Ev:
    def __init__(self, inp):
        self.inp = inp
        self.by: dict[tuple[str, str], list[dict]] = {}
        for e in inp.evidence:
            if e["effective_status"] != "returned":
                self.by.setdefault((e["item_id"], e.get("row_key") or ""), []).append(e)

    def evs(self, item_id: str, row_key: str = "") -> list[dict]:
        out = list(self.by.get((item_id, row_key), []))
        if row_key:
            out += self.by.get((item_id, ""), [])
        return out

    def answer(self, item_id: str, row_key: str = ""):
        if row_key:
            return self.inp.answers.rows.get(item_id, {}).get(row_key)
        return self.inp.answers.answers.get(item_id)

    def status(self, item_id: str, row_key: str = "") -> str:
        a = self.answer(item_id, row_key)
        if a is None and not row_key and item_id in self.inp.answers.rows:
            rows = self.inp.answers.rows[item_id].values()
            if any(r.state == "disputed" for r in rows):
                return "disputed"
            a = next((r for r in rows if r.state == "answered"), None)
        if a is None or a.state in ("skipped", "do_not_know"):
            return "null"
        if a.state == "disputed":
            return "disputed"
        if a.state == "not_applicable":
            return "not_applicable"
        sts = {e["effective_status"] for e in self.evs(item_id, row_key)}
        for s in ("verified", "documented_unverified", "expired", "self_declared"):
            if s in sts:
                return s
        return "self_declared"

    def confidence(self, item_id: str, row_key: str = "") -> str | None:
        st = self.status(item_id, row_key)
        if st == "verified":
            cs = [e.get("confidence") for e in self.evs(item_id, row_key)
                  if e["effective_status"] == "verified"]
            return "H" if "H" in cs else "M"
        return {"documented_unverified": "M", "self_declared": "L", "expired": "L"}.get(st)

    def source_ids(self, item_id: str, row_key: str = "") -> str | None:
        ids = [f"EV-{e['id']}" for e in self.evs(item_id, row_key)
               if e["effective_status"] in EVIDENCED]
        return "; ".join(ids) or None


def _value(v) -> str:
    if v is None:
        return ""
    if isinstance(v, list):
        return "; ".join(str(x) for x in v)
    return str(v)


def _pct(x) -> str:
    return "—" if x is None else f"{x * 100:.0f}%"


def _num(x, nd=1) -> str:
    return "—" if x is None else f"{x:.{nd}f}"


STATUS_TEXT = {"published": "Published", "provisional": "Provisional (evidence quality below "
               "threshold)", "insufficient": "Insufficient evidence"}


# ---------------------------------------------------------------------------
# 1. Assessment Report
# ---------------------------------------------------------------------------
def assessment_report(pkg) -> Document:
    inp, sc, q = pkg.inputs, pkg.scores, Q.get()
    doc = Document(f"State Geospatial Assessment Report — {inp.state_name}", pkg.label)
    doc.add(Heading(1, "About this report"))
    doc.add(Para(f"This report sets out the geospatial readiness of {inp.state_name} as "
                 "recorded in the toolkit, the evidence behind each answer, and the gaps "
                 "identified. It is a working document for the State; it is not an approved "
                 "assessment by any authority."))
    cov, qual = sc.thresholds.get("coverage"), sc.thresholds.get("evidence_quality")
    doc.add(Para(f"{S.CLAIMED_LABEL}: it counts every answer as reported and is not the "
                 "State's readiness score. Evidenced scores count only answers backed by "
                 "Verified or Documented evidence. An evidenced score is shown for a dimension "
                 f"only when it has coverage of at least {_pct(cov)} and evidence quality of "
                 f"at least {_num(qual, 2)}; other dimensions are marked \"insufficient "
                 "evidence\". The evidenced composite and the tier are shown only when every "
                 "dimension passes. \"Do not know\", disputed and justified \"Not "
                 "applicable\" answers are excluded from the calculation, never counted as "
                 "zero.", style="body"))
    doc.add(Para(f"Scoring rubric {sc.rubric_version} ({sc.rubric_status}); questionnaire "
                 f"{sc.questionnaire_version}.", style="caption"))
    doc.add(Heading(1, "Readiness summary"))
    tier = sc.tier if sc.tier_status == "published" else \
        f"Not published ({sc.tier_status})"
    doc.add(Table(["Measure", "Value"], [
        [f"{S.CLAIMED_LABEL} (composite, 0–100)", _num(sc.claimed_composite)],
        ["Evidenced composite (0–100)", S.evidenced_text(sc.evidenced_composite_shown)],
        ["Tier (on the evidenced composite)", tier]], widths=[2, 3]))
    doc.add(Heading(1, "By dimension"))
    rows = []
    for d in sc.dimensions.values():
        rows.append([f"{d.dimension}. {d.title}", _num(d.claimed),
                     S.evidenced_text(d.evidenced_shown),
                     _pct(d.coverage), _num(d.evidence_quality, 2),
                     STATUS_TEXT.get(d.status, d.status), ", ".join(d.missing_items) or "—",
                     ", ".join(d.to_verify) or "—"])
    doc.add(Table(["Dimension", S.CLAIMED_LABEL, "Evidenced score", "Coverage",
                   "Evidence quality",
                   "Status", "Missing answers", "To verify"], rows,
                  widths=[2.4, 1.25, 1.35, 1.25, 1.25, 1.8, 1.5, 1.6]))
    doc.add(Heading(1, "Gaps identified"))
    doc.add(Para("A gap is recorded where an applicable answer shows that a capability or "
                 "arrangement is absent. Whether to address it in this policy is the State's "
                 "decision; that decision does not change any score.", style="caption"))
    grows = []
    for g in inp.gaps:
        grows.append([g.code, g.item_id, g.title + (f" — {g.row_label}" if g.row_label else ""),
                      g.status.replace("_", " "), (g.evidence_status or "").replace("_", " "),
                      g.severity or "—", "Yes" if g.binding else "No", G.selection_label(g),
                      g.selection_note or ""])
    doc.add(Table(["Gap", "Question", "Description", "Status", "Evidence", "Severity",
                   "Binding", "Decision", "Note"], grows or [["—"] * 9],
                  widths=[1, 1, 4, 1.5, 1.5, 1, 1, 1.5, 2]))
    doc.add(Heading(1, "Disputed answers"))
    if not inp.disputes:
        doc.add(Para("No answer is disputed.", style="caption"))
    for d in inp.disputes:
        label = f"Question {d['item_id']}" + (f", row {d['row_key']}" if d["row_key"] else "")
        doc.add(Para(f"{label}: {q.items[d['item_id']].text}", style="label"))
        doc.add(Bullets([f"As reported by {p.get('reported_by') or 'a State respondent'}"
                         f"{(' on ' + p['reported_on']) if p.get('reported_on') else ''}: "
                         f"{p['state'].replace('_', ' ') if p['state'] != 'answered' else _value(p['value'])}"
                         f"{(' — ' + p['text']) if p.get('text') else ''}"
                         for p in d["positions"]]))
    doc.add(Heading(1, "Barriers and priorities, as ranked by the State"))
    for i in RANKED_ITEMS:
        a = inp.answers.answers.get(i)
        val = "; ".join(f"({n}) {x}" for n, x in enumerate(a.value, 1)) \
            if a and a.state == "answered" and a.value else "Not answered"
        doc.add(Para(f"{q.items[i].text} {val}", number=i))
    doc.add(Heading(1, "For legal review"))
    doc.add(Para(G.LEGAL_REVIEW_NOTE, style="warning"))
    binding = [g for g in inp.gaps if g.binding]
    items = [f"{g.code} {g.title} (requirements {', '.join(g.requirement_ids)}) — "
             f"{G.selection_label(g)}" for g in binding]
    items += [f"{r.requirement.id} {r.requirement.text} — {r.display_status}"
              + ("" if r.confirmed else " (not yet confirmed by a reviewer)")
              for r in pkg.register.for_legal_review]
    doc.add(Bullets(items) if items else Para("Nothing is flagged for legal review.",
                                              style="caption"))
    doc.add(Para(L.DISCLAIMER, style="note"))
    doc.add(Heading(1, "Data still required"))
    doc.add(Para(f"{len(pkg.draft.data_requests)} item(s) of information are still required. "
                 "Each is listed, with the department and the official source to consult, in "
                 "the Evidence and Consultation Annex."))
    if pkg.register.stale_sources:
        doc.add(Para("Some cited national sources were last checked more than 180 days ago: "
                     + ", ".join(s.id for s in pkg.register.stale_sources) + ".",
                     style="warning"))
    return doc


# ---------------------------------------------------------------------------
# 2. Draft Policy
# ---------------------------------------------------------------------------
def needs_unverified_note(pkg) -> bool:
    ev = _Ev(pkg.inputs)
    for p in pkg.draft.paragraphs():
        if p.placeholders:
            return True
        if p.kind in ("provision", "finding"):
            for i in p.item_ids:
                if ev.status(i) not in EVIDENCED and ev.status(i) != "not_applicable":
                    return True
    return False


def draft_policy(pkg) -> Document:
    d = pkg.draft
    notes = {f.id: f.text for f in d.footnotes}
    doc = Document(d.title, pkg.label,
                   header_note=UNVERIFIED_NOTE if needs_unverified_note(pkg) else None)
    for s in d.sections:
        doc.add(Heading(1, f"{s.number}. {s.title}"))
        for p in s.paragraphs:
            doc.add(Para(p.text, number=p.number, footnotes=[notes[i] for i in p.footnote_ids],
                         style="body" if p.kind != "note" else "caption"))
    doc.add(Heading(1, "Annex A. Data Request list"))
    if d.data_requests:
        doc.add(Table(["Question", "Reason", "Department", "Official source to consult"],
                      [[r.item_id + (f" {r.row_label}" if r.row_label else ""), r.reason,
                        r.department, r.official_source] for r in d.data_requests],
                      widths=[1, 2, 2, 3]))
    else:
        doc.add(Para("No information is outstanding.", style="caption"))
    return doc


# ---------------------------------------------------------------------------
# 3. Legal and Regulatory Alignment Register
# ---------------------------------------------------------------------------
def legal_register(pkg) -> Workbook:
    reg = pkg.register
    conf_by_ev = {e["id"]: e for e in pkg.inputs.evidence}

    def conf(r):
        cs = [conf_by_ev[i].get("confidence") or ("M" if conf_by_ev[i]["effective_status"]
                                                    in EVIDENCED else None)
              for i in r.proposal.evidence_ids if i in conf_by_ev]
        return "H" if "H" in cs else ("M" if "M" in cs else None)
    rows = []
    for r in reg.rows:
        s = r.source
        rows.append([r.requirement.id, r.requirement.text, s.title, s.issuer, s.date, s.url,
                     s.checked_on.isoformat(), r.requirement.clause_ref or "Not yet read from "
                     "the primary text", "Yes" if r.requirement.binding else "No",
                     ", ".join(r.requirement.tested_by), r.proposal.status, r.proposal.reason,
                     r.display_status, "Yes" if r.confirmed else "No", r.reason,
                     r.quoted_state_text, r.quoted_national_text, conf(r),
                     r.requirement.source_id])
    sheets = [
        Sheet("Requirements", ["requirement_id", "requirement", "instrument", "issuer", "date",
                               "url", "checked_on", "clause_ref", "binding", "tested_by",
                               "engine_proposal", "proposal_reason", "status",
                               "confirmed_by_reviewer", "reviewer_reason", "quoted_state_text",
                               "quoted_national_text", "confidence", "source_id"], rows),
        Sheet("Counts by status", ["status", "requirements", "confidence", "source_id"],
              [[k, v, None, "register"] for k, v in reg.counts.items()],
              note="Statuses are not added into a score."),
        Sheet("Unresolved", ["requirement_id", "requirement", "status", "issue", "confidence",
                             "source_id"],
              [[r.requirement.id, r.requirement.text, r.display_status,
                "Not yet confirmed by a reviewer" if not r.confirmed else r.proposal.reason,
                conf(r), r.requirement.source_id] for r in reg.unresolved]),
        Sheet("For legal review", ["requirement_id", "requirement", "binding", "status",
                                   "confidence", "source_id"],
              [[r.requirement.id, r.requirement.text,
                "Yes" if r.requirement.binding else "No", r.display_status, conf(r),
                r.requirement.source_id] for r in reg.for_legal_review],
              note=G.LEGAL_REVIEW_NOTE),
    ]
    note = L.DISCLAIMER
    if reg.stale_sources:
        note += " Sources last checked more than 180 days ago: " + \
            ", ".join(s.id for s in reg.stale_sources) + "."
    return Workbook(f"Legal and Regulatory Alignment Register — {pkg.inputs.state_name}",
                    pkg.label, sheets, note=note)


# ---------------------------------------------------------------------------
# 4. Geospatial Data and Institutional Register
# ---------------------------------------------------------------------------
def _table_sheet(name, item_id, pkg, ev, note=None) -> Sheet:
    q = Q.get()
    item = q.items[item_id]
    cols = [c.key for c in item.table.columns]
    shown = [f"answer_{c}" if c in xlsx_writer.REQUIRED else c for c in cols]
    labels = {r.key: r.label for r in item.table.rows}
    answered = pkg.inputs.answers.rows.get(item_id, {})
    keys = [r.key for r in item.table.rows] if not item.table.register else list(answered)
    rows = []
    for k in keys:
        a = answered.get(k)
        v = (a.value or {}) if a and a.state == "answered" else {}
        label = labels.get(k) or v.get("row_label") or k
        st = ev.status(item_id, k) if a else "null"
        if a and a.state == "not_applicable":
            st = "not_applicable"
        rows.append([label] + [_value(v.get(c)) for c in cols]
                    + [st, ev.confidence(item_id, k) if a else None,
                       ev.source_ids(item_id, k) if a else None])
    first = "row" if item.table.register else "entry"
    return Sheet(name, [first] + shown + ["status", "confidence", "source_id"], rows,
                 note=note or f"Question {item_id}: {item.text}")


def _qa_rows(pkg, ev, item_ids) -> list[list]:
    q = Q.get()
    rows = []
    for i in item_ids:
        a = pkg.inputs.answers.answers.get(i)
        state = a.state if a else "not answered"
        val = _value(a.value) if a and a.state == "answered" else state.replace("_", " ")
        rows.append([i, q.items[i].text, val, (a.text or "") if a else "", ev.status(i),
                     ev.confidence(i), ev.source_ids(i)])
    return rows


def data_register(pkg) -> Workbook:
    ev = _Ev(pkg.inputs)
    cols = ["question", "text", "answer", "detail", "status", "confidence", "source_id"]
    sheets = [
        _table_sheet("Custodianship (1.8)", "1.8", pkg, ev),
        _table_sheet("Foundational data (2.5)", "2.5", pkg, ev),
        Sheet("Authoritative sources (2.6)", cols, _qa_rows(pkg, ev, ["2.6", "2.7"])),
        _table_sheet("Systems register (2.2)", "2.2", pkg, ev),
        Sheet("Platforms (3.1-3.7)", cols,
              _qa_rows(pkg, ev, ["3.1", "3.2", "3.3", "3.4", "3.5", "3.7"])),
        _table_sheet("Services by user (3.6)", "3.6", pkg, ev),
        Sheet("Standards (2.3, 2.4)", cols, _qa_rows(pkg, ev, ["2.3", "2.4"])),
    ]
    return Workbook(f"Geospatial Data and Institutional Register — {pkg.inputs.state_name}",
                    pkg.label, sheets,
                    note="Status shows the evidence behind each entry: verified, "
                         "documented_unverified, self_declared, disputed, expired or null "
                         "(not known). Blank values are unknown, not zero.")


# ---------------------------------------------------------------------------
# 5. Implementation Roadmap
# ---------------------------------------------------------------------------
def roadmap(pkg) -> Workbook:
    rm, ev = pkg.roadmap, _Ev(pkg.inputs)
    gaps = {g.code: g for g in pkg.inputs.gaps}
    actions, kpis = [], []
    for a in rm.actions:
        g0 = gaps.get(a.gap_codes[0])
        actions.append([a.phase_label, a.action_id, a.title, ", ".join(a.gap_codes),
                        a.owner_type, "Named in evidence" if a.owner_named_in_evidence
                        else "Institution type", ", ".join(a.depends_on),
                        ", ".join(a.dependencies_outside_roadmap),
                        "Yes" if a.order_or_notification_may_be_required else "No",
                        a.relevant_authority_type or "",
                        g0.status.replace("_", " ") if g0 else None,
                        ev.confidence(g0.item_id) if g0 else None, ", ".join(a.gap_codes)])
        for k in a.kpis:
            kpis.append([k.kpi_id, a.action_id, k.definition, k.baseline_text,
                         k.baseline_note, "", "baseline from evidence" if k.baseline_text
                         else "no baseline", ev.confidence(g0.item_id) if g0 and k.baseline_text
                         else None,
                         f"EV-{k.baseline_evidence_id}" if k.baseline_evidence_id else None])
    not_sel = [[g.code, g.item_id, g.title, "not selected", None, g.code]
               for g in pkg.inputs.gaps if g.needs_decision and g.selected is False]
    sheets = [
        Sheet("Actions", ["phase", "action_id", "action", "addresses_gaps", "owner",
                          "owner_basis", "depends_on", "depends_on_outside_roadmap",
                          "order_or_notification_may_be_required", "relevant_authority_type",
                          "status", "confidence", "source_id"], actions,
              note="Phases are indicative and never precede a dependency. Where an order or "
                   "notification may be required, only the relevant authority type is "
                   "given; the toolkit does not draft order text."),
        Sheet("KPIs", ["kpi_id", "action_id", "definition", "baseline", "baseline_note",
                       "target (for the State to set)", "status", "confidence", "source_id"],
              kpis, note="Targets are left blank for the State to set. Baselines come only "
                         "from Documented or Verified evidence."),
        Sheet("Gaps not selected", ["gap", "question", "description", "status", "confidence",
                                    "source_id"], not_sel,
              note="These gaps remain in the Assessment Report; no action is proposed."),
    ]
    return Workbook(f"Implementation Roadmap — {pkg.inputs.state_name}", pkg.label, sheets)


# ---------------------------------------------------------------------------
# 6. Evidence and Consultation Annex
# ---------------------------------------------------------------------------
def annex(pkg, history: list) -> Workbook:
    inp, q = pkg.inputs, Q.get()
    ledger = []
    for e in inp.evidence:
        st = e["effective_status"]
        conf = e.get("confidence") if st == "verified" else \
            {"documented_unverified": "M", "self_declared": "L"}.get(st)
        ledger.append([f"EV-{e['id']}", e["item_id"], e.get("row_key") or "",
                       e.get("evidence_type"), e.get("title"), e.get("issuer"),
                       cell(e.get("date")), e.get("page_clause"), e.get("url"),
                       e.get("sha256"), e.get("excerpt"), cell(e.get("review_by")), st, conf,
                       f"EV-{e['id']}"])
    drs = [[r.item_id, r.row_label or r.row_key, r.reason, r.department, r.official_source,
            "open", None, r.item_id] for r in pkg.draft.data_requests]
    comments = [[c["id"], c.get("target"), c.get("from"), c.get("date"), c["body"],
                 c.get("response"), "answered" if c.get("response") else "open", None,
                 c.get("target")] for c in inp.comments]
    hist = [[v.version_no, v.confirmation_text,
             f"{v.confirmed_at:%Y-%m-%d %H:%M}" if v.confirmed_at else None,
             "Valid" if v.valid else "Invalidated", v.invalidated_reason or "",
             v.content_hash, "confirmed", None, f"version {v.version_no}"] for v in history]
    sources = [[p.number, ", ".join(p.item_ids), p.clause_id or "", p.variant or "", p.kind,
                "AI-polished, fact-checked and accepted" if p.polished
                else "template",
                "placeholder" if p.placeholders else "generated", None,
                ", ".join(p.item_ids) or p.clause_id or ""] for p in pkg.draft.paragraphs()]
    glossary = [[g["term"], g["definition"], "reference", None,
                 f"questionnaire {q.version}"] for g in q.glossary]
    sheets = [
        Sheet("Evidence ledger", ["evidence_id", "question", "row", "type", "title", "issuer",
                                  "date", "page_or_clause", "url", "file_sha256", "excerpt",
                                  "review_by", "status", "confidence", "source_id"], ledger,
              note="Files are not included; the SHA-256 identifies each uploaded file."),
        Sheet("Data requests", ["question", "row", "reason", "department",
                                "official_source", "status", "confidence", "source_id"], drs),
        Sheet("Consultation comments", ["comment_id", "target", "from", "date", "comment",
                                        "response", "status", "confidence", "source_id"],
              comments),
        Sheet("Revision history", ["version", "confirmation", "confirmed_at_utc", "validity",
                                   "reason",
                                   "content_hash", "status", "confidence", "source_id"], hist),
        Sheet("Paragraph sources", ["paragraph", "questions", "clause", "variant", "kind",
                                    "wording", "status", "confidence", "source_id"], sources,
              note="Every paragraph of the draft policy and the questions and clause it "
                   "comes from."),
        Sheet("Glossary", ["term", "definition", "status", "confidence", "source_id"],
              glossary),
    ]
    return Workbook(f"Evidence and Consultation Annex — {inp.state_name}", pkg.label, sheets)


# ---------------------------------------------------------------------------
# Package
# ---------------------------------------------------------------------------
@dataclass
class PackageFiles:
    label: str
    state_code: str
    version_no: int | None
    version_id: int | None
    content_hash: str
    generated_at: datetime
    files: dict[str, bytes]
    warnings: list[str] = field(default_factory=list)
    zip_name: str = ""
    zip_bytes: bytes = b""


def _documents(pkg, history):
    report = assessment_report(pkg)
    policy = draft_policy(pkg)
    books = {"legal_register": legal_register(pkg), "data_register": data_register(pkg),
             "roadmap": roadmap(pkg), "annex": annex(pkg, history)}
    for name, obj in [("assessment_report", report), ("draft_policy", policy), *books.items()]:
        problems = textguards.check(obj.text())
        if problems:
            raise textguards.GuardError(f"{name}: " + "; ".join(problems))
    return report, policy, books


def render_files(pkg, history: list, generated_at: datetime) -> dict[str, bytes]:
    report, policy, books = _documents(pkg, history)
    code = pkg.inputs.state_code
    out: dict[str, bytes] = {}
    n = {k: i for i, (k, _, _) in enumerate(DELIVERABLES, 1)}
    names = {k: t.replace(" ", "_") for k, t, _ in DELIVERABLES}

    def fname(key, ext):
        return f"{code}_{n[key]}_{names[key]}.{ext}"
    out[fname("assessment_report", "docx")] = docx_writer.render(report, generated_at)
    out[fname("assessment_report", "pdf")] = pdf_writer.render(report, generated_at)
    out[fname("draft_policy", "docx")] = docx_writer.render(policy, generated_at)
    out[fname("draft_policy", "pdf")] = pdf_writer.render(policy, generated_at)
    out[fname("draft_policy", "md")] = md_writer.render(policy)
    for key, wb in books.items():
        out[fname(key, "xlsx")] = xlsx_writer.render(wb, generated_at)
        out[fname(key, "pdf")] = pdf_writer.render(workbook_as_document(wb), generated_at)
    return out


_PERSON_KEYS = {"respondent_id", "confirmed_by", "resolved_by", "submitted_by", "verified_by",
                "created_by", "updated_by"}


def _without_people(x):
    """Exports carry roles and departments, never user identifiers (owner decision)."""
    if isinstance(x, dict) and "organisations" in x and "answers" in x:
        x = {**x, "organisations": sorted({v for v in x["organisations"].values() if v})}
    if isinstance(x, dict):
        return {k: _without_people(v) for k, v in x.items() if k not in _PERSON_KEYS}
    if isinstance(x, list):
        return [_without_people(v) for v in x]
    return x


def _scores_json(sc) -> dict:
    return {
        "claimed_score_label": S.CLAIMED_LABEL,
        "composite": {"claimed": sc.claimed_composite,
                      "evidenced": sc.evidenced_composite_shown,
                      "evidenced_status": "shown" if sc.evidenced_composite_shown is not None
                      else S.INSUFFICIENT,
                      "tier": sc.tier if sc.tier_status == "published" else None,
                      "tier_status": sc.tier_status},
        "dimensions": {str(n): {"title": d.title, "claimed": d.claimed,
                                "evidenced": d.evidenced_shown,
                                "evidenced_status": "shown" if d.passes_thresholds
                                else S.INSUFFICIENT,
                                "coverage": d.coverage, "evidence_quality": d.evidence_quality,
                                "status": d.status} for n, d in sc.dimensions.items()},
    }


def package_json(pkg, snapshot: dict, content_hash: str, generated_at: datetime,
                 warnings: list[str]) -> bytes:
    d = pkg.draft
    data = {
        "schema": "state-geospatial-policy-package/1",
        "app_version": config.__version__,
        "label": pkg.label,
        "state_code": pkg.inputs.state_code, "state_name": pkg.inputs.state_name,
        "version_no": pkg.version_no, "content_hash": content_hash,
        "generated_at": generated_at.isoformat(),
        "versions": snapshot.get("versions"),
        "warnings": warnings,
        "inputs": _without_people(snapshot),
        "outputs": {
            "scores": _scores_json(pkg.scores),
            "gaps": [{"code": g.code, "item": g.item_id, "row": g.row_key, "status": g.status,
                      "severity": g.severity, "binding": g.binding,
                      "decision": G.selection_label(g)} for g in pkg.inputs.gaps],
            "policy": [{"number": p.number, "text": p.text, "kind": p.kind,
                        "questions": p.item_ids, "clause": p.clause_id, "variant": p.variant,
                        "polished": p.polished,
                        "notes": p.footnote_ids} for p in d.paragraphs()],
            "notes": [{"id": f.id, "text": f.text, "kind": f.kind, "ref": f.ref}
                      for f in d.footnotes],
            "roadmap": [{"action": a.action_id, "phase": a.phase, "owner": a.owner_type,
                         "depends_on": a.depends_on, "gaps": a.gap_codes,
                         "order_or_notification_may_be_required":
                             a.order_or_notification_may_be_required,
                         "relevant_authority_type": a.relevant_authority_type,
                         "kpis": [{"id": k.kpi_id, "baseline": k.baseline_text,
                                   "target": None} for k in a.kpis]}
                        for a in pkg.roadmap.actions],
            "register": [{"requirement": r.requirement.id, "status": r.display_status,
                          "confirmed": r.confirmed, "proposal": r.proposal.status}
                         for r in pkg.register.rows],
            "data_requests": [{"question": r.item_id, "row": r.row_key, "reason": r.reason,
                               "department": r.department, "source": r.official_source}
                              for r in d.data_requests],
        },
    }
    return json.dumps(data, indent=1, sort_keys=True, default=str,
                      ensure_ascii=False).encode("utf-8")


def manifest(files: dict[str, bytes], pkg, content_hash: str, generated_at: datetime,
             snapshot: dict) -> bytes:
    v = snapshot.get("versions", {})
    lines = ["State Geospatial Policy Toolkit — package manifest",
             f"label: {pkg.label}",
             f"state: {pkg.inputs.state_name} ({pkg.inputs.state_code})",
             f"confirmed_version: {pkg.version_no if pkg.version_no else 'none (preview)'}",
             f"content_hash: {content_hash}",
             f"app_version: {config.__version__}",
             f"questionnaire_version: {v.get('questionnaire')}",
             f"rubric_version: {v.get('rubric')}",
             f"gap_rules_version: {v.get('gap_rules')}",
             f"clause_library: {v.get('clauses')}",
             f"action_library: {v.get('actions')}",
             f"generated_at_utc: {generated_at.isoformat()}",
             "", "sha256  bytes  file"]
    for name in sorted(files):
        lines.append(f"{hashlib.sha256(files[name]).hexdigest()}  {len(files[name])}  {name}")
    return ("\n".join(lines) + "\n").encode("utf-8")


def zip_files(files: dict[str, bytes], generated_at: datetime) -> bytes:
    buf = io.BytesIO()
    stamp = generated_at.timetuple()[:6]
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name in sorted(files):
            info = zipfile.ZipInfo(name, date_time=stamp)
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, files[name])
    return buf.getvalue()


def build(pkg, history: list, generated_at: datetime | None = None,
          snapshot: dict | None = None) -> PackageFiles:
    """Pure: package → all files, package.json, MANIFEST.txt and the ZIP."""
    generated_at = generated_at or datetime.now(UTC).replace(microsecond=0)
    snapshot = snapshot or W.snapshot(pkg.inputs, pkg.legal_saved, pkg.as_of)
    h = W.content_hash(pkg)
    warnings = []
    if pkg.register.stale_sources:
        warnings.append("Cited sources last checked more than 180 days ago: "
                        + ", ".join(s.id for s in pkg.register.stale_sources))
    if needs_unverified_note(pkg):
        warnings.append(UNVERIFIED_NOTE)
    if pkg.label == textguards.DRAFT_LABEL:
        warnings.append("Not confirmed: this is a preview for review.")
    files = render_files(pkg, history, generated_at)
    files["package.json"] = package_json(pkg, snapshot, h, generated_at, warnings)
    files["MANIFEST.txt"] = manifest(files, pkg, h, generated_at, snapshot)
    code = pkg.inputs.state_code
    tag = f"v{pkg.version_no}" if pkg.version_no else "preview"
    pf = PackageFiles(pkg.label, code, pkg.version_no, None, h, generated_at, files, warnings,
                      f"{code}_policy_package_{tag}.zip")
    pf.zip_bytes = zip_files(files, generated_at)
    return pf


# ---------------------------------------------------------------------------
# Service layer
# ---------------------------------------------------------------------------
def generate(actor, assessment_id: int, source: str = "confirmed",
             generated_at: datetime | None = None) -> PackageFiles:
    state = W._state(assessment_id)
    authz.require(actor, "deliverable.download", state)
    history = W._versions(assessment_id)
    if source == "confirmed":
        pkg = W.confirmed_package(actor, assessment_id)
        vid = next(v.id for v in history if v.version_no == pkg.version_no)
        from core.models import AssessmentVersion
        with session_scope() as s:
            snap = dict(s.get(AssessmentVersion, vid).snapshot)
        pf = build(pkg, [v for v in history if v.version_no <= pkg.version_no],
                   generated_at, snap)
        pf.version_id = vid
        return pf
    if source == "preview":
        authz.require(actor, "preview.view", state)
        return build(W.live_package(assessment_id), history, generated_at)
    raise ValueError("Unknown source.")


def record_download(actor, assessment_id: int, pf: PackageFiles, name: str) -> None:
    """Store only the hash and metadata of what was downloaded."""
    state = W._state(assessment_id)
    authz.require(actor, "deliverable.download", state)
    data = pf.zip_bytes if name == pf.zip_name else pf.files[name]
    fmt = name.rsplit(".", 1)[-1][:8]
    with session_scope() as s:
        s.add(Export(assessment_id=assessment_id, version_id=pf.version_id,
                     deliverable=name[:64], fmt=fmt, sha256=hashlib.sha256(data).hexdigest(),
                     size_bytes=len(data), label=pf.label[:64],
                     created_by=getattr(actor, "user_id", None)))
    telemetry.log_event(actor, "deliverable_exported", "assessment", assessment_id,
                        state, meta={"fmt": fmt, "version": pf.version_no or 0})
