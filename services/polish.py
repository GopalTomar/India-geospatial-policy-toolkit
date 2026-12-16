"""AI polishing of one policy section, on request (never the whole document).

propose → the model rewrites only the section's provisions → every paragraph is fact-checked
against its own template wording → the user sees both versions → accept stores the wording
(applied only while the template is unchanged) or the template text stays. Accepting and
reverting change the draft, so they re-check any confirmation.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field, replace

from sqlalchemy import delete, select

from core.database import session_scope
from core.models import PolishedSection
from services import audit, authz, factcheck, llm, telemetry
from services import policy_builder as P
from services import workflow as W

SYSTEM = (
    "You improve the wording of draft policy paragraphs for an Indian State government. "
    "Rules: keep the meaning exactly. Do not add, remove or change any fact, number, date, "
    "name, organisation, URL, legal instrument or reference. Copy exactly, character for "
    "character: every text in square brackets, every text in curly quotes “…”, and every "
    "parenthesis that begins 'according to', 'as reported by' or 'as recorded in'. Do not add "
    "obligations, orders or words such as 'hereby'. Use British English, plain and formal. "
    "Keep each paragraph as one paragraph. Reply with JSON only: "
    '{"paragraphs": ["…", "…"]} with exactly the same number of paragraphs in the same order.'
)


@dataclass
class Proposal:
    section_number: int
    title: str
    source_hash: str
    original: list[str]
    polished: list[str] | None = None
    model: str | None = None
    ok: bool = False                     # passed the fact check
    message: str | None = None
    problems: list[str] = field(default_factory=list)


def _template_section(assessment_id: int, section_number: int):
    inp = replace(P.load_inputs(assessment_id), polish={})
    draft = P.build(inp)
    sec = next((s for s in draft.sections if s.number == section_number), None)
    if sec is None:
        raise ValueError("No such section.")
    return sec


def _parse(text: str, n: int) -> list[str] | None:
    try:
        data = json.loads(text)
    except ValueError:
        return None
    paras = data.get("paragraphs") if isinstance(data, dict) else None
    if not isinstance(paras, list) or len(paras) != n or \
            not all(isinstance(p, str) and p.strip() for p in paras):
        return None
    return [p.strip() for p in paras]


def check_all(original: list[str], polished: list[str]) -> list[str]:
    problems = []
    for i, (o, p) in enumerate(zip(original, polished, strict=True), 1):
        problems += [f"paragraph {i}: {x}" for x in factcheck.check(p, o, locked_from=o)]
    return problems


def availability(actor) -> str | None:
    return llm.availability(getattr(actor, "user_id", None))


def propose(actor, assessment_id: int, section_number: int) -> Proposal:
    state = W._state(assessment_id)
    authz.require(actor, "llm.polish", state)
    sec = _template_section(assessment_id, section_number)
    original = [p.text for p in P.polishable(sec)]
    prop = Proposal(section_number, sec.title, P.section_source_hash(sec), original)
    if not original:
        prop.message = "This section has no provisions to polish."
        return prop
    user = json.dumps({"paragraphs": original}, ensure_ascii=False)
    try:
        c = llm.complete(actor, "polish", SYSTEM, user, json_mode=True)
    except llm.LlmUnavailable as exc:
        prop.message = str(exc)
        return prop
    prop.model = c.model
    polished = _parse(c.text, len(original))
    prop.problems = ["the reply was not the expected list of paragraphs"] if polished is None \
        else check_all(original, polished)
    if prop.problems:
        llm.log_rejection(getattr(actor, "user_id", None), "polish", c.model, c.input_hash,
                          "; ".join(prop.problems))
        telemetry.log_event(actor, "llm_polish", "assessment", assessment_id, state,
                            meta={"result": "rejected", "section": section_number})
        prop.message = llm.MESSAGES["rejected"]
        return prop
    if not c.cached:
        llm.cache_put(c.input_hash, c.model, c.text)
    prop.polished, prop.ok = polished, True
    if polished == original:
        prop.message = "The AI suggested no changes."
    return prop


def accept(actor, assessment_id: int, prop: Proposal) -> None:
    """Store accepted wording after re-checking it against the current template."""
    state = W._state(assessment_id)
    authz.require(actor, "llm.polish", state)
    sec = _template_section(assessment_id, prop.section_number)
    if P.section_source_hash(sec) != prop.source_hash:
        raise ValueError("The section changed since the wording was suggested; polish it again.")
    original = [p.text for p in P.polishable(sec)]
    if not prop.polished or len(prop.polished) != len(original) or \
            check_all(original, prop.polished):
        raise ValueError("This wording did not pass the fact check.")
    with session_scope() as s:
        s.execute(delete(PolishedSection).where(
            PolishedSection.assessment_id == assessment_id,
            PolishedSection.section_number == prop.section_number))
        row = PolishedSection(assessment_id=assessment_id, section_number=prop.section_number,
                              source_hash=prop.source_hash, paragraphs=list(prop.polished),
                              model=prop.model, accepted_by=actor.user_id)
        s.add(row)
        s.flush()
        audit.record(s, actor.user_id, "accept_polish", "polished_section", row.id,
                     field=str(prop.section_number), new={"model": prop.model})
    telemetry.log_event(actor, "llm_polish", "assessment", assessment_id, state,
                        meta={"result": "accepted", "section": prop.section_number})
    W.recheck(actor, assessment_id, f"Wording of section {prop.section_number} polished")


def revert(actor, assessment_id: int, section_number: int) -> bool:
    state = W._state(assessment_id)
    authz.require(actor, "llm.polish", state)
    with session_scope() as s:
        row = s.scalars(select(PolishedSection).where(
            PolishedSection.assessment_id == assessment_id,
            PolishedSection.section_number == section_number)).first()
        if row is None:
            return False
        audit.record(s, actor.user_id, "revert_polish", "polished_section", row.id,
                     field=str(section_number))
        s.delete(row)
    W.recheck(actor, assessment_id, f"Wording of section {section_number} reverted to template")
    return True


def polished_sections(actor, assessment_id: int) -> set[int]:
    authz.require(actor, "preview.view", W._state(assessment_id))
    with session_scope() as s:
        return set(s.scalars(select(PolishedSection.section_number).where(
            PolishedSection.assessment_id == assessment_id)))
