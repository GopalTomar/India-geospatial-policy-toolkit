"""Deterministic, rubric-driven readiness scoring (v2).

Inputs are answers and evidence only: gap selection is never an input, so choosing
which gaps to address can never change a score. Item scores run 0-4; NULL, "Do not
know", disputed and justified "Not applicable" answers are excluded, never zero.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

import config
from core import questionnaire as Q

RUBRIC_FILE = Path(config.CONTENT_DIR) / "rubric_v1.yaml"
STATUS_RANK = ("verified", "documented_unverified", "self_declared", "expired")
EVIDENCED = ("verified", "documented_unverified")
PRIMARY_TYPES = frozenset({"Act", "Rules", "Gazette notification", "Government Order"})


@dataclass(frozen=True)
class Rubric:
    version: str
    status: str
    items: dict[str, dict]
    weights: dict[int, float]
    coverage_threshold: float
    quality_threshold: float
    tiers: tuple[tuple[str, float], ...]
    evidence_weights: dict[str, float]


def _validate(r: dict, q: Q.Questionnaire) -> None:
    if set(r["items"]) != set(q.items):
        raise ValueError("Rubric must cover every questionnaire item.")
    for item_id, rule in r["items"].items():
        item = q.items[item_id]
        m = rule["method"]
        if (m == "not_scored") == item.scored:
            raise ValueError(f"{item_id}: scored flag disagrees with the questionnaire")
        opts = set(item.options)
        if m == "ordinal":
            ladder = rule["ladder"]
            skip = set(rule.get("not_scored_options", []))
            if sorted(ladder) != sorted(opts - skip) or len(ladder) != len(set(ladder)):
                raise ValueError(f"{item_id}: ladder must list every option once")
        elif m == "highest":
            if set(rule["scores"]) != opts:
                raise ValueError(f"{item_id}: 'highest' needs a score for every option")
            for o in (rule.get("verified_top") or {}).get("options", []):
                if o not in opts:
                    raise ValueError(f"{item_id}: unknown option {o}")
        elif m == "count":
            if rule["none_option"] not in opts:
                raise ValueError(f"{item_id}: unknown none_option")
        elif m == "table":
            rr = rule["row_rule"]
            cols = {c.key: c for c in item.table.columns}
            if rr.get("kind") == "foundational_dataset":
                for k in ("coverage", "digitisation", "currency"):
                    if set(rr[k]) != set(cols[k].options):
                        raise ValueError(f"{item_id}: {k} scores must match the options")
                if set(rr["availability"]) | {"Available"} != set(cols["availability"].options):
                    raise ValueError(f"{item_id}: availability scores must match")
            elif rr.get("kind") == "status_plus_adequacy":
                if set(rr["status"]) != set(cols["status"].options):
                    raise ValueError(f"{item_id}: status scores must match the options")
                b = rr["adequacy_bonus"]
                if not set(b["options"]) <= set(cols[b["column"]].options):
                    raise ValueError(f"{item_id}: unknown adequacy options")
            else:
                if set(rr["scores"]) != set(cols[rr["column"]].options):
                    raise ValueError(f"{item_id}: row scores must match the column options")
        elif m != "not_scored":
            raise ValueError(f"{item_id}: unknown method {m}")
        for opt in (rule.get("gates") or {}):
            if opt not in opts:
                raise ValueError(f"{item_id}: gate on unknown option {opt}")


def load_rubric(path: Path | str = RUBRIC_FILE, q: Q.Questionnaire | None = None) -> Rubric:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    q = q or Q.get()
    if raw["questionnaire_version"] != q.version:
        raise ValueError("Rubric is for a different questionnaire version.")
    _validate(raw, q)
    tiers = tuple(sorted(((t["name"], float(t["min"])) for t in raw["tiers"]),
                         key=lambda t: t[1]))
    return Rubric(version=raw["rubric_version"], status=raw["status"], items=raw["items"],
                  weights={int(k): float(v) for k, v in raw["weights"].items()},
                  coverage_threshold=float(raw["thresholds"]["coverage"]),
                  quality_threshold=float(raw["thresholds"]["evidence_quality"]),
                  tiers=tiers, evidence_weights={k: float(v) for k, v in
                                                 raw["evidence_weights"].items()})


@lru_cache(maxsize=1)
def rubric() -> Rubric:
    return load_rubric()


# ---------------------------------------------------------------------------
# Results
# ---------------------------------------------------------------------------
@dataclass
class ItemScore:
    item_id: str
    dimension: int
    state: str            # scored | unanswered | excluded
    score: float | None   # 0-4
    evidence_status: str | None
    weight: float | None
    note: str | None = None

    @property
    def evidenced(self) -> bool:
        return self.state == "scored" and self.evidence_status in EVIDENCED


# Shown wherever a claimed score appears (owner decision, WS-M checkpoint).
CLAIMED_LABEL = "Claimed score — based on reported answers, not yet evidenced"
INSUFFICIENT = "insufficient evidence"


def evidenced_text(value: float | None, nd: int = 1) -> str:
    return INSUFFICIENT if value is None else f"{value:.{nd}f}"


@dataclass
class DimensionScore:
    dimension: int
    title: str
    claimed: float | None      # 0-100, every scored answer
    evidenced: float | None    # 0-100, Verified and Documented answers only
    coverage: float | None
    evidence_quality: float | None
    status: str                # published | provisional | insufficient
    scorable: int
    answered: int
    missing_items: list[str] = field(default_factory=list)
    to_verify: list[str] = field(default_factory=list)


    @property
    def passes_thresholds(self) -> bool:
        return self.status == "published"

    @property
    def evidenced_shown(self) -> float | None:
        """The evidenced score is shown only for a dimension that passes both thresholds."""
        return self.evidenced if self.passes_thresholds else None


@dataclass
class ScoreReport:
    rubric_version: str
    rubric_status: str
    questionnaire_version: str
    items: dict[str, ItemScore]
    dimensions: dict[int, DimensionScore]
    claimed_composite: float | None
    evidenced_composite: float | None
    tier: str | None
    tier_status: str           # published | provisional | insufficient evidence
    thresholds: dict[str, float]

    @property
    def evidenced_composite_shown(self) -> float | None:
        """Only when every dimension passes; never replaced by the claimed score."""
        return self.evidenced_composite if self.tier_status == "published" else None


# ---------------------------------------------------------------------------
# Item rules
# ---------------------------------------------------------------------------
def _item_evidence_status(evs: list[dict]) -> str:
    """Best status among the item's evidence (returned evidence is ignored); an answer
    with no usable evidence is the respondent's statement only: self-declared."""
    statuses = [e["effective_status"] for e in evs if e["effective_status"] != "returned"]
    for s in STATUS_RANK:
        if s in statuses:
            return s
    return "self_declared"


def _gate_ok(gate: str, evs: list[dict]) -> bool:
    usable = [e for e in evs if e["effective_status"] not in ("returned", "expired")]
    if gate == "requires_primary_evidence":
        return any(e["evidence_type"] in PRIMARY_TYPES for e in usable)
    if gate == "requires_dated_evidence":
        return any(e.get("date") for e in usable)
    raise ValueError(f"Unknown gate {gate}")


def _has_verified(evs: list[dict]) -> bool:
    return any(e["effective_status"] == "verified" for e in evs)


def _score_choice(item: Q.Item, rule: dict, value: Any, evs: list[dict]):
    """(score or None, note). None means: excluded (e.g. a not-scored option)."""
    m = rule["method"]
    gates = rule.get("gates") or {}
    if m == "ordinal":
        if value in rule.get("not_scored_options", []):
            return None, "Option not scored"
        ladder = rule["ladder"]
        score = 4 * ladder.index(value) / (len(ladder) - 1)
        top = rule.get("top_requires_verified")
        if top and score == 4 and not _has_verified(evs):
            return float(top["cap"]), "Top score needs verified evidence"
        return score, None
    if m == "count":
        none_opt = rule["none_option"]
        if none_opt in value:
            return 0.0, None
        counted = [o for o in item.options if o != none_opt]
        ticked = [v for v in value if v in counted
                  and (v not in gates or _gate_ok(gates[v], evs))]
        note = None
        if len(ticked) < len([v for v in value if v in counted]):
            note = "Some options need supporting evidence to count"
        return 4 * len(ticked) / len(counted), note
    if m == "highest":
        best = max(rule["scores"][v] for v in value)
        vt = rule.get("verified_top")
        if vt and any(v in vt["options"] for v in value) and _has_verified(evs):
            best = max(best, vt["score"])
        return float(best), None
    raise ValueError(m)


def _row_score(rule: dict, row: dict) -> float | None:
    rr = rule["row_rule"]
    kind = rr.get("kind")
    if kind == "foundational_dataset":
        avail = row.get("availability")
        if avail is None:
            return None
        if avail in rr["availability"]:
            return float(rr["availability"][avail])
        parts = [row.get(k) for k in ("coverage", "digitisation", "currency")]
        if any(p is None for p in parts):
            return None  # incomplete: unknown, not zero
        return float(rr["available_base"] + rr["coverage"][parts[0]]
                     + rr["digitisation"][parts[1]] + rr["currency"][parts[2]])
    if kind == "status_plus_adequacy":
        st = row.get("status")
        if st is None:
            return None
        bonus = rr["adequacy_bonus"]
        return float(rr["status"][st] + (bonus["add"] if row.get(bonus["column"])
                                         in bonus["options"] else 0))
    v = row.get(rr["column"])
    return None if v is None else float(rr["scores"][v])


def score_item(item: Q.Item, rule: dict, answers: Q.AnswerSet, evs: list[dict],
               weights: dict[str, float]) -> ItemScore:
    ev_status = _item_evidence_status(evs)
    weight = weights.get(ev_status, 0.0)
    base = {"item_id": item.id, "dimension": item.dimension}
    if item.is_table:
        rows = answers.rows.get(item.id, {})
        if rows and all(a.state == "not_applicable" for a in rows.values()):
            return ItemScore(**base, state="excluded", score=None, evidence_status=None,
                             weight=None, note="Not applicable")
        scores = [s for a in rows.values() if a.state == "answered"
                  for s in [_row_score(rule, a.value or {})] if s is not None]
        if not scores:
            return ItemScore(**base, state="unanswered", score=None, evidence_status=None,
                             weight=None)
        return ItemScore(**base, state="scored", score=sum(scores) / len(scores),
                         evidence_status=ev_status, weight=weight,
                         note=f"{len(scores)} of {len(rows)} rows scored"
                         if len(scores) < len(rows) else None)
    a = answers.answers.get(item.id)
    if a is None or a.state in ("do_not_know", "skipped", "disputed"):
        return ItemScore(**base, state="unanswered", score=None, evidence_status=None,
                         weight=None, note={"disputed": "Disputed"}.get(a.state if a else ""))
    if a.state == "not_applicable":
        return ItemScore(**base, state="excluded", score=None, evidence_status=None,
                         weight=None, note="Not applicable")
    score, note = _score_choice(item, rule, a.value, evs)
    if score is None:
        return ItemScore(**base, state="excluded", score=None, evidence_status=None,
                         weight=None, note=note)
    return ItemScore(**base, state="scored", score=score, evidence_status=ev_status,
                     weight=weight, note=note)


def _mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def _weighted(values: dict[int, float | None], weights: dict[int, float]):
    if any(v is None for v in values.values()):
        return None
    total = sum(weights[d] for d in values)
    return sum(values[d] * weights[d] for d in values) / total if total else None


def tier_for(score: float | None, r: Rubric) -> str | None:
    if score is None:
        return None
    name = None
    for n, lo in r.tiers:
        if score >= lo:
            name = n
    return name


def compute(q: Q.Questionnaire, r: Rubric, answers: Q.AnswerSet,
            evidence: list[dict]) -> ScoreReport:
    """evidence: dicts with item_id, evidence_type, date and effective_status."""
    by_item: dict[str, list[dict]] = {}
    for e in evidence:
        by_item.setdefault(e["item_id"], []).append(e)
    visible = set(Q.visible_items(q, answers))
    items: dict[str, ItemScore] = {}
    for item_id in q.order:
        item, rule = q.items[item_id], r.items[item_id]
        if rule["method"] == "not_scored" or item_id not in visible:
            continue
        items[item_id] = score_item(item, rule, answers, by_item.get(item_id, []),
                                    r.evidence_weights)
    dims: dict[int, DimensionScore] = {}
    for dim, title in q.dimensions.items():
        its = [s for s in items.values() if s.dimension == dim]
        counted = [s for s in its if s.state != "excluded"]
        scored = [s for s in counted if s.state == "scored"]
        coverage = len(scored) / len(counted) if counted else None
        quality = _mean([s.weight for s in scored])
        claimed = _mean([s.score for s in scored])
        evidenced = _mean([s.score for s in scored if s.evidenced])
        if coverage is None or coverage < r.coverage_threshold:
            status = "insufficient"
        elif quality is None or quality < r.quality_threshold:
            status = "provisional"
        else:
            status = "published"
        dims[dim] = DimensionScore(
            dimension=dim, title=title,
            claimed=None if claimed is None else claimed * 25,
            evidenced=None if evidenced is None else evidenced * 25,
            coverage=coverage, evidence_quality=quality, status=status,
            scorable=len(counted), answered=len(scored),
            missing_items=[s.item_id for s in counted if s.state == "unanswered"],
            to_verify=[s.item_id for s in scored if s.evidence_status != "verified"])
    claimed_c = _weighted({d: v.claimed for d, v in dims.items()}, r.weights)
    evid_c = _weighted({d: v.evidenced for d, v in dims.items()}, r.weights)
    if all(d.status == "published" for d in dims.values()) and evid_c is not None:
        tier, tier_status = tier_for(evid_c, r), "published"
    elif all(d.status != "insufficient" for d in dims.values()):
        tier, tier_status = None, "provisional"
    else:
        tier, tier_status = None, "insufficient evidence"
    return ScoreReport(rubric_version=r.version, rubric_status=r.status,
                       questionnaire_version=q.version, items=items, dimensions=dims,
                       claimed_composite=claimed_c, evidenced_composite=evid_c, tier=tier,
                       tier_status=tier_status,
                       thresholds={"coverage": r.coverage_threshold,
                                   "evidence_quality": r.quality_threshold})


def score_assessment(actor, assessment_id: int, today: date | None = None) -> ScoreReport:
    """Authorised entry point: reads answers and evidence for one assessment."""
    from services import assessments as A
    from services import evidence as E

    answers = A.answer_set(actor, assessment_id)  # authorises assessment.read
    evs = E.list_evidence(actor, assessment_id)
    if today is not None:
        disputed = A.disputed_items(assessment_id)
        for e in evs:
            e["effective_status"] = E.effective_status(
                e, today, disputed=(e["item_id"], e["row_key"]) in disputed)
    return compute(Q.get(), rubric(), answers, evs)
