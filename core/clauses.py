"""Clause library loader (content/clauses/*.yaml), validated against the questionnaire,
the gap rules, the requirement library and the text guards."""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

import config
from core import conditions as cond
from core import content
from core import questionnaire as Q

CLAUSE_DIR = Path(config.CONTENT_DIR) / "clauses"
LIBRARY_STATUS = "draft wording, pending Geospatial Programme review"
SLOT_RE = re.compile(r"\{(?:(state)|([a-z_]+):([a-z]+)\(([^)]+)\))\}")
SLOT_KINDS = ("evidence", "choice", "missing", "rows", "ranked", "source")
MODES = ("new", "revision")


@dataclass(frozen=True)
class Variant:
    name: str
    text: tuple[str, ...]
    when: str | None = None
    when_ast: Any = None
    when_mode: str | None = None


@dataclass(frozen=True)
class Clause:
    clause_id: str
    section: int
    item: str | None
    gaps: tuple[str, ...]
    trigger: str | None
    trigger_ast: Any
    optional: bool
    objective: str | None
    aligns_with: tuple[str, ...]
    action_ids: tuple[str, ...]
    variants: tuple[Variant, ...]


@dataclass(frozen=True)
class Section:
    number: int
    key: str
    title: str
    clauses: tuple[Clause, ...]


@dataclass(frozen=True)
class Library:
    sections: tuple[Section, ...]
    status: str = LIBRARY_STATUS

    @property
    def clauses(self) -> dict[str, Clause]:
        return {c.clause_id: c for s in self.sections for c in s.clauses}


def slots(template: str) -> list[tuple[str, str, str]]:
    """[(name, kind, arg)] for every slot; {state} is ('state', 'state', '')."""
    out = []
    for m in SLOT_RE.finditer(template):
        out.append(("state", "state", "") if m.group(1) else (m.group(2), m.group(3), m.group(4)))
    return out


def _validate_template(cid: str, t: str, q, srcs) -> None:
    from services import textguards
    textguards.require_clean(t, f"clause {cid}")
    stripped = SLOT_RE.sub("", t)
    if "{" in stripped or "}" in stripped:
        raise ValueError(f"{cid}: malformed slot in {t!r}")
    for _name, kind, arg in slots(t):
        if kind == "state":
            continue
        if kind not in SLOT_KINDS:
            raise ValueError(f"{cid}: unknown slot kind {kind}")
        if kind == "source":
            if arg not in srcs:
                raise ValueError(f"{cid}: unknown source {arg}")
        elif arg not in q.items:
            raise ValueError(f"{cid}: unknown item {arg}")
        elif kind == "evidence" and q.items[arg].follow_up is None:
            raise ValueError(f"{cid}: item {arg} has no free-text detail")
        elif kind == "rows" and not q.items[arg].is_table:
            raise ValueError(f"{cid}: rows() needs a table item")


def load(directory: Path | str = CLAUSE_DIR) -> Library:
    q, srcs, reqs = Q.get(), content.sources(), content.requirements()
    sections, seen = [], set()
    for path in sorted(Path(directory).glob("*.yaml")):
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        sec = raw["section"]
        clauses = []
        for c in raw["clauses"]:
            cid = c["clause_id"]
            if cid in seen:
                raise ValueError(f"Duplicate clause {cid}")
            seen.add(cid)
            gaps = c.get("gap") or ()
            gaps = (gaps,) if isinstance(gaps, str) else tuple(gaps)
            if gaps and not c.get("optional", True):
                raise ValueError(f"{cid}: a gap intervention must be optional")
            if gaps and not c.get("objective"):
                raise ValueError(f"{cid}: a gap intervention needs an objective")
            item = c.get("item")
            if item is not None and item not in q.items:
                raise ValueError(f"{cid}: unknown item {item}")
            for r in c.get("aligns_with", []):
                if r not in reqs:
                    raise ValueError(f"{cid}: unknown requirement {r}")
            variants = []
            for v in c["variants"]:
                if v.get("when_mode") and v["when_mode"] not in MODES:
                    raise ValueError(f"{cid}: unknown mode {v['when_mode']}")
                for t in v["text"]:
                    _validate_template(cid, t, q, srcs)
                variants.append(Variant(v["name"], tuple(v["text"]), v.get("when"),
                                        cond.compile_condition(v.get("when")),
                                        v.get("when_mode")))
            if not variants:
                raise ValueError(f"{cid}: no variants")
            clauses.append(Clause(cid, sec["number"], item, gaps, c.get("trigger"),
                                  cond.compile_condition(c.get("trigger")),
                                  bool(c.get("optional", bool(gaps))), c.get("objective"),
                                  tuple(c.get("aligns_with", [])),
                                  tuple(c.get("action_ids", [])), tuple(variants)))
        sections.append(Section(sec["number"], sec["key"], sec["title"], tuple(clauses)))
    numbers = [s.number for s in sections]
    if numbers != list(range(1, 16)):
        raise ValueError(f"Expected sections 1-15, found {numbers}")
    return Library(tuple(sections))


@lru_cache(maxsize=1)
def library() -> Library:
    return load()
