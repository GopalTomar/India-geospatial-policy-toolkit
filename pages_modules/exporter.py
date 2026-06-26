"""Policy Package Exporter — bundle the complete toolkit package (MD / DOCX / PDF)."""
import streamlit as st

from core import toolkit
from services import package as package_svc
from exporters import markdown_exporter, docx_exporter, pdf_exporter


def render():
    toolkit.tool_intro(
        "Policy Package Exporter",
        "Assemble and download the complete policy toolkit package: context summary, "
        "readiness, gap analysis, policy draft, compliance review, implementation "
        "roadmap, best-practice references and a next-step checklist.",
        "Whatever you have completed so far for the working State/UT.",
        "A single package as Markdown, and as DOCX / PDF if those libraries are installed.")

    name = toolkit.require_state()
    if not name:
        return

    st.caption("⚠ Readiness and compliance figures in this package are **self-assessed**, "
               "not an independent audit. The exported document states this explicitly.")

    if st.button("Assemble policy package", type="primary"):
        pkg = package_svc.build_package(name)
        st.session_state["last_package"] = pkg
        st.rerun()

    pkg = st.session_state.get("last_package")
    if not pkg or pkg.get("state_name") != name:
        st.info("Click **Assemble policy package** to build the package for this State/UT.")
        return

    # Completion overview.
    st.subheader("Package contents")
    for label, done in pkg["checklist"]:
        st.markdown(f"{'✅' if done else '⬜'} {label}")
    if not pkg["complete"]:
        st.warning("Some sections are not completed yet — they are exported as "
                   "'not completed' rather than fabricated. You can still export now or "
                   "finish the remaining steps first.")
        for s in pkg["next_steps"]:
            st.markdown(f"- {s}")

    stem = name.replace(" ", "_")
    md = markdown_exporter.package_to_markdown(pkg)
    st.download_button("⬇️ Download package (Markdown)", md,
                       file_name=f"{stem}_policy_toolkit_package.md",
                       mime="text/markdown", type="primary")

    docx_bytes = docx_exporter.package_to_docx(pkg)
    if docx_bytes:
        st.download_button("⬇️ Download package (Word .docx)", docx_bytes,
                           file_name=f"{stem}_policy_toolkit_package.docx",
                           mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    else:
        st.caption("DOCX export needs python-docx (`pip install python-docx`).")

    pdf_bytes = pdf_exporter.package_to_pdf(pkg)
    if pdf_bytes:
        st.download_button("⬇️ Download package (PDF)", pdf_bytes,
                           file_name=f"{stem}_policy_toolkit_package.pdf",
                           mime="application/pdf")
    else:
        st.caption("PDF export needs reportlab (`pip install reportlab`).")

    with st.expander("Preview (Markdown)"):
        st.markdown(md)

    toolkit.mark_done("export", name)
    st.divider()
    if pkg["complete"]:
        st.success("Complete package exported. You can revisit any tool to refine and "
                   "re-export.")
    toolkit.next_action("Benchmark this State/UT against other assessed States/UTs.",
                        "comparison", "Go to State Benchmarking Tool")
