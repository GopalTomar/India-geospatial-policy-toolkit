"""Implementation Roadmap: actions from the gaps the State selected."""
from __future__ import annotations

import streamlit as st

from services import authz
from services import roadmap as R
from ui import context


def render():
    from pages_modules.assessment import _pick_assessment

    actor = context.actor()
    st.title("Implementation roadmap")
    st.caption("Actions come only from gaps the State chose to address. Phases are indicative "
               "and never precede a dependency. Owners are institution types unless documented "
               "evidence names the body. Targets are for the State to set.")
    pick = _pick_assessment(actor)
    if not pick:
        return
    if not authz.allowed(actor, "preview.view", pick["state_code"]):
        st.info("Your role cannot open the roadmap for this assessment.")
        return
    rm = R.build_roadmap(actor, pick["id"])
    st.markdown(f"**{rm.label}**")
    if not rm.actions:
        st.info("No actions yet: select gaps to address on the Gaps and selection page.")
        return
    for phase, actions in rm.by_phase().items():
        st.subheader(f"Year {phase}")
        for a in actions:
            with st.container(border=True):
                st.markdown(f"**{a.action_id}** {a.title}")
                st.caption(f"Addresses: {', '.join(a.gap_codes)} · Owner: {a.owner_type}"
                           + (" (named in evidence)" if a.owner_named_in_evidence else
                              " (institution type)"))
                if a.depends_on:
                    st.caption("Depends on: " + ", ".join(a.depends_on))
                if a.dependencies_outside_roadmap:
                    st.caption("Also depends on (not in this roadmap): "
                               + ", ".join(a.dependencies_outside_roadmap))
                if a.order_or_notification_may_be_required:
                    st.info("An order or notification may be required. Relevant authority: "
                            f"{a.relevant_authority_type}. The toolkit does not draft order text.")
                st.dataframe([{"KPI": k.kpi_id, "Definition": k.definition,
                               "Baseline": k.baseline_text or k.baseline_note,
                               "Target": "For the State to set"} for k in a.kpis],
                             hide_index=True, width="stretch")
    if rm.not_selected:
        st.caption("Gaps not selected (no actions): " + ", ".join(rm.not_selected))
