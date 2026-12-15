"""
Ingest framework source PDFs (and .txt/.md) from config.FRAMEWORK_DIR into
retrieval chunks for the Copilot RAG.

PDF text extraction uses pypdf if available; if it is not installed, PDFs are
skipped gracefully (the structured framework_content corpus still works).
"""
import glob
import hashlib
import os

import config

_SUPPORTED = (".pdf", ".txt", ".md")


def list_documents():
    """Return absolute paths of indexable documents in the framework dir."""
    if not os.path.isdir(config.FRAMEWORK_DIR):
        return []
    out = []
    for ext in _SUPPORTED:
        out.extend(glob.glob(os.path.join(config.FRAMEWORK_DIR, f"*{ext}")))
    # The folder's own instructions are not framework content.
    out = [p for p in out if os.path.basename(p).lower() != "readme.md"]
    return sorted(out)


def corpus_signature():
    """A hash of (path, size, mtime) for all docs — changes when files change."""
    parts = []
    for p in list_documents():
        try:
            stt = os.stat(p)
            parts.append(f"{p}:{stt.st_size}:{int(stt.st_mtime)}")
        except OSError:
            continue
    return hashlib.md5("|".join(parts).encode(), usedforsecurity=False).hexdigest()


def pypdf_available():
    try:
        import pypdf  # noqa: F401
        return True
    except ImportError:
        return False


def _read_text(path):
    ext = os.path.splitext(path)[1].lower()
    if ext in (".txt", ".md"):
        try:
            with open(path, encoding="utf-8", errors="ignore") as f:
                return [(0, f.read())]
        except OSError:
            return []
    if ext == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError:
            return []
        try:
            reader = PdfReader(path)
            return [(i, (pg.extract_text() or "")) for i, pg in enumerate(reader.pages, 1)]
        except Exception:  # noqa: BLE001 — a damaged PDF is skipped, not fatal
            return []
    return []


def _chunk(text, size, overlap):
    text = " ".join(text.split())  # normalise whitespace
    if not text:
        return []
    chunks, start = [], 0
    while start < len(text):
        end = min(start + size, len(text))
        chunks.append(text[start:end])
        if end == len(text):
            break
        start = end - overlap
    return chunks


def extract_chunks():
    """
    Return list of (section_label, text) chunks from all framework documents.
    section_label looks like 'Framework PDF — myfile.pdf p.3 (chunk 1)'.
    """
    chunks = []
    for path in list_documents():
        fname = os.path.basename(path)
        for page_no, page_text in _read_text(path):
            for ci, ch in enumerate(_chunk(page_text, config.PDF_CHUNK_CHARS,
                                           config.PDF_CHUNK_OVERLAP), 1):
                page_part = f" p.{page_no}" if page_no else ""
                label = f"Framework doc — {fname}{page_part} (chunk {ci})"
                chunks.append((label, ch))
    return chunks


def status():
    docs = list_documents()
    return {
        "documents": [os.path.basename(p) for p in docs],
        "count": len(docs),
        "pypdf_available": pypdf_available(),
        "chunks": len(extract_chunks()) if docs else 0,
    }
