"""Small accessible UI components: status chips, evidence meters, empty states.

Status is always given in words (and a symbol), never by colour alone. Every piece of
text placed in HTML is escaped.
"""
from __future__ import annotations

import html

import streamlit as st

# kind → (symbol, text colour, background); text/background pairs meet WCAG AA (≥ 4.5:1).
CHIP_STYLES = {
    "done": ("✓", "#14532D", "#DCFCE7"),
    "progress": ("◐", "#713F12", "#FEF3C7"),
    "todo": ("○", "#374151", "#F3F4F6"),
    "warn": ("!", "#7F1D1D", "#FEE2E2"),
    "info": ("i", "#1E3A8A", "#DBEAFE"),
}


def chip_html(label: str, kind: str = "info") -> str:
    symbol, fg, bg = CHIP_STYLES.get(kind, CHIP_STYLES["info"])
    return (f'<span class="tk-chip" role="status" style="color:{fg};background:{bg};'
            f'border:1px solid {fg}33;border-radius:999px;padding:.05rem .55rem;'
            f'font-size:.78rem;font-weight:700;white-space:nowrap">'
            f'<span aria-hidden="true">{symbol}</span> {html.escape(label)}</span>')


def chip(label: str, kind: str = "info", target=None) -> None:
    (target or st).markdown(chip_html(label, kind), unsafe_allow_html=True)


EVIDENCE_STATUS_KIND = {
    "verified": ("Verified", "done"),
    "documented_unverified": ("Documented, not yet verified", "progress"),
    "self_declared": ("Self-declared", "todo"),
    "returned": ("Returned by reviewer", "warn"),
    "expired": ("Evidence expired", "warn"),
    "disputed": ("Disputed", "warn"),
}


def evidence_chip(status: str, target=None) -> None:
    label, kind = EVIDENCE_STATUS_KIND.get(status, (status.replace("_", " ").capitalize(),
                                                     "info"))
    chip(label, kind, target)


def meter_text(m) -> str:
    if not m.asked:
        return "No questions apply yet"
    return (f"{m.answered} of {m.asked} answered · {m.documented} with documents "
            f"({m.verified} verified)")


def evidence_meter(by_dimension: dict, titles: dict[int, str]) -> None:
    """One labelled bar per dimension: the share of asked questions backed by documents."""
    for d, m in by_dimension.items():
        share = (m.documented / m.asked) if m.asked else 0.0
        st.progress(min(share, 1.0), text=f"{d}. {titles.get(d, '')} — {meter_text(m)}")


def empty_state(title: str, body: str) -> None:
    with st.container(border=True):
        st.markdown(f"**{title}**")
        st.caption(body)
