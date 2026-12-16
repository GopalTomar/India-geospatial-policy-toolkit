"""Toolkit home: what the toolkit does and where to start."""
import streamlit as st

from core import toolkit
from services import authz
from ui import context


def render():
    actor = context.actor()
    st.title("State Geospatial Policy Toolkit")
    st.markdown(
        "State/UT representatives answer a 50-question assessment, attaching evidence for "
        "each answer. Reviewers verify the evidence. The toolkit then scores readiness "
        "(evidenced scores, with the “Claimed score — based on reported answers, not yet "
        "evidenced” alongside), identifies gaps, lets the State choose "
        "which gaps to address, and assembles a draft policy package in which every "
        "statement is traced to evidence or clearly marked as missing.")
    st.subheader("Where to start")
    cards = [("Answer the questionnaire",
              "Record the State/UT's current position, one question at a time.",
              "Evidence for each answer: an Act, order, notification, web page or document.",
              "Saved answers and evidence, ready for review.",
              "Open the questionnaire", "assessment")]
    if authz.allowed(actor, "evidence.verify"):
        cards.append(("Review evidence", "Verify or return submitted evidence and resolve "
                      "conflicting answers.", "Access to the cited instruments.",
                      "Verified evidence and resolved disputes.", "Open the review queue",
                      "review"))
    cards.append(("Understand the terms", "Definitions of the 35 terms used in the "
                  "questionnaire.", "Nothing.", "Plain definitions.", "Open the glossary",
                  "glossary"))
    cols = st.columns(len(cards))
    for col, card in zip(cols, cards, strict=True):
        with col:
            toolkit.action_card(*card)
    st.divider()
    st.caption("No score exists until a State/UT answers; unknown values stay blank and "
               "are listed as data required. Drafts are labelled DRAFT FOR REVIEW, and "
               "FINAL DRAFT — not an approved policy after the State confirms them.")
