"""Policy Copilot: answers only from retrieved framework passages, with passage ids.

No passage above the relevance floor → exactly "Data not available in the framework."
With AI off, over budget, or when the AI answer cites no valid passage or adds any fact not
in the passages, the answer is the passages themselves (grounded excerpts).
"""
from __future__ import annotations

import re

from core import rag
from services import authz, factcheck, llm, telemetry

DATA_NOT_AVAILABLE = rag.DATA_NOT_AVAILABLE
SYSTEM = (
    "You answer questions about a State geospatial policy framework for India using ONLY the "
    "numbered passages provided. Cite the passages you use as [P1], [P2] and so on. Do not "
    "use outside knowledge and do not add any number, date, name, URL or legal reference that "
    "is not in the passages. If the passages do not answer the question, reply exactly: "
    f"{DATA_NOT_AVAILABLE}"
)
CITE_RE = re.compile(r"\[P(\d+)\]")


def _excerpts(hits: list[dict]) -> str:
    body = " ".join(f"[P{h['id']}] {h['text']}" for h in hits[:2])
    return f"Based strictly on the framework material: {body}"


def validate(answer: str, hits: list[dict]) -> list[str]:
    """Problems with an AI answer; empty list = accepted."""
    if answer.strip() == DATA_NOT_AVAILABLE:
        return []
    cited = {int(n) for n in CITE_RE.findall(answer)}
    ids = {h["id"] for h in hits}
    problems = []
    if not cited:
        problems.append("no passage cited")
    if cited - ids:
        problems.append("cites a passage that was not provided")
    source = "\n".join(h["text"] + " " + h["section"] for h in hits)
    plain = CITE_RE.sub("", answer)
    problems += factcheck.check(plain, source)
    return problems


def ask(actor, query: str) -> dict:
    authz.require(actor, "copilot.query")
    query = (query or "").strip()[:1000]
    hits = rag.retrieve(query) if query else []
    for n, h in enumerate(hits, 1):
        h["id"] = n
    result = {"grounded": bool(hits), "answer": DATA_NOT_AVAILABLE, "sources": hits,
              "mode": "none", "notice": None}
    if hits:
        result["answer"], result["mode"] = _excerpts(hits), "excerpts"
        why = llm.availability(getattr(actor, "user_id", None))
        if why and why != "off":
            result["notice"] = llm.MESSAGES[why].replace("AI polishing", "AI answers").replace(
                "template text used", "framework excerpts shown")
        elif not why:
            passages = "\n\n".join(f"[P{h['id']}] ({h['section']}) {h['text']}" for h in hits)
            try:
                c = llm.complete(actor, "copilot", SYSTEM,
                                 f"Passages:\n{passages}\n\nQuestion: {query}")
                problems = validate(c.text, hits)
                if problems:
                    llm.log_rejection(getattr(actor, "user_id", None), "copilot", c.model,
                                      c.input_hash, "; ".join(problems))
                    result["notice"] = "The AI answer went beyond the framework and was " \
                                       "rejected — framework excerpts shown"
                else:
                    if not c.cached:
                        llm.cache_put(c.input_hash, c.model, c.text)
                    result["answer"], result["mode"] = c.text.strip(), "ai"
            except llm.LlmUnavailable as exc:
                result["notice"] = str(exc).replace("AI polishing", "AI answers").replace(
                    "template text used", "framework excerpts shown")
    telemetry.log_event(actor, "copilot_query", meta={"hits": len(hits),
                                                      "mode": result["mode"]})
    return result
