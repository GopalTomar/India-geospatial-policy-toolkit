"""Glossary of the 35 questionnaire terms (verbatim from the questionnaire)."""
import streamlit as st

from core import questionnaire as Q


def render():
    q = Q.get()
    st.title("Glossary")
    st.caption("Definitions as printed in the questionnaire. Terms are also shown as tips "
               "next to the questions that use them.")
    term = st.text_input("Search terms", placeholder="e.g. SDI, cadastral, licence")
    rows = [g for g in q.glossary
            if not term or term.lower() in (g["term"] + " " + g["definition"]).lower()]
    used_by = {}
    for item_id in q.order:
        for t in q.items[item_id].glossary:
            used_by.setdefault(t, []).append(item_id)
    st.dataframe([{"No.": g["no"], "Term": g["term"], "Definition": g["definition"],
                   "Questions": ", ".join(used_by.get(g["term"], []))} for g in rows],
                 hide_index=True, width="stretch")
