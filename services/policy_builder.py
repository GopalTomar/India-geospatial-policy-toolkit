"""Deterministic policy builder: answers + evidence + selected gaps + clause library →
Draft State Geospatial Policy (15 sections).

Rendering by evidence status (brief Part 3):
  verified              → fact, with a footnote to the instrument
  documented_unverified → "According to [document], dated [date], …"
  self_declared         → "As reported by [department] on [date] (not yet documented), …"
  disputed              → [RESOLUTION REQUIRED: …]
  null                  → [DATA REQUIRED: item – department – official source] + Data Request
Nothing is generated that the clause library or the evidence does not already hold.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime

from sqlalchemy import select

from core import clauses as C
from core import conditions as cond
from core import content
from core import questionnaire as Q
from core.database import session_scope
from core.models import Assessment, PolishedSection, User
from services import authz, textguards
from services import data_requests as DR
from services import gaps as G

EMPTY_SECTION = ("No provision is proposed in this section yet: either no gap in this area has "
                 "been selected for this policy, or the questions it depends on are not yet "
                 "answered.")
STATUS_ORDER = ("self_declared", "expired", "documented_unverified", "verified")


@dataclass
class Footnote:
    id: int
    text: str
    kind: str          # evidence | source
    ref: str


@dataclass
class Paragraph:
    number: str
    text: str
    kind: str          # provision | finding | placeholder | definition | objective | note
    clause_id: str | None = None
    variant: str | None = None
    item_ids: list[str] = field(default_factory=list)
    footnote_ids: list[int] = field(default_factory=list)
    placeholders: list[str] = field(default_factory=list)
    polished: bool = False     # wording polished by AI and accepted by the State (fact-checked)


@dataclass
class Section:
    number: int
    key: str
    title: str
    paragraphs: list[Paragraph] = field(default_factory=list)


@dataclass
class ClauseUse:
    clause_id: str
    variant: str
    item_ids: list[str]
    gap_codes: list[str]
    slot_values: dict


@dataclass
class PolicyDraft:
    title: str
    state_code: str
    state_name: str
    mode: str
    label: str
    sections: list[Section]
    footnotes: list[Footnote]
    clause_uses: list[ClauseUse]
    data_requests: list[DR.Request]
    outstanding: list[str]
    library_status: str = C.LIBRARY_STATUS

    def paragraphs(self):
        for s in self.sections:
            yield from s.paragraphs

    def full_text(self) -> str:
        lines = [self.label, self.title]
        for s in self.sections:
            lines.append(f"{s.number}. {s.title}")
            lines += [f"{p.number} {p.text}" for p in s.paragraphs]
        lines += [f"[{f.id}] {f.text}" for f in self.footnotes]
        return "\n".join(lines)


@dataclass
class Inputs:
    state_code: str
    state_name: str
    mode: str
    answers: Q.AnswerSet
    evidence: list[dict]
    gaps: list[G.GapResult]
    organisations: dict[str, str | None]       # respondent_id → organisation (onboarding)
    disputes: list[dict] = field(default_factory=list)   # open disputes with both positions
    comments: list[dict] = field(default_factory=list)   # consultation comments
    polish: dict[int, dict] = field(default_factory=dict)  # section → accepted AI wording


# Only provisions may be polished: findings quote evidence, definitions quote the glossary,
# objectives carry list lettering, placeholders are locked.
POLISHABLE_KINDS = ("provision",)


def polishable(section) -> list:
    return [p for p in section.paragraphs if p.kind in POLISHABLE_KINDS]


def section_source_hash(section) -> str:
    """Identifies a section's template wording; accepted polish applies only while it holds."""
    raw = json.dumps([p.text for p in polishable(section)], ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------
def _fmt_date(d) -> str | None:
    if d is None:
        return None
    if isinstance(d, datetime):
        d = d.date()
    if isinstance(d, date):
        return f"{d.day} {d:%B %Y}"
    return str(d)


def evidence_citation(e: dict) -> str:
    parts = [e.get("title") or f"Evidence recorded for question {e['item_id']}"]
    for k in ("issuer",):
        if e.get(k):
            parts.append(e[k])
    if e.get("date"):
        parts.append(_fmt_date(e["date"]))
    if e.get("page_clause"):
        parts.append(e["page_clause"])
    cite = ", ".join(parts) + "."
    if e.get("url"):
        cite += f" {e['url']}"
    elif e.get("sha256"):
        cite += f" File SHA-256 {e['sha256']}."
    return cite


def source_citation(s: content.Source) -> str:
    parts = [s.title]
    if s.issuer:
        parts.append(s.issuer)
    if s.date:
        parts.append(s.date)
    return ", ".join(parts) + f". {s.url} (checked {_fmt_date(s.checked_on)})."


class _Builder:
    def __init__(self, inp: Inputs):
        self.inp = inp
        self.q = Q.get()
        self.footnotes: dict[tuple[str, str], Footnote] = {}
        self.extra_requests: list[tuple[str, str, str]] = []
        self.requests = {(r.item_id, r.row_key): r for r in DR.compute(self.q, inp.answers)}
        self.ev_by_item: dict[str, list[dict]] = {}
        for e in sorted(inp.evidence, key=lambda e: e["id"]):
            if e["effective_status"] != "returned":
                self.ev_by_item.setdefault(e["item_id"], []).append(e)

    # -- evidence status of an item ------------------------------------------
    def status(self, item_id: str) -> str:
        sts = {e["effective_status"] for e in self.ev_by_item.get(item_id, [])}
        for s in reversed(STATUS_ORDER):
            if s in sts:
                return s
        return "self_declared"

    def _best(self, item_id: str, status: str) -> dict | None:
        return next((e for e in self.ev_by_item.get(item_id, [])
                     if e["effective_status"] == status), None)

    def footnote(self, kind: str, ref: str, text: str) -> int:
        key = (kind, ref)
        if key not in self.footnotes:
            self.footnotes[key] = Footnote(len(self.footnotes) + 1, text, kind, ref)
        return self.footnotes[key].id

    def placeholder(self, item_id: str, row_key: str = "", label: str | None = None) -> str:
        r = self.requests.get((item_id, row_key))
        if r is None:
            reason = f"Detail required for the policy: {label}" if label else \
                "Detail required for the policy"
            self.extra_requests.append((item_id, row_key, reason))
            dr = G.rules().data_request_for(item_id)
            r = DR.Request(item_id, row_key, None, " ".join(dr["department"].split()),
                           " ".join(dr["source"].split()), reason)
            self.requests[(item_id, row_key)] = r
        item = item_id + (f" {label}" if label else "")
        return f"[DATA REQUIRED: {item} – {r.department} – {r.official_source}]"

    @staticmethod
    def resolution(item_id: str) -> str:
        return (f"[RESOLUTION REQUIRED: question {item_id} – respondents gave conflicting "
                "answers; a reviewer must resolve the dispute]")

    def answer(self, item_id: str) -> Q.Answer | None:
        return self.inp.answers.answers.get(item_id)

    def disputed(self, item_id: str) -> bool:
        a = self.answer(item_id)
        if a is not None and a.state == "disputed":
            return True
        return any(r.state == "disputed" for r in self.inp.answers.rows.get(item_id, {}).values())

    # -- attribution ------------------------------------------------------------
    def lead_in(self, item_ids: list[str]) -> tuple[str, list[int]]:
        """Attribution for a paragraph that states facts from these items."""
        fns, weakest, weakest_item = [], None, None
        for i in item_ids:
            st = self.status(i)
            if st == "verified":
                e = self._best(i, "verified")
                fns.append(self.footnote("evidence", str(e["id"]), evidence_citation(e)))
            if weakest is None or STATUS_ORDER.index(st) < STATUS_ORDER.index(weakest):
                weakest, weakest_item = st, i
        if weakest in (None, "verified"):
            return "", fns
        if weakest == "self_declared":
            a = self.answer(weakest_item)
            if a is None:
                rows = list(self.inp.answers.rows.get(weakest_item, {}).values())
                a = rows[0] if rows else None
            who = (a.department if a else None) or \
                self.inp.organisations.get(a.respondent_id if a else "", None) or \
                "the State respondent"
            when = _fmt_date(a.reported_at if a else None)
            on = f" on {when}" if when else ""
            return f"As reported by {who}{on} (not yet documented), ", fns
        e = self._best(weakest_item, weakest)
        title = (e or {}).get("title") or f"the document recorded for question {weakest_item}"
        dated = _fmt_date((e or {}).get("date"))
        lead = f"According to {title}, " + (f"dated {dated}, " if dated else "(undated), ")
        if weakest == "expired":
            lead = lead.rstrip(", ") + " (evidence past its review date), "
        return lead, fns

    def inline(self, item_id: str) -> tuple[str, list[int]]:
        """Attribution placed right after a fact taken from an answer."""
        lead, fns = self.lead_in([item_id])
        if not lead:
            return "", fns
        lead = lead.rstrip(", ")
        if lead.startswith("As reported by"):
            lead = lead.replace(" (not yet documented)", "; not yet documented")
        return f" ({lead[0].lower()}{lead[1:]})", fns

    # -- slots ------------------------------------------------------------------
    def selected_rows(self, item_id: str, clause: C.Clause) -> list[str]:
        return [g.row_label or g.row_key for g in self.inp.gaps
                if g.item_id == item_id and g.row_key and g.selected and g.needs_decision
                and g.code.split("/")[0] in clause.gaps]

    def render(self, template: str, clause: C.Clause) -> tuple[str, list[str], list[int],
                                                               list[str], dict]:
        fact_items, fns, phs, values = [], [], [], {}

        def sub(m):
            if m.group(1):
                return self.inp.state_name
            name, kind, arg = m.group(2), m.group(3), m.group(4)
            if kind == "source":
                src = content.sources()[arg]
                fns.append(self.footnote("source", arg, source_citation(src)))
                values[name] = arg
                return src.title
            label = name.replace("_", " ")
            if self.disputed(arg):
                ph = self.resolution(arg)
                phs.append(ph)
                return ph
            a = self.answer(arg)
            if kind == "evidence":
                text = (a.text or "").strip() if a and a.state == "answered" else ""
                if not text:
                    ph = self.placeholder(arg, "", label)
                    phs.append(ph)
                    return ph
                out = text
            elif kind == "choice":
                v = a.value if a and a.state == "answered" else None
                if not v:
                    ph = self.placeholder(arg, "", label)
                    phs.append(ph)
                    return ph
                out = "; ".join(f"“{x}”" for x in (v if isinstance(v, list) else [v]))
            elif kind == "ranked":
                v = a.value if a and a.state == "answered" else None
                if not v:
                    ph = self.placeholder(arg, "", label)
                    phs.append(ph)
                    return ph
                out = "; ".join(f"({i}) {x}" for i, x in enumerate(v, 1))
            elif kind == "missing":
                rule = G.rules().items[arg]
                v = a.value if a and a.state == "answered" else []
                out = "; ".join(o for o in rule.get("missing_any", []) if o not in (v or []))
            else:  # rows
                out = "; ".join(self.selected_rows(arg, clause))
            fact_items.append(arg)
            values[name] = out
            if kind in ("evidence", "choice", "ranked"):
                attr, more = self.inline(arg)
                fns.extend(more)
                return out + attr
            return out

        text = C.SLOT_RE.sub(sub, template)
        return text, sorted(set(fact_items)), fns, phs, values

    # -- clauses ----------------------------------------------------------------
    def value_of(self, item_id):
        return self.inp.answers.real_value(item_id)

    def choose_variant(self, clause: C.Clause) -> C.Variant:
        for v in clause.variants:
            if v.when_mode is not None:
                if v.when_mode == self.inp.mode:
                    return v
                continue
            if v.when_ast is None or cond.evaluate(v.when_ast, self.value_of,
                                                   self.inp.answers.answered_rows):
                return v
        return clause.variants[-1]

    def finding(self, clause: C.Clause, gaps: list[G.GapResult]) -> tuple[str, list[int]]:
        item = clause.item
        rows = [g for g in gaps if g.row_key]
        if rows:
            body = ("the assessment records the arrangement as absent for: "
                    + "; ".join(g.row_label or g.row_key for g in rows) + ".")
        else:
            a = self.answer(item)
            v = a.value if a else None
            vals = v if isinstance(v, list) else [v]
            body = "the State's answer is " + "; ".join(f"“{x}”" for x in vals) + "."
            detail = next((g.detail for g in gaps if g.detail), None)
            if detail:
                body = body[:-1] + f" ({detail[0].lower() + detail[1:]})."
        lead, fns = self.lead_in([item])
        text = lead + body if lead else body
        return f"Finding (question {item}): {text[0].lower() + text[1:]}", fns

    def _apply_polish(self, sections) -> None:
        _apply_polish_to(sections, self.inp.polish or {})

    def build(self) -> PolicyDraft:
        lib = C.library()
        sections: list[Section] = []
        uses: list[ClauseUse] = []
        objectives: list[tuple[str, str]] = []
        outstanding: list[str] = []
        for sec in lib.sections:
            out = Section(sec.number, sec.key, sec.title)
            paras: list[Paragraph] = []
            done_placeholder: set[str] = set()
            for clause in sec.clauses:
                item = clause.item
                if item and self.disputed(item):
                    if item not in done_placeholder:
                        ph = self.resolution(item)
                        paras.append(Paragraph("", ph, "placeholder", clause.clause_id,
                                               None, [item], [], [ph]))
                        done_placeholder.add(item)
                        outstanding.append(f"Question {item}: dispute to resolve")
                    continue
                gap_list: list[G.GapResult] = []
                if clause.gaps:
                    mine = [g for g in self.inp.gaps if g.code.split("/")[0] in clause.gaps]
                    gap_list = [g for g in mine if g.needs_decision and g.selected]
                    pending = [g for g in mine if g.needs_decision and g.selected is None]
                    unknown = [g for g in mine if g.status == "data_required"]
                    outstanding += [f"Gap {g.code}: awaiting the State's decision"
                                    for g in pending]
                    if not gap_list:
                        if unknown and item not in done_placeholder:
                            phs = [self.placeholder(g.item_id, g.row_key, g.row_label)
                                   for g in unknown]
                            text = "; ".join(phs) + (f" This section will be completed once "
                                                     f"question {item} is answered.")
                            paras.append(Paragraph("", text, "placeholder", clause.clause_id,
                                                   None, [item], [], phs))
                            done_placeholder.add(item)
                        continue
                elif clause.trigger_ast is not None:
                    if not cond.evaluate(clause.trigger_ast, self.value_of,
                                         self.inp.answers.answered_rows):
                        continue
                elif item is not None:
                    a = self.answer(item)
                    if a is None or a.state != "answered":
                        continue
                variant = self.choose_variant(clause)
                if gap_list:
                    text, fns = self.finding(clause, gap_list)
                    paras.append(Paragraph("", text, "finding", clause.clause_id, variant.name,
                                           [item], fns, []))
                    objectives.append((clause.clause_id, clause.objective))
                all_values: dict = {}
                item_ids = {item} if item else set()
                for t in variant.text:
                    text, facts, fns, phs, values = self.render(t, clause)
                    paras.append(Paragraph("", text, "provision", clause.clause_id,
                                           variant.name, sorted(item_ids | set(facts)),
                                           sorted(set(fns)), phs))
                    all_values.update(values)
                    item_ids |= set(facts)
                uses.append(ClauseUse(clause.clause_id, variant.name, sorted(item_ids),
                                      [g.code for g in gap_list], all_values))
            if not paras and sec.key not in ("definitions", "vision_objectives"):
                paras.append(Paragraph("", EMPTY_SECTION, "note"))
            out.paragraphs = paras
            sections.append(out)
        self._objectives(sections, objectives)
        self._definitions(sections)
        self._apply_polish(sections)
        for s in sections:
            for n, p in enumerate(s.paragraphs, 1):
                p.number = f"{s.number}.{n}"
        title = f"Draft {self.inp.state_name} Geospatial Policy"
        reqs = DR.compute(self.q, self.inp.answers, self.extra_requests)
        draft = PolicyDraft(title, self.inp.state_code, self.inp.state_name, self.inp.mode,
                            textguards.DRAFT_LABEL, sections,
                            sorted(self.footnotes.values(), key=lambda f: f.id), uses, reqs,
                            sorted(set(outstanding)))
        textguards.require_clean(draft.full_text(), "policy draft")
        return draft

    def _objectives(self, sections, objectives):
        sec = next(s for s in sections if s.key == "vision_objectives")
        if objectives:
            sec.paragraphs.append(Paragraph("", "The objectives of this policy are to:",
                                            "objective"))
            letters = "abcdefghijklmnopqrstuvwxyz"
            for n, (cid, obj) in enumerate(objectives):
                clause = C.library().clauses[cid]
                tag = letters[n] if n < 26 else str(n + 1)
                end = "." if n == len(objectives) - 1 else ";"
                text = f"({tag}) {obj[0].lower()}{obj[1:].rstrip('.')}{end}"
                sec.paragraphs.append(Paragraph("", text, "objective", cid, None,
                                                [clause.item] if clause.item else []))
        else:
            sec.paragraphs.append(Paragraph(
                "", "No intervention has yet been selected; objectives will follow from the "
                "State's gap decisions.", "objective"))

    def _definitions(self, sections):
        body = " ".join(p.text for s in sections for p in s.paragraphs).lower()
        sec = next(s for s in sections if s.key == "definitions")
        for g in self.q.glossary:
            term = g["term"]
            key = re.sub(r"\s*\([^)]*\)", "", term).strip().lower()
            if key and re.search(rf"\b{re.escape(key)}s?\b", body):
                sec.paragraphs.append(Paragraph("", f"“{term}”: {g['definition']}",
                                                "definition"))


def _apply_polish_to(sections, polish: dict) -> None:
    for s in sections:
        pol = polish.get(s.number) or polish.get(str(s.number))
        if not pol:
            continue
        targets = polishable(s)
        texts = pol.get("paragraphs") or []
        if pol.get("source_hash") != section_source_hash(s) or len(texts) != len(targets):
            continue          # the template changed since the polish was accepted
        for p, t in zip(targets, texts, strict=True):
            p.text, p.polished = t, True


def build(inp: Inputs) -> PolicyDraft:
    """Pure function: the same inputs always give the same draft."""
    return _Builder(inp).build()


def inputs_for(actor, assessment_id: int) -> Inputs:
    with session_scope() as s:
        a = s.get(Assessment, assessment_id)
        if a is None:
            raise ValueError("Assessment not found.")
        authz.require(actor, "preview.view", a.state_code)
    return load_inputs(assessment_id)


def load_inputs(assessment_id: int) -> Inputs:
    """Internal (no authorisation): callers must have authorised the read already."""
    from services import assessments as A
    from services import evidence as E
    from services import states

    with session_scope() as s:
        a = s.get(Assessment, assessment_id)
        if a is None:
            raise ValueError("Assessment not found.")
        state_code, mode = a.state_code, a.mode
    answers = A.load_answer_set(assessment_id)
    evs = E.evidence_rows(assessment_id)
    gaps = G.gaps_with_selections(assessment_id, answers, evs)
    ids = {x.respondent_id for x in answers.answers.values() if x.respondent_id}
    ids |= {x.respondent_id for rows in answers.rows.values() for x in rows.values()
            if x.respondent_id}
    with session_scope() as s:
        orgs = {u.id: u.organisation for u in s.scalars(select(User).where(User.id.in_(ids)))} \
            if ids else {}
        disputes, comments = _disputes_and_comments(s, assessment_id)
        polish = {r.section_number: {"source_hash": r.source_hash,
                                     "paragraphs": list(r.paragraphs or [])}
                  for r in s.scalars(select(PolishedSection).where(
                      PolishedSection.assessment_id == assessment_id))}
    return Inputs(state_code, states.state_name(state_code) or state_code, mode or "new",
                  answers, evs, gaps, orgs, disputes, comments, polish)


def _disputes_and_comments(s, assessment_id: int) -> tuple[list[dict], list[dict]]:
    """Open disputes with every position (department or organisation, never a name) and
    consultation comments, for the Assessment Report and the annex."""
    from core.models import ConsultationComment, Dispute, Response
    users = {u.id: u for u in s.scalars(select(User))}
    disputes = []
    for d in s.scalars(select(Dispute).where(Dispute.assessment_id == assessment_id,
                                             Dispute.status == "open").order_by(Dispute.id)):
        positions = []
        for rid in d.response_ids or []:
            r = s.get(Response, rid)
            if r is None:
                continue
            u = users.get(r.respondent_id)
            positions.append({"reported_by": r.department or (u.organisation if u else None),
                              "state": r.answer_state, "value": r.value, "text": r.text_note,
                              "reported_on": r.updated_at.date().isoformat()
                              if r.updated_at else None})
        disputes.append({"item_id": d.item_id, "row_key": d.row_key or "",
                         "positions": positions})
    comments = []
    for c in s.scalars(select(ConsultationComment).where(
            ConsultationComment.assessment_id == assessment_id).order_by(ConsultationComment.id)):
        u = users.get(c.author_id or "")
        comments.append({"id": c.id, "target": c.target, "body": c.body,
                         "response": c.response,
                         "from": (u.organisation if u else None),
                         "date": c.created_at.date().isoformat() if c.created_at else None})
    return disputes, comments


def build_policy(actor, assessment_id: int) -> PolicyDraft:
    return build(inputs_for(actor, assessment_id))
