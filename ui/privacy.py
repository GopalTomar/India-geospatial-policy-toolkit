"""Render docs/PRIVACY_NOTICE.md in the app."""
from pathlib import Path

import streamlit as st

NOTICE = Path(__file__).resolve().parents[1] / "docs" / "PRIVACY_NOTICE.md"


def render_notice() -> None:
    if NOTICE.exists():
        st.markdown(NOTICE.read_text(encoding="utf-8"))
    else:
        st.warning("The privacy notice has not been published yet.")


def render_page(actor=None) -> None:
    st.title("Privacy notice")
    render_notice()
