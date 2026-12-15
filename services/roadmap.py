"""Implementation Roadmap (WS-K): actions only from gaps the State selected.

Indicative phases (Year 1/2/3/5) never precede a dependency; owners are institution types
unless Documented or Verified evidence names the body; KPI baselines come only from
Documented or Verified evidence; targets are always blank. Where an order or notification
may be required, the action carries a flag and the relevant authority type only.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import yaml

import config
from core import questionnaire as Q
from services import gaps as G
from services import policy_builder as P
from services import textguards

CONTENT = Path(config.CONTENT_DIR)
EVIDENCED = ("verified", "documented_unverified")


@dataclass(frozen=True)
class ActionDef:
    id: str
    title: str
    phase: int
    owner_type: str
    owner_from_item: str | None
    depends_on: tuple[str, ...]
    order_or_notification_may_be_required: bool
    relevant_authority_type: str | None
    kpi_ids: tuple[str, ...]


@dataclass(frozen=True)
class KpiDef:
    id: str
    definition: str
    baseline_item: str


@dataclass(frozen=True)
class Library:
    version: str
    phases: tuple[int, ...]
    actions: dict[str, ActionDef]
    kpis: dict[str, KpiDef]


def _topo(actions: dict[str, ActionDef]) -> list[str]:
    order, state = [], {}

    def visit(a):
        if state.get(a) == 1:
            raise ValueError(f"Dependency cycle at {a}")
        if state.get(a) == 2:
            return
        state[a] = 1
        for d in actions[a].depends_on:
            visit(d)
        state[a] = 2
        order.append(a)
    for a in sorted(actions):
        visit(a)
    return order


def load(actions_path: Path = CONTENT / "actions.yaml",
         kpis_path: Path = CONTENT / "kpis.yaml") -> Library:
    raw = yaml.safe_load(Path(actions_path).read_text(encoding="utf-8"))
    kraw = yaml.safe_load(Path(kpis_path).read_text(encoding="utf-8"))
    q = Q.get()
    kpis = {}
    for k in kraw["kpis"]:
        if k["id"] in kpis or k["baseline_item"] not in q.items:
            raise ValueError(f"KPI {k['id']}: duplicate or unknown item")
        if "target" in k:
            raise ValueError(f"KPI {k['id']}: targets are for the State to set")
        textguards.require_clean(k["definition"], k["id"])
        kpis[k["id"]] = KpiDef(k["id"], k["definition"], k["baseline_item"])
    phases = tuple(raw["phases"])
    actions = {}
    for a in raw["actions"]:
        if a["id"] in actions:
            raise ValueError(f"Duplicate action {a['id']}")
        if a["phase"] not in phases:
            raise ValueError(f"{a['id']}: phase must be one of {phases}")
        flag = bool(a.get("order_or_notification_may_be_required", False))
        if flag and not a.get("relevant_authority_type"):
            raise ValueError(f"{a['id']}: flagged actions need a relevant authority type")
        for k in a.get("kpi_ids", []):
            if k not in kpis:
                raise ValueError(f"{a['id']}: unknown KPI {k}")
        for txt in (a["title"], a["owner_type"], a.get("relevant_authority_type") or ""):
            textguards.require_clean(txt, a["id"])
        actions[a["id"]] = ActionDef(
            a["id"], a["title"], a["phase"], a["owner_type"], a.get("owner_from_item"),
            tuple(a.get("depends_on", [])), flag, a.get("relevant_authority_type"),
            tuple(a.get("kpi_ids", [])))
    for a in actions.values():
        for d in a.depends_on:
            if d not in actions:
                raise ValueError(f"{a.id}: unknown dependency {d}")
    _topo(actions)
    for rule in G.rules().items.values():
        for aid in rule["actions"]:
            if aid not in actions:
                raise ValueError(f"gap {rule['code']}: unknown action {aid}")
    return Library(raw["library_version"], phases, actions, kpis)


@lru_cache(maxsize=1)
def library() -> Library:
    return load()


@dataclass
class KpiRow:
    kpi_id: str
    definition: str
    baseline_text: str | None
    baseline_evidence_id: int | None
    baseline_note: str | None
    target: None = None        # always blank: the State sets targets


@dataclass
class RoadmapAction:
    action_id: str
    title: str
    gap_codes: list[str]
    phase: int
    owner_type: str
    owner_named_in_evidence: bool
    depends_on: list[str]
    dependencies_outside_roadmap: list[str]
    order_or_notification_may_be_required: bool
    relevant_authority_type: str | None
    kpis: list[KpiRow] = field(default_factory=list)

    @property
    def phase_label(self) -> str:
        return f"Year {self.phase}"


@dataclass
class Roadmap:
    state_name: str
    label: str
    actions: list[RoadmapAction]
    library_version: str
    not_selected: list[str]

    def by_phase(self) -> dict[int, list[RoadmapAction]]:
        out: dict[int, list[RoadmapAction]] = {}
        for a in self.actions:
            out.setdefault(a.phase, []).append(a)
        return dict(sorted(out.items()))


def _answer_text(b: P._Builder, item_id: str) -> str | None:
    q = Q.get()
    item = q.items[item_id]
    if item.is_table:
        parts = []
        first = item.table.columns[0].key
        labels = {r.key: r.label for r in item.table.rows}
        for key, a in b.inp.answers.rows.get(item_id, {}).items():
            if a.state == "answered" and a.value:
                label = a.value.get("row_label") or labels.get(key) or key
                parts.append(f"{label}: {a.value.get(first, '—')}")
        return "; ".join(parts) or None
    a = b.answer(item_id)
    if a is None or a.state != "answered" or a.value in (None, [], ""):
        return None
    vals = a.value if isinstance(a.value, list) else [a.value]
    return "; ".join(f"“{v}”" for v in vals)


def _baseline(b: P._Builder, kpi: KpiDef) -> KpiRow:
    item = kpi.baseline_item
    if b.disputed(item):
        return KpiRow(kpi.id, kpi.definition, None, None,
                      f"No baseline: question {item} is disputed")
    text = _answer_text(b, item)
    if text is None:
        return KpiRow(kpi.id, kpi.definition, None, None,
                      f"No baseline: question {item} is not answered")
    status = b.status(item)
    if status not in EVIDENCED:
        why = "self-declared (not yet documented)" if status == "self_declared" else \
            "backed only by evidence past its review date"
        return KpiRow(kpi.id, kpi.definition, None, None,
                      f"No baseline: the answer to question {item} is {why}")
    e = b._best(item, status)
    if status == "verified":
        text += f" (source: {P.evidence_citation(e)})"
    else:
        attr, _ = b.inline(item)
        text += attr
    return KpiRow(kpi.id, kpi.definition, text, e["id"], None)


def build(inp: P.Inputs, lib: Library | None = None) -> Roadmap:
    """Pure: the same inputs give the same roadmap."""
    lib = lib or library()
    b = P._Builder(inp)
    chosen: dict[str, list[str]] = {}
    not_selected = []
    for g in inp.gaps:
        if not g.needs_decision:
            continue
        rule = G.rules().items[g.item_id]
        if g.selected:
            for aid in rule["actions"]:
                codes = chosen.setdefault(aid, [])
                if g.code not in codes:
                    codes.append(g.code)
        elif g.selected is False:
            not_selected.append(g.code)
    phase: dict[str, int] = {}
    for aid in _topo({k: lib.actions[k] for k in lib.actions}):
        if aid not in chosen:
            continue
        a = lib.actions[aid]
        deps = [phase[d] for d in a.depends_on if d in chosen]
        phase[aid] = max([a.phase, *deps])
    actions = []
    for aid in sorted(chosen, key=lambda x: (phase[x], x)):
        a = lib.actions[aid]
        owner, named = a.owner_type, False
        if a.owner_from_item and not b.disputed(a.owner_from_item):
            ans = b.answer(a.owner_from_item)
            txt = (ans.text or "").strip() if ans and ans.state == "answered" else ""
            if txt and b.status(a.owner_from_item) in EVIDENCED:
                owner, named = txt, True
        actions.append(RoadmapAction(
            aid, a.title, chosen[aid], phase[aid], owner, named,
            [d for d in a.depends_on if d in chosen],
            [d for d in a.depends_on if d not in chosen],
            a.order_or_notification_may_be_required, a.relevant_authority_type,
            [_baseline(b, lib.kpis[k]) for k in a.kpi_ids]))
    for a in actions:
        for d in a.depends_on:
            assert phase[d] <= a.phase, f"{a.action_id} precedes its dependency {d}"
    return Roadmap(inp.state_name, textguards.DRAFT_LABEL, actions, lib.version,
                   sorted(set(not_selected)))


def build_roadmap(actor, assessment_id: int) -> Roadmap:
    return build(P.inputs_for(actor, assessment_id))
