"""Policy Drafting Tool: assemble an 11-section model policy (no invented facts)."""
import streamlit as st

from core import data_loader, db, llm, toolkit
from services import policy_builder, roadmap as roadmap_svc


def render():
    toolkit.tool_intro(
        "Policy Drafting Tool",
        "Assemble a structured 11-section draft State Geospatial Policy from the "
        "framework. It never invents budgets, dates, departments or state-specific "
        "claims — unknown specifics are written as general enabling language.",
        "State/UT, readiness tier (auto-used if assessed) and framework-derived priorities.",
        "An editable, section-by-section draft policy you can export.",
        step="draft")

    if not llm.available():
        st.caption("No API key set — sections are assembled from the framework template "
                   "and clearly labelled (no AI synthesis). Add your own Groq key in the "
                   "sidebar under “AI settings” to enable AI-assisted drafting.")

    name = toolkit.require_state()
    if not name:
        return
    code = data_loader.get_state(name)["state_code"]

    a = db.latest_assessment(code)
    rm = st.session_state.get("last_roadmap")
    _comp = st.session_state.get("last_compliance")
    _comp = _comp if (_comp or {}).get("state") == name else None
    tier_rm = rm if (rm and rm.get("state") == name) else \
        (roadmap_svc.build_roadmap(a["tier"], a, _comp) if a else None)
    if a:
        st.info(f"Using assessed tier '{a['tier']}' to shape the roadmap section.")

    if st.button("Generate draft policy", type="primary"):
        with st.spinner("Assembling policy…"):
            policy = policy_builder.build_policy(name, tier_rm)
        st.session_state["last_policy"] = policy
        st.rerun()

    policy = st.session_state.get("last_policy")
    if policy and policy["state_name"] == name:
        st.success(f"Draft ready — {len(policy['sections'])} sections.")
        for i, sec in enumerate(policy["sections"], 1):
            with st.expander(f"{i}. {sec['title']}"
                             + ("  · AI" if sec["ai_generated"] else "  · template")):
                st.write(sec["body"])
        st.divider()
        toolkit.next_action(
            "Check the draft against the framework's legal components.",
            "legal_compliance", "Go to Legal Compliance Checker")