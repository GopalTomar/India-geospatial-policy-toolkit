"""Policy Copilot: questions answered only from the framework, with cited passages."""
import streamlit as st

from core import pdf_ingest, rag, toolkit
from services import copilot, llm
from ui import context
from ui.format import md


def render():
    actor = context.actor()
    toolkit.tool_intro(
        "Policy Copilot",
        "Ask questions answered strictly from the framework material. Every answer lists "
        "the passages it used; if the framework has no answer, it says so.",
        "A question about the framework.",
        "An answer citing framework passages — never invented facts.")
    _knowledge_panel()
    mode = "AI answers from cited passages (Groq)" if llm.enabled() else \
        "Framework excerpts (AI is switched off)"
    st.caption(f"Answer mode: {mode}")

    st.session_state.setdefault("copilot_history", [])
    for q, a in st.session_state["copilot_history"]:
        _show(q, a)
    q = st.chat_input("Ask about the framework…")
    if q:
        res = copilot.ask(actor, q)
        _show(q, res)
        st.session_state["copilot_history"].append((q, res))


def _show(q, res):
    with st.chat_message("user"):
        st.write(q)
    with st.chat_message("assistant"):
        st.markdown(md(res["answer"]))
        if res.get("notice"):
            st.caption(res["notice"])
        _sources(res["sources"])


def _knowledge_panel():
    stats = rag.index_stats()
    status = pdf_ingest.status()
    with st.expander(f"Knowledge base — {stats['total_chunks']} passages "
                     f"({status['count']} document(s) + framework text)"):
        if status["documents"]:
            st.write("**Indexed documents:** " + ", ".join(status["documents"]))
        st.caption("Framework documents are added by the maintainers to the repository folder "
                   "data/framework/ (PDF, TXT or MD); the structured framework content is "
                   "always indexed. Documents are not uploaded here because the hosting disk "
                   "is not permanent.")


def _sources(sources):
    if not sources:
        return
    with st.expander("Passages used"):
        for s in sources:
            st.markdown(f"- **[P{s['id']}] {md(s['section'])}** (relevance {s['score']:.2f}): "
                        f"{md(s['text'])}")
