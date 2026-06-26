"""
Grounded retrieval over the framework knowledge base.

Knowledge base = structured framework_content + any documents you drop into
data/framework/ (PDF/TXT/MD). The index rebuilds automatically when those files
change (the corpus signature is part of the cache key).

Retrieval is offline TF-IDF (scikit-learn) so the app runs with no model download.
It is GROUNDED: if nothing clears the relevance floor, the answer is the literal
'Data not available in the framework.'
"""
from core import framework_content, pdf_ingest

DATA_NOT_AVAILABLE = "Data not available in the framework."
_RELEVANCE_FLOOR = 0.05

# Module-level cache keyed on the framework-document signature.
_CACHE = {"sig": None, "corpus": None, "vec": None, "matrix": None}


def _build_corpus():
    """Structured framework chunks + framework document chunks."""
    corpus = list(framework_content.as_corpus())
    corpus.extend(pdf_ingest.extract_chunks())
    return corpus


def _ensure_index():
    sig = pdf_ingest.corpus_signature()
    if _CACHE["sig"] == sig and _CACHE["matrix"] is not None:
        return
    from sklearn.feature_extraction.text import TfidfVectorizer
    corpus = _build_corpus()
    texts = [f"{s}. {t}" for s, t in corpus]
    vec = TfidfVectorizer(stop_words="english")
    matrix = vec.fit_transform(texts)
    _CACHE.update(sig=sig, corpus=corpus, vec=vec, matrix=matrix)


def rebuild():
    """Force the index to rebuild on the next query (call after uploading a PDF)."""
    _CACHE.update(sig=None, corpus=None, vec=None, matrix=None)


def index_stats():
    _ensure_index()
    pdf_chunks = sum(1 for s, _ in _CACHE["corpus"] if s.startswith("Framework doc"))
    return {"total_chunks": len(_CACHE["corpus"]),
            "framework_text_chunks": len(_CACHE["corpus"]) - pdf_chunks,
            "document_chunks": pdf_chunks}


def retrieve(query, k=4):
    import numpy as np
    from sklearn.metrics.pairwise import cosine_similarity

    _ensure_index()
    qv = _CACHE["vec"].transform([query])
    sims = cosine_similarity(qv, _CACHE["matrix"]).ravel()
    order = np.argsort(sims)[::-1][:k]
    hits = []
    for i in order:
        if sims[i] >= _RELEVANCE_FLOOR:
            section, text = _CACHE["corpus"][i]
            snippet = text if len(text) <= 600 else text[:600] + "…"
            hits.append({"section": section, "text": snippet, "score": float(sims[i])})
    return hits


def answer(query):
    """Grounded answer dict: always lists the source excerpts it used."""
    hits = retrieve(query)
    if not hits:
        return {"grounded": False, "answer": DATA_NOT_AVAILABLE, "sources": []}

    from core import llm
    context = "\n\n".join(f"[{h['section']}] {h['text']}" for h in hits)
    synth = llm.synthesize_grounded(query, context)
    if synth is None:
        body = " ".join(h["text"] for h in hits[:2])
        synth = f"Based strictly on the framework material: {body}"
    return {"grounded": True, "answer": synth, "sources": hits}
