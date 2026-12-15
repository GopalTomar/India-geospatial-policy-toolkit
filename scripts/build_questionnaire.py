"""Generate content/questionnaire_v2.yaml from docs/specs/policy_toolkit_questions.md.

Everything printed in the questionnaire (item text, printed type line, options in printed
order, table rows/columns/options, instructions, glossary) is copied verbatim by the
parser. Only the machine forms of the printed prose rules are hand-written in RULES
below: each keeps the printed text next to it (`ask_if_text`, `follow_up.prompt`) so
the two can be compared line by line.

Run:  .venv\\Scripts\\python.exe -m scripts.build_questionnaire
"""
from __future__ import annotations

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / "docs" / "specs" / "policy_toolkit_questions.md"
OUT = ROOT / "content" / "questionnaire_v2.yaml"
VERSION = "v4-2026-12"  # questionnaire v4 (policy_toolkit_questions_updated_4)

SEP = " • "
ITEM_RE = re.compile(r"^(\d)\.(\d+) (.+)$")
DIM_RE = re.compile(r"^### Dimension (\d): (.+)$")

# Gateway items where "Not applicable" is not offered: every State has a status here,
# and the printed options already include the "none" answer.
NO_NA = {"1.1", "1.4", "1.6", "2.1", "3.1", "4.1", "5.1", "6.1", "5.4"}

OPERATIONAL_2_2 = ["Pilot", "Operational for selected departments", "Operational statewide",
                   "Operational but currently unavailable"]

# Machine forms of printed prose. Strings must be exact option labels (validated on load).
RULES: dict[str, dict] = {
    "1.1": {"follow_when": '1.1 != "No agency or cell exists"'},
    "1.2": {"ask_if": '1.1 in ["An existing department informally performs nodal functions", '
                      '"Formally designated agency or cell exists"]'},
    "1.3": {"ask_if": '1.1 in ["An existing department informally performs nodal functions", '
                      '"Formally designated agency or cell exists"]'},
    "1.4": {"follow_when": '1.4 in ["Yes, adopted and being implemented", '
                           '"Adopted but not implemented", "Under development"]'},
    "1.5": {"ask_if": '1.4 != "No"'},
    "1.7": {"ask_if": '1.6 != "None"'},
    "2.2": {"ask_if": 'not 2.1 contains "None"'},
    "2.3": {"follow_when": '2.3 != "No"'},
    "2.6": {"follow_when": '2.6 in ["Yes, for all key datasets", "Yes, for selected datasets"]'},
    "3.2": {"ask_if": '3.1 != "None"'},
    "3.3": {"ask_if": "any(2.2.status in " + str(OPERATIONAL_2_2).replace("'", '"') + ")"},
    # Owner decision (WS-E checkpoint): only Pilot/Operational systems count as platforms.
    "3.4": {"ask_if": "count(2.2.status in " + str(OPERATIONAL_2_2).replace("'", '"') + ") > 1"},
    "3.5": {"follow_when": '3.5 not in ["Not used", "Planned"]'},
    "3.7": {"follow_when": 'not 3.7 contains "None"'},
    "4.2": {"ask_if": '4.1 != "No trained personnel available"'},
    "4.4": {"follow_when": '4.4 != "None"'},
    "4.5": {"ask_if": '4.4 in ["Regular programmes", "Occasional programmes"]'},
    "4.6": {"follow_when": '4.6 in ["Formal partnership, inactive", "Active formal partnership(s)"]'},
    "5.1": {"follow_when": '5.1 not in ["Informal arrangements only", "Under development", '
                           '"None identified"]'},
    "5.2": {"ask_if": '5.1 != "None identified"'},
    "5.3": {"ask_if": '5.1 != "None identified"'},
    "5.4": {"follow_when": '5.4 != "None identified"',
            "text_required_for": ["Not applicable (explain)"]},
    "5.5": {"follow_when": '5.5 != "None identified"'},
    "5.6": {"follow_when": '5.6 != "None identified"'},
    "5.8": {"follow_when": '5.8 != "None identified"'},
    "6.2": {"ask_if": '6.1 != "None"'},
    "6.3": {"ask_if": 'any(6.2.status == "Operational")'},
    "6.4": {"follow_when": '6.4 in ["Yes, operational", "Pilot services only"]'},
    "6.5": {"ask_if": '6.4 in ["Yes, operational", "Pilot services only"]'},
    "6.6": {"follow_when": '6.6 != "No"'},
    "6.7": {"follow_when": '6.7 != "No"'},
}

# Column display conditions (printed as prose in the table instructions).
COLUMN_RULES = {
    ("2.5", "coverage"): 'availability == "Available"',
    ("2.5", "digitisation"): 'availability == "Available"',
    ("2.5", "currency"): 'availability == "Available"',
    ("3.6", "adequate_for_needs"): 'status in ["Operational", "Pilot"]',
    ("6.2", "application_and_department"): 'status != "None"',
}
NUMBER_COLUMNS = {("4.2", "trained_staff_number")}
EDITABLE_ROW_LABELS = {("4.2", "Other (specify)")}
REGISTER_TABLES = {"2.2"}

# Glossary terms the questionnaire refers to by paraphrase (auto-matching finds the rest).
EXTRA_GLOSSARY = {
    "1.1": ["Establishing instrument"],
    "1.8": ["Data custodianship"],
    "2.5": ["Data currency"],
    "2.6": ["Authoritative data source"],
    "3.2": ["Hybrid hosting"],
}  # rows added by the respondent


def key(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def split_type_line(line: str) -> dict:
    """Split the printed type line into type, ask_if text, follow-up prompt, help."""
    out = {"printed_type": line, "ask_if_text": None, "follow_up": None, "help": []}
    head, _, rest = line.partition(" · Ask if: ")
    if rest:
        cond, _dot, after = rest.partition(". ")
        out["ask_if_text"] = cond.rstrip(".")
        if after:
            out["help"].append(after.strip())
    # head: "Single choice. If ..., give ... (text)." or "Table · One row per function. ..."
    if head.startswith("Table"):
        kind, _, tail = head.partition(" · ")
        out["kind"] = "table"
        if tail:
            out["help"].insert(0, tail.strip())
        return out
    first, _, tail = head.partition(". ")
    kind = first.strip()
    if kind == "Multiple choice, ranked" or kind == "Multiple choice, with priorities (text)":
        out["kind"] = "ranked"
    elif kind.startswith("Multiple choice"):
        out["kind"] = "multiple"
    elif kind.startswith("Single choice"):
        out["kind"] = "single"
    else:
        raise ValueError(f"Unknown printed type: {line}")
    if kind in ("Multiple choice, with priorities (text)",
                "Multiple choice, with evidence or reference (text)"):
        out["follow_up"] = kind.split("with ", 1)[1].replace(" (text)", "")
    if tail:
        sentences = re.split(r"(?<=\.)\s+", tail.strip())
        text_parts = [s for s in sentences if "(text)" in s]
        others = [s for s in sentences if "(text)" not in s]
        if text_parts:
            out["follow_up"] = " ".join(text_parts).replace(" (text)", "")
        if others:
            out["help"].append(" ".join(others))
    return out


def parse_column_options(line: str) -> dict[str, dict]:
    """'Basis: A • B' or 'Availability: A • B. Coverage: C • D (note)' → {header: {...}}."""
    parts = re.split(r"(?:^|\.\s+)([A-Z][A-Za-z ]*?):\s", line)
    result = {}
    for i in range(1, len(parts), 2):
        header, body = parts[i].strip(), parts[i + 1].strip().rstrip(".")
        note = None
        m = re.search(r"\s\(([^)]*)\)$", body)
        if m and SEP in body:
            note, body = m.group(1), body[:m.start()]
        result[header] = {"options": body.split(SEP), "note": note}
    return result


def parse_table(lines: list[str]) -> tuple[list[str], list[list[str]]]:
    header = [c.strip() for c in lines[0].strip("|").split("|")]
    rows = []
    for ln in lines[2:]:
        cells = [c.strip() for c in ln.strip("|").split("|")]
        rows.append(cells)
    return header, rows


def parse(md: str) -> dict:
    lines = md.splitlines()
    dims, items, glossary = [], [], []
    i, dim = 0, None
    while i < len(lines):
        ln = lines[i].rstrip()
        if (m := DIM_RE.match(ln)):
            dim = int(m.group(1))
            dims.append({"id": dim, "title": m.group(2)})
            i += 1
            continue
        if ln.strip() == "Glossary of Terms":
            j = i + 1
            while not lines[j].startswith("|"):
                j += 1
            tbl = []
            while j < len(lines) and lines[j].startswith("|"):
                tbl.append(lines[j])
                j += 1
            _, rows = parse_table(tbl)
            for no, term, definition in rows:
                glossary.append({"no": int(no), "term": term, "definition": definition})
            i = j
            continue
        if (m := ITEM_RE.match(ln)) and dim is not None:
            item_id = f"{m.group(1)}.{m.group(2)}"
            j = i + 1
            block = []
            while j < len(lines) and not ITEM_RE.match(lines[j]) and not DIM_RE.match(lines[j]) \
                    and lines[j].strip() != "Glossary of Terms":
                block.append(lines[j])
                j += 1
            items.append(build_item(item_id, dim, m.group(3), block))
            i = j
            continue
        i += 1
    return {"dimensions": dims, "items": items, "glossary": glossary}


def build_item(item_id: str, dim: int, text: str, block: list[str]) -> dict:
    content = [b for b in block if b.strip()]
    meta = split_type_line(content[0].strip())
    item = {"id": item_id, "dimension": dim, "text": text, "type": meta["kind"],
            "printed_type": meta["printed_type"]}
    rule = RULES.get(item_id, {})
    item["ask_if_text"] = meta["ask_if_text"]
    item["ask_if"] = rule.get("ask_if")
    if bool(item["ask_if_text"]) != bool(item["ask_if"]):
        raise ValueError(f"{item_id}: printed Ask-if and machine rule must both exist or not")
    if meta["kind"] == "table":
        tbl = [b for b in content[1:] if b.startswith("|")]
        header, rows = parse_table(tbl)
        col_lines = [b for b in content[1:] if not b.startswith("|")]
        col_opts = parse_column_options(col_lines[0].strip()) if col_lines else {}
        columns = []
        is_register = item_id in REGISTER_TABLES
        for h in (header if is_register else header[1:]):
            ck = key(h)
            col = {"key": ck, "label": h}
            if h in col_opts:
                col["type"] = "single"
                col["options"] = col_opts[h]["options"]
                if col_opts[h]["note"]:
                    col["note"] = col_opts[h]["note"]
            elif (item_id, ck) in NUMBER_COLUMNS:
                col["type"] = "number"
            else:
                col["type"] = "text"
            if (item_id, ck) in COLUMN_RULES:
                col["show_if"] = COLUMN_RULES[(item_id, ck)]
            columns.append(col)
        missing = set(col_opts) - set(header)
        if missing:
            raise ValueError(f"{item_id}: option lists for unknown columns {missing}")
        item["table"] = {"row_header": None if is_register else header[0], "columns": columns}
        if item_id in REGISTER_TABLES:
            item["table"]["register"] = True
            item["table"]["rows"] = []
        else:
            item["table"]["rows"] = [
                {"key": key(r[0]), "label": r[0],
                 **({"label_editable": True} if (item_id, r[0]) in EDITABLE_ROW_LABELS else {})}
                for r in rows]
    else:
        item["options"] = content[1].strip().split(SEP)
    item["follow_up"] = None
    if meta["follow_up"]:
        item["follow_up"] = {"prompt": meta["follow_up"], "show_if": rule.get("follow_when")}
        if rule.get("text_required_for"):
            item["follow_up"]["required_for"] = rule["text_required_for"]
    item["help"] = " ".join(meta["help"]) or None
    item["not_applicable_allowed"] = item_id not in NO_NA
    item["scored"] = meta["kind"] != "ranked" and item_id not in {"2.2", "3.2", "6.3"}
    return item


def attach_glossary(data: dict) -> None:
    terms = []
    for g in data["glossary"]:
        full = g["term"]
        names = {full}
        m = re.match(r"^(.*?) \(([^)]*)\)(.*)$", full)
        if m:
            names |= {(m.group(1) + m.group(3)).strip(), m.group(2)}
        names |= {n.split(" / ")[0] for n in list(names)}
        terms.append((full, sorted(names, key=len, reverse=True)))
    for item in data["items"]:
        hay = " ".join([item["text"], item.get("printed_type") or "", item.get("help") or "",
                        " ".join(item.get("options", [])),
                        " ".join(c["label"] + " " + " ".join(c.get("options", []))
                                 for c in (item.get("table") or {}).get("columns", [])),
                        " ".join(r["label"] for r in (item.get("table") or {}).get("rows", []))])
        found = []
        for full, names in terms:
            for n in names:
                stem = n[:-1] if n.endswith("s") and len(n) > 4 else n
                pattern = r"(?<![A-Za-z])" + re.escape(stem) + r"s?(?![A-Za-z])"
                flags = 0 if (n.isupper() or len(n) <= 4) else re.IGNORECASE
                if re.search(pattern, hay, flags):
                    found.append(full)
                    break
        for extra in EXTRA_GLOSSARY.get(item["id"], []):
            if extra not in [t for t, _ in terms]:
                raise ValueError(f"Unknown glossary term {extra}")
            if extra not in found:
                found.append(extra)
        item["glossary"] = found


def main() -> None:
    data = parse(SPEC.read_text(encoding="utf-8"))
    attach_glossary(data)
    doc = {"questionnaire_version": VERSION,
           "source": "docs/specs/policy_toolkit_questions.md",
           "answer_states": ["answered", "do_not_know", "not_applicable", "skipped"],
           "dimensions": data["dimensions"], "items": data["items"],
           "glossary": data["glossary"]}
    OUT.parent.mkdir(exist_ok=True)
    header = ("# GENERATED by scripts/build_questionnaire.py from "
              "docs/specs/policy_toolkit_questions.md.\n"
              "# Printed text is copied verbatim; only ask_if / show_if expressions are "
              "hand-written (scripts/build_questionnaire.py RULES).\n")
    OUT.write_text(header + yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=100),
                   encoding="utf-8", newline="\n")
    print(f"{len(data['items'])} items, {len(data['glossary'])} glossary terms -> "
          f"{OUT.name}")


if __name__ == "__main__":
    main()
