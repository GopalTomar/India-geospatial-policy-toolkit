"""Loaders for versioned content: verified sources and the requirement library."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlparse

import yaml

import config
from core import questionnaire as Q

CONTENT = Path(config.CONTENT_DIR)
BINDING_CLASSES = ("yes", "policy", "licence", "standard", "advisory", "reference", "no")


@dataclass(frozen=True)
class Source:
    id: str
    title: str
    issuer: str | None
    date: str | None
    url: str
    binding: str
    checked_on: date


@dataclass(frozen=True)
class Requirement:
    id: str
    source_id: str
    text: str
    clause_ref: str | None
    tested_by: tuple[str, ...]
    binding: bool


@lru_cache(maxsize=1)
def sources() -> dict[str, Source]:
    raw = yaml.safe_load((CONTENT / "sources.yaml").read_text(encoding="utf-8"))
    checked = raw["checked_on"]
    out = {}
    for s in raw["sources"]:
        url = urlparse(s["url"])
        if url.scheme != "https" or not url.netloc:
            raise ValueError(f"Source {s['id']} needs an https URL")
        if str(s["binding"]) not in BINDING_CLASSES:
            raise ValueError(f"Source {s['id']}: unknown binding class")
        if s["id"] in out:
            raise ValueError(f"Duplicate source {s['id']}")
        out[s["id"]] = Source(s["id"], s["title"], s.get("issuer"), s.get("date"), s["url"],
                              str(s["binding"]), s.get("checked_on", checked))
    return out


def best_practice_sources() -> list[dict]:
    raw = yaml.safe_load((CONTENT / "sources.yaml").read_text(encoding="utf-8"))
    return list(raw.get("best_practice_only", []))


@lru_cache(maxsize=1)
def requirements() -> dict[str, Requirement]:
    raw = yaml.safe_load((CONTENT / "requirements.yaml").read_text(encoding="utf-8"))
    srcs, q = sources(), Q.get()
    out = {}
    for r in raw["requirements"]:
        if r["source_id"] not in srcs:
            raise ValueError(f"{r['id']}: unknown source {r['source_id']}")
        for item in r["tested_by"]:
            if item not in q.items:
                raise ValueError(f"{r['id']}: unknown item {item}")
        out[r["id"]] = Requirement(r["id"], r["source_id"], r["text"], r.get("clause_ref"),
                                   tuple(r["tested_by"]),
                                   srcs[r["source_id"]].binding == "yes")
    return out
