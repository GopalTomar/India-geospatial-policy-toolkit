"""A tiny, safe expression language for "Ask if" and column/follow-up conditions.

No ``eval``: input is tokenised and parsed into a small tuple AST.

Grammar::

    expr    := and_ ("or" and_)*
    and_    := unary ("and" unary)*
    unary   := "not" unary | primary
    primary := "(" expr ")"
             | "any" "(" ITEM "." NAME tail ")"     # any table row matches
             | "rows" "(" ITEM ")" NUMOP NUMBER     # number of answered rows
             | "count" "(" ITEM "." NAME tail ")" NUMOP NUMBER  # rows matching
             | (ITEM | NAME) tail                    # NAME = column of the current row
    tail    := ("==" | "!=") STRING | "in" LIST | "not" "in" LIST
             | "contains" STRING | "contains" "any" LIST
    LIST    := "[" STRING ("," STRING)* "]"

Rule: a comparison on an item that is unanswered (or answered "Do not know" /
"Not applicable") is false, whichever operator is used, so dependent questions
appear only once their trigger has a real answer.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

TOKEN_RE = re.compile(r"""
    \s*(?:
      (?P<item>\d+\.\d+)
    | (?P<string>"[^"]*")
    | (?P<number>\d+)
    | (?P<op>==|!=|>=|<=|>|<)
    | (?P<punct>[()\[\],.])
    | (?P<name>[A-Za-z_][A-Za-z0-9_]*)
    )""", re.VERBOSE)
KEYWORDS = {"and", "or", "not", "in", "contains", "any", "rows", "count"}

MISSING = object()


class ConditionError(ValueError):
    pass


@dataclass(frozen=True)
class Tok:
    kind: str
    value: str


def tokenize(src: str) -> list[Tok]:
    pos, out = 0, []
    src = src.strip()
    while pos < len(src):
        m = TOKEN_RE.match(src, pos)
        if not m or m.end() == pos:
            raise ConditionError(f"Unexpected text at {pos}: {src[pos:pos + 15]!r}")
        kind = m.lastgroup
        val = m.group(kind)
        if kind == "name" and val in KEYWORDS:
            kind = "kw"
        out.append(Tok(kind, val))
        pos = m.end()
    return out


class _Parser:
    def __init__(self, toks):
        self.t, self.i = toks, 0

    def peek(self, kind=None, value=None):
        if self.i >= len(self.t):
            return None
        tok = self.t[self.i]
        if (kind and tok.kind != kind) or (value and tok.value != value):
            return None
        return tok

    def take(self, kind=None, value=None):
        tok = self.peek(kind, value)
        if tok is None:
            found = self.t[self.i].value if self.i < len(self.t) else "end"
            raise ConditionError(f"Expected {value or kind}, found {found!r}")
        self.i += 1
        return tok

    def parse(self):
        node = self.expr()
        if self.i != len(self.t):
            raise ConditionError(f"Unexpected {self.t[self.i].value!r}")
        return node

    def expr(self):
        node = self.and_()
        while self.peek("kw", "or"):
            self.take()
            node = ("or", node, self.and_())
        return node

    def and_(self):
        node = self.unary()
        while self.peek("kw", "and"):
            self.take()
            node = ("and", node, self.unary())
        return node

    def unary(self):
        if self.peek("kw", "not"):
            self.take()
            return ("not", self.unary())
        return self.primary()

    def primary(self):
        if self.peek("punct", "("):
            self.take()
            node = self.expr()
            self.take("punct", ")")
            return node
        if self.peek("kw", "any"):
            self.take()
            self.take("punct", "(")
            item = self.take("item").value
            self.take("punct", ".")
            col = self.take("name").value
            op, val = self.tail()
            self.take("punct", ")")
            return ("any", item, col, op, val)
        if self.peek("kw", "count"):
            self.take()
            self.take("punct", "(")
            item = self.take("item").value
            self.take("punct", ".")
            col = self.take("name").value
            op, val = self.tail()
            self.take("punct", ")")
            numop = self.take("op").value
            num = int(self.take("number").value)
            return ("count", item, col, op, val, numop, num)
        if self.peek("kw", "rows"):
            self.take()
            self.take("punct", "(")
            item = self.take("item").value
            self.take("punct", ")")
            op = self.take("op").value
            num = int(self.take("number").value)
            return ("rows", item, op, num)
        if self.peek("item"):
            return ("cmp", "item", self.take().value, *self.tail())
        if self.peek("name"):
            return ("cmp", "col", self.take().value, *self.tail())
        raise ConditionError("Expected a condition")

    def string(self):
        return self.take("string").value[1:-1]

    def list_(self):
        self.take("punct", "[")
        vals = [self.string()]
        while self.peek("punct", ","):
            self.take()
            vals.append(self.string())
        self.take("punct", "]")
        return tuple(vals)

    def tail(self):
        if self.peek("op", "==") or self.peek("op", "!="):
            return self.take().value, self.string()
        if self.peek("kw", "in"):
            self.take()
            return "in", self.list_()
        if self.peek("kw", "not"):
            self.take()
            self.take("kw", "in")
            return "not in", self.list_()
        if self.peek("kw", "contains"):
            self.take()
            if self.peek("kw", "any"):
                self.take()
                return "contains any", self.list_()
            return "contains", self.string()
        raise ConditionError("Expected ==, !=, in, not in or contains")


def parse(src: str):
    return _Parser(tokenize(src)).parse()


def references(node) -> set[str]:
    """Item ids referenced by a parsed condition."""
    kind = node[0]
    if kind in ("and", "or"):
        return references(node[1]) | references(node[2])
    if kind == "not":
        return references(node[1])
    if kind in ("any", "rows", "count"):
        return {node[1]}
    if kind == "cmp" and node[1] == "item":
        return {node[2]}
    return set()


def literals(node) -> list[tuple[str, str | None, str]]:
    """(item_or_None, column_or_None, literal) for validating against option labels."""
    kind = node[0]
    if kind in ("and", "or"):
        return literals(node[1]) + literals(node[2])
    if kind == "not":
        return literals(node[1])
    if kind in ("any", "count"):
        vals = node[4] if isinstance(node[4], tuple) else (node[4],)
        return [(node[1], node[2], v) for v in vals]
    if kind == "cmp":
        vals = node[4] if isinstance(node[4], tuple) else (node[4],)
        item = node[2] if node[1] == "item" else None
        col = node[2] if node[1] == "col" else None
        return [(item, col, v) for v in vals]
    return []


def _compare(value: Any, op: str, ref) -> bool:
    if value is MISSING or value is None:
        return False
    if op in ("contains", "contains any"):
        if not isinstance(value, (list, tuple)):
            value = [value]
        refs = ref if isinstance(ref, tuple) else (ref,)
        return any(r in value for r in refs)
    if isinstance(value, (list, tuple)):
        raise ConditionError("Use 'contains' for multiple-choice answers")
    if op == "==":
        return value == ref
    if op == "!=":
        return value != ref
    if op == "in":
        return value in ref
    if op == "not in":
        return value not in ref
    raise ConditionError(f"Unknown operator {op}")


_NUMOPS: dict[str, Callable[[int, int], bool]] = {
    "==": lambda a, b: a == b, "!=": lambda a, b: a != b, ">": lambda a, b: a > b,
    ">=": lambda a, b: a >= b, "<": lambda a, b: a < b, "<=": lambda a, b: a <= b,
}


def evaluate(node, value_of: Callable[[str], Any], rows_of: Callable[[str], list[dict]],
             row: dict | None = None) -> bool:
    """value_of(item) → answer value or MISSING; rows_of(item) → answered table rows."""
    kind = node[0]
    if kind == "or":
        return evaluate(node[1], value_of, rows_of, row) or evaluate(node[2], value_of, rows_of, row)
    if kind == "and":
        return evaluate(node[1], value_of, rows_of, row) and \
            evaluate(node[2], value_of, rows_of, row)
    if kind == "not":
        return not evaluate(node[1], value_of, rows_of, row)
    if kind == "any":
        _, item, col, op, ref = node
        return any(_compare(r.get(col, MISSING), op, ref) for r in rows_of(item))
    if kind == "count":
        _, item, col, op, ref, numop, num = node
        n = sum(1 for r in rows_of(item) if _compare(r.get(col, MISSING), op, ref))
        return _NUMOPS[numop](n, num)
    if kind == "rows":
        _, item, op, num = node
        return _NUMOPS[op](len(rows_of(item)), num)
    if kind == "cmp":
        _, scope, name, op, ref = node
        if scope == "item":
            return _compare(value_of(name), op, ref)
        return _compare((row or {}).get(name, MISSING), op, ref)
    raise ConditionError(f"Bad node {kind}")


def compile_condition(src: str | None):
    """Parse once; returns None for "always"."""
    return parse(src) if src else None
