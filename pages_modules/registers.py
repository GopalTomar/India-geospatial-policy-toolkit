"""Geospatial Data and Institutional Register, on screen (deliverable 4)."""
from types import SimpleNamespace

import streamlit as st

from pages_modules.assessment import _pick_assessment
from services import authz, textguards
from services import deliverables as D
from services import policy_builder as P
from ui import components as C
from ui import context


def render():
    actor = context.actor()
    st.title("Registers")
    st.caption("Custodianship, foundational datasets, authoritative sources, systems, "
               "platforms and standards as recorded in the assessment. Blank values are "
               "unknown, not zero. The status column shows the evidence behind each entry.")
    pick = _pick_assessment(actor)
    if not pick:
        return
    if not authz.allowed(actor, "preview.view", pick["state_code"]):
        st.info("Your role cannot open the registers for this assessment.")
        return
    inp = P.inputs_for(actor, pick["id"])
    wb = D.data_register(SimpleNamespace(inputs=inp, label=textguards.DRAFT_LABEL))
    for sheet in wb.sheets:
        st.subheader(sheet.name)
        if sheet.note:
            st.caption(sheet.note)
        if not sheet.rows:
            C.empty_state("Nothing recorded yet",
                          "Answer the related questions to fill this register.")
            continue
        st.dataframe([dict(zip(sheet.columns, ["" if v is None else str(v) for v in r],
                               strict=True)) for r in sheet.rows],
                     hide_index=True, width="stretch")
