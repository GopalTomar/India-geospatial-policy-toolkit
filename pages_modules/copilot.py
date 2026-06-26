"""Framework Q&A Assistant / Policy Copilot: grounded RAG over framework + your PDFs."""
import os

import streamlit as st

import config
from core import rag, llm, pdf_ingest, toolkit


def render():
    toolkit.tool_intro(
        "Framework Q&A Assistant (Policy Copilot)",
        "Ask questions answered strictly from your framework documents. Every answer "
        "lists its source excerpts; if the framework has no answer, it says so.",
        "A question (and optionally an uploaded framework / National Geospatial Policy PDF).",
        "A grounded answer with cited sources — never invented facts.")

    _knowledge_panel()
    mode = "AI synthesis (Groq)" if llm.available() else "Grounded excerpts (no AI key)"
    st.caption(f"Answer mode: {mode}")

    st.session_state.setdefault("copilot_history", [])
    for q, a in st.session_state["copilot_history"]:
        with st.chat_message("user"):
            st.write(q)
        with st.chat_message("assistant"):
            st.write(a["answer"])
            _sources(a["sources"])

    q = st.chat_input("Ask about the framework…")
    if q:
        with st.chat_message("user"):
            st.write(q)
        res = rag.answer(q)
        with st.chat_message("assistant"):
            st.write(res["answer"])
            _sources(res["sources"])
        st.session_state["copilot_history"].append((q, res))


def _knowledge_panel():
    stats = rag.index_stats()
    status = pdf_ingest.status()
    with st.expander(f"📚 Knowledge base — {stats['total_chunks']} chunks "
                     f"({status['count']} document(s) + framework text)"):
        if not status["pypdf_available"]:
            st.warning("`pypdf` not installed — PDF text can't be extracted "
                       "(`pip install pypdf`). TXT/MD still work.")
        if status["documents"]:
            st.write("**Indexed documents:** " + ", ".join(status["documents"]))
        else:
            st.info("No source documents yet. Upload your framework / National "
                    "Geospatial Policy PDF below, or drop files into `data/framework/`. "
                    "The structured framework content is always indexed.")
        uploaded = st.file_uploader("Add a framework document (PDF / TXT / MD)",
                                    type=["pdf", "txt", "md"], accept_multiple_files=True)
        if uploaded:
            os.makedirs(config.FRAMEWORK_DIR, exist_ok=True)
            saved = []
            for uf in uploaded:
                with open(os.path.join(config.FRAMEWORK_DIR, uf.name), "wb") as f:
                    f.write(uf.getbuffer())
                saved.append(uf.name)
            rag.rebuild()
            st.success(f"Saved & indexed: {', '.join(saved)}")
            st.rerun()
        if st.button("Rebuild index"):
            rag.rebuild()
            st.success("Index will rebuild on the next query.")


def _sources(sources):
    if not sources:
        return
    with st.expander("Sources"):
        for s in sources:
            st.markdown(f"- **{s['section']}** (relevance {s['score']:.2f}): {s['text']}")
