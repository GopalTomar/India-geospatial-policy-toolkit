"""Legal Compliance Checker tool: assess against the framework's legal components."""
import streamlit as st

from core import framework_content, toolkit
from services import compliance


def render():
    toolkit.tool_intro(
        "Legal Compliance Checker",
        "Self-assess a State/UT (or a drafted policy) against the framework's five "
        "legal/regulatory components, and see what is available from the framework "
        "versus what is missing.",
        "Which legal components are currently in place (checkboxes).",
        "A compliance score, a component-by-component checklist, and priority gaps.",
        step="compliance")

    name = toolkit.require_state()
    if not name:
        return

    st.caption("Each item is a framework legal component. Tick the ones already in place "
               "for this State/UT or its draft policy.")
    checks = {}
    with st.form("compliance"):
        for cname, desc in framework_content.LEGAL_COMPONENTS:
            checks[cname] = st.checkbox(f"{cname} — {desc}", value=False)
        go = st.form_submit_button("Evaluate compliance", type="primary")

    if go:
        res = compliance.evaluate(checks)
        res["state"] = name
        st.session_state["last_compliance"] = res
        st.rerun()

    res = st.session_state.get("last_compliance")
    if res and res.get("state") == name:
        st.metric("Compliance score", f"{res['score']}/100")
        st.write(res["summary"])
        for r in res["results"]:
            icon = "✅" if r["status"] == "In place" else "❌"
            st.markdown(f"{icon} **{r['component']}** — {r['status']} "
                        f"<span style='color:#777'>({'available from framework' if True else ''})</span>",
                        unsafe_allow_html=True)
        if res["gaps"]:
            st.warning("Priority gaps (not in place): " + ", ".join(res["gaps"]))
        st.caption("All five components are defined in the framework; 'Not in place' "
                   "marks what your State/UT still needs to establish.")
        st.divider()
        toolkit.next_action(
            "Fold these gaps into the gap analysis, then export the complete package.",
            "exporter", "Go to Policy Package Exporter")
