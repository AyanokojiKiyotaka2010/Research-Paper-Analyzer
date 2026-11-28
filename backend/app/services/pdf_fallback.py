"""
PyMuPDF fallback (Stage 2.2) — used only when GROBID is unreachable.
Produces plain text, not structured TEI, so downstream structural
decomposition has less to work with, but ingestion doesn't hard-fail
just because the GROBID container isn't running.
"""
import pymupdf  # PyMuPDF (the old `import fitz` name is deprecated)


def extract_raw_text(pdf_path: str) -> str:
    text_parts = []
    with pymupdf.open(pdf_path) as doc:
        for page in doc:
            text_parts.append(page.get_text())
    return "\n\n".join(text_parts)
