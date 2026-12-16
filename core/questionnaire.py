"""Questionnaire v2: load content/questionnaire_v2.yaml, validate it, decide which items
are shown, and validate answers. Pure logic (no database, no Streamlit)."""
from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

import config
from core import conditions as cond

QUESTIONNAIRE_FILE = Path(config.CONTENT_DIR) / "questionnaire_v2.yaml"
ANSWER_STATES = ("answered", "do_not_know", "not_applicable", "skipped")
ANSWER_STATE_LABELS = {"answered": "Answered", "do_not_know": "Do not know",
                       "not_applicable": "Not applicable", "skipped": "Skipped"}
TYPES = ("single", "multiple", "ranked", "table")
MAX_TEXT = 2000
MAX_NUMBER = 1_000_000


class AnswerError(ValueError):
    """User-facing validation error for an answer."""


@dataclass(frozen=True)
class Column:
    key: str
    label: str
    type: str  # single | text | number
    options: tuple[str, ...] = ()
    note: str | None = None
    show_if: str | None = None
    show_if_ast: Any = None


@dataclass(frozen=True)
class Row:
    key: str
    label: str
    label_editable: bool = False


@dataclass(frozen=True)
class Table:
    row_header: str | None
    columns: tuple[Column, ...]
    rows: tuple[Row, ...]
    register: bool = False

    def column(self, key: str) -> Column:
        for c in self.columns:
            if c.key == key:
                return c
        raise KeyError(key)


@dataclass(frozen=True)
class FollowUp:
    prompt: str
    show_if: str | None = None
    show_if_ast: Any = None
    required_for: tuple[str, ...] = ()


@dataclass(frozen=True)
class Item:
    id: str
    dimension: int
    text: str
    type: str
    printed_type: str
    options: tuple[str, ...] = ()
    table: Table | None = None
    ask_if_text: str | None = None
    ask_if: str | None = None
    ask_if_ast: Any = None
    follow_up: FollowUp | None = None
    help: str | None = None
    not_applicable_allowed: bool = True
    scored: bool = True
    glossary: tuple[str, ...] = ()

    @property
    def is_table(self) -> bool:
        return self.type == "table"


@dataclass(frozen=True)
class Questionnaire:
    version: str
    dimensions: dict[int, str]
    items: dict[str, Item]
    glossary: tuple[dict, ...]
    order: tuple[str, ...] = field(default=())

    def by_dimension(self, dim: int) -> list[Item]:
        return [self.items[i] for i in self.order if self.items[i].dimension == dim]

    def term(self, name: str) -> dict | None:
        return next((g for g in self.glossary if g["term"] == name), None)


def _validate_literals(q: Questionnaire) -> None:
    def check(ast, owner: Item, context: str, table_item: Item | None = None):
        for item_id, col, lit in cond.literals(ast):
            if item_id is not None and col is None:
                target = q.items.get(item_id)
                if target is None:
                    raise ValueError(f"{owner.id} {context}: unknown item {item_id}")
                opts = target.options
            elif item_id is not None:
                target = q.items.get(item_id)
                if target is None or target.table is None:
                    raise ValueError(f"{owner.id} {context}: {item_id} is not a table")
                opts = target.table.column(col).options
            else:
                opts = (table_item or owner).options if not (table_item and col) else \
                    table_item.table.column(col).options
            if lit not in opts:
                raise ValueError(f"{owner.id} {context}: {lit!r} is not an option")
        for ref in cond.references(ast):
            if ref not in q.items:
                raise ValueError(f"{owner.id} {context}: unknown item {ref}")
            if q.order.index(ref) >= q.order.index(owner.id) and ref != owner.id:
                raise ValueError(f"{owner.id} {context}: depends on a later item {ref}")

    for item in q.items.values():
        if item.ask_if_ast is not None:
            check(item.ask_if_ast, item, "ask_if")
        if item.follow_up and item.follow_up.show_if_ast is not None:
            check(item.follow_up.show_if_ast, item, "follow_up")
        if item.follow_up:
            for opt in item.follow_up.required_for:
                if opt not in item.options:
                    raise ValueError(f"{item.id}: required_for {opt!r} is not an option")
        if item.table:
            for c in item.table.columns:
                if c.show_if_ast is not None:
                    check(c.show_if_ast, item, f"column {c.key}", table_item=item)


def load(path: Path | str = QUESTIONNAIRE_FILE) -> Questionnaire:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    items: dict[str, Item] = {}
    order = []
    for raw in data["items"]:
        if raw["type"] not in TYPES:
            raise ValueError(f"{raw['id']}: unknown type {raw['type']}")
        table = None
        if raw.get("table"):
            t = raw["table"]
            table = Table(
                row_header=t.get("row_header"),
                columns=tuple(Column(key=c["key"], label=c["label"], type=c["type"],
                                     options=tuple(c.get("options") or ()), note=c.get("note"),
                                     show_if=c.get("show_if"),
                                     show_if_ast=cond.compile_condition(c.get("show_if")))
                              for c in t["columns"]),
                rows=tuple(Row(r["key"], r["label"], bool(r.get("label_editable")))
                           for r in t.get("rows") or ()),
                register=bool(t.get("register")))
        fu = None
        if raw.get("follow_up"):
            f = raw["follow_up"]
            fu = FollowUp(prompt=f["prompt"], show_if=f.get("show_if"),
                          show_if_ast=cond.compile_condition(f.get("show_if")),
                          required_for=tuple(f.get("required_for") or ()))
        item = Item(
            id=raw["id"], dimension=raw["dimension"], text=raw["text"], type=raw["type"],
            printed_type=raw["printed_type"], options=tuple(raw.get("options") or ()),
            table=table, ask_if_text=raw.get("ask_if_text"), ask_if=raw.get("ask_if"),
            ask_if_ast=cond.compile_condition(raw.get("ask_if")), follow_up=fu,
            help=raw.get("help"), not_applicable_allowed=bool(raw["not_applicable_allowed"]),
            scored=bool(raw["scored"]), glossary=tuple(raw.get("glossary") or ()))
        if item.id in items:
            raise ValueError(f"Duplicate item {item.id}")
        items[item.id] = item
        order.append(item.id)
    q = Questionnaire(version=data["questionnaire_version"],
                      dimensions={d["id"]: d["title"] for d in data["dimensions"]},
                      items=items, glossary=tuple(data["glossary"]), order=tuple(order))
    _validate_literals(q)
    return q


@lru_cache(maxsize=1)
def get() -> Questionnaire:
    return load()


# ---------------------------------------------------------------------------
# Answers and visibility
# ---------------------------------------------------------------------------
@dataclass
class Answer:
    """Effective answer for one item (non-table) or one table row."""
    state: str
    value: Any = None
    text: str | None = None
    na_justification: str | None = None
    # provenance (who reported it and when); not part of the answer's value
    respondent_id: str | None = field(default=None, compare=False)
    department: str | None = field(default=None, compare=False)
    reported_at: Any = field(default=None, compare=False)


@dataclass
class AnswerSet:
    """answers[item_id] for non-table items; rows[item_id][row_key] for tables."""
    answers: dict[str, Answer] = field(default_factory=dict)
    rows: dict[str, dict[str, Answer]] = field(default_factory=dict)

    def real_value(self, item_id: str):
        a = self.answers.get(item_id)
        if a is None or a.state != "answered":
            return cond.MISSING
        return a.value

    def answered_rows(self, item_id: str) -> list[dict]:
        return [dict(a.value or {}) for a in self.rows.get(item_id, {}).values()
                if a.state == "answered" and a.value]

    def is_answered(self, item: Item) -> bool:
        if item.is_table:
            return bool(self.answered_rows(item.id))
        return self.real_value(item.id) is not cond.MISSING


def visible_items(q: Questionnaire, answers: AnswerSet) -> list[str]:
    """Items to show, in order. An item with an "Ask if" is shown only when every item it
    refers to is itself shown and really answered, and the condition holds."""
    shown: list[str] = []
    shown_set: set[str] = set()
    for item_id in q.order:
        item = q.items[item_id]
        if item.ask_if_ast is None:
            shown.append(item_id)
            shown_set.add(item_id)
            continue
        refs = cond.references(item.ask_if_ast)
        if not all(r in shown_set and answers.is_answered(q.items[r]) for r in refs):
            continue
        if cond.evaluate(item.ask_if_ast, answers.real_value, answers.answered_rows):
            shown.append(item_id)
            shown_set.add(item_id)
    return shown


def follow_up_visible(item: Item, answers: AnswerSet) -> bool:
    if item.follow_up is None:
        return False
    if item.follow_up.show_if_ast is None:
        return True
    return cond.evaluate(item.follow_up.show_if_ast, answers.real_value, answers.answered_rows)


def column_visible(column: Column, row_value: dict) -> bool:
    if column.show_if_ast is None:
        return True
    return cond.evaluate(column.show_if_ast, lambda _i: cond.MISSING, lambda _i: [],
                         row=row_value)


def _clean_text(text, label="Text"):
    if text is None:
        return None
    text = str(text).strip()
    if len(text) > MAX_TEXT:
        raise AnswerError(f"{label} is too long (maximum {MAX_TEXT} characters).")
    return text or None


def validate(item: Item, state: str, value: Any = None, text: str | None = None,
             na_justification: str | None = None, row_key: str = "") -> Answer:
    """Return a cleaned Answer or raise AnswerError. Values are never estimated or
    filled in: blanks stay None."""
    if state not in ANSWER_STATES:
        raise AnswerError("Unknown answer state.")
    text = _clean_text(text, "Additional information")
    if state == "not_applicable":
        if not item.not_applicable_allowed:
            raise AnswerError("'Not applicable' is not offered for this question.")
        just = _clean_text(na_justification, "Justification")
        if not just:
            raise AnswerError("Explain why this question is not applicable.")
        return Answer(state, None, text, just)
    if state in ("do_not_know", "skipped"):
        return Answer(state, None, text, None)

    if item.is_table:
        return Answer(state, _validate_row(item, row_key, value), text, None)
    if row_key:
        raise AnswerError("This question has no table rows.")
    if item.type == "single":
        if value not in item.options:
            raise AnswerError("Choose one of the listed options.")
        if item.follow_up and value in item.follow_up.required_for and not text:
            raise AnswerError(f"Explain your answer: {item.follow_up.prompt}")
        return Answer(state, value, text, None)
    # multiple / ranked: list of options; for ranked the list order is the priority order
    if not isinstance(value, (list, tuple)) or not value:
        raise AnswerError("Choose at least one option.")
    if len(set(value)) != len(value):
        raise AnswerError("Each option may be chosen only once.")
    bad = [v for v in value if v not in item.options]
    if bad:
        raise AnswerError(f"Not an option for this question: {bad[0]}")
    exclusive = [o for o in item.options if o in ("None", "No dedicated resources",
                                                  "No identified gaps", "No evaluation",
                                                  "No improvement demonstrated",
                                                  "No expressly defined powers")]
    if any(v in exclusive for v in value) and len(value) > 1:
        raise AnswerError(f"'{[v for v in value if v in exclusive][0]}' cannot be combined "
                          "with other options.")
    if item.type == "multiple":
        value = [o for o in item.options if o in value]  # store in printed order
    return Answer(state, list(value), text, None)


def _validate_row(item: Item, row_key: str, value: Any) -> dict:
    table = item.table
    if not isinstance(value, dict):
        raise AnswerError("Fill in the row.")
    if table.register:
        if not row_key:
            raise AnswerError("Missing row reference.")
    else:
        row = next((r for r in table.rows if r.key == row_key), None)
        if row is None:
            raise AnswerError("Unknown row for this table.")
    known = {c.key for c in table.columns} | {"row_label"}
    extra = set(value) - known
    if extra:
        raise AnswerError(f"Unknown column: {sorted(extra)[0]}")
    out: dict[str, Any] = {}
    if "row_label" in value:
        row = next((r for r in table.rows if r.key == row_key), None)
        if row is None or not row.label_editable:
            raise AnswerError("This row's label cannot be changed.")
        out["row_label"] = _clean_text(value["row_label"], "Row label")
    for col in table.columns:
        v = value.get(col.key)
        if v in ("", None):
            continue
        if col.type == "single":
            if v not in col.options:
                raise AnswerError(f"{col.label}: choose one of the listed options.")
        elif col.type == "number":
            if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0 \
                    or v > MAX_NUMBER or int(v) != v:
                raise AnswerError(f"{col.label}: enter a whole number (leave blank if not "
                                  "known; do not estimate).")
            v = int(v)
        else:
            v = _clean_text(v, col.label)
            if v is None:
                continue
        out[col.key] = v
    # columns hidden by their condition are dropped, never kept as stale values
    out = {k: v for k, v in out.items()
           if k == "row_label" or column_visible(table.column(k), out)}
    if not any(k != "row_label" for k in out):
        raise AnswerError("Fill in at least one column, or mark the row 'Do not know'.")
    return out


@dataclass(frozen=True)
class PendingFollowOn:
    """A question not asked yet because a question it depends on is 'Do not know' (or is
    itself pending). Listed in the Data Request list so nothing disappears silently."""
    item_id: str
    trigger_id: str

    @property
    def note(self) -> str:
        return f"to be asked once {self.trigger_id} is answered"


def pending_follow_ons(q: Questionnaire, answers: AnswerSet) -> list[PendingFollowOn]:
    pending: dict[str, PendingFollowOn] = {}
    for item_id in q.order:
        item = q.items[item_id]
        if item.ask_if_ast is None:
            continue
        for ref in sorted(cond.references(item.ask_if_ast), key=q.order.index):
            ref_item = q.items[ref]
            if ref_item.is_table:
                rows = answers.rows.get(ref, {})
                unknown = bool(rows) and not answers.answered_rows(ref) and all(
                    a.state == "do_not_know" for a in rows.values())
            else:
                a = answers.answers.get(ref)
                unknown = a is not None and a.state == "do_not_know"
            if unknown or ref in pending:
                pending[item_id] = PendingFollowOn(item_id, ref)
                break
    return list(pending.values())
