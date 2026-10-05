"""PDF text extraction by page (PyMuPDF) with page/char evidence spans. No OCR: scanned PDFs yield empty pages."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pymupdf

from egxlab import contracts as C
from egxlab.extract.common import ExtractedDocument, ExtractError, detect_language, lead_spans, make_observation

PARSER_VERSION = f"pdf/pymupdf-{pymupdf.VersionBind}/1"


def extract_pdf(source: bytes | str | Path, *, origin: C.Origin, source_id: str, source_identity: str, fetched_at: datetime,
                source_url: str | None = None, retention_basis: str = "unspecified") -> ExtractedDocument:
    raw = Path(source).read_bytes() if isinstance(source, (str, Path)) else bytes(source)
    try:
        doc = pymupdf.open(stream=raw, filetype="pdf")
    except Exception as e:  # pymupdf raises several error types for corrupt input
        raise ExtractError(f"cannot open PDF: {e}") from e
    with doc:
        pages = tuple(p.get_text("text").strip() for p in doc)
        md = dict(doc.metadata or {})
    spans = [s for i, p in enumerate(pages, 1) for s in lead_spans(p, page=i, n=1)]
    text = "\n\n".join(pages)
    title = (md.get("title") or "").strip() or next((s.text for s in spans), None)
    flags = []
    if not any(pages):
        flags.append("no_text_layer (scanned PDF? OCR not performed)")
    obs = make_observation(raw, kind="pdf", origin=origin, source_id=source_id, source_identity=source_identity, fetched_at=fetched_at,
                           parser_version=PARSER_VERSION, published_at=None, source_url=source_url, retention_basis=retention_basis,
                           notes="published_at unknown: PDF metadata dates are not treated as publication time" + (f"; {flags[0]}" if flags else ""),
                           evidence_span=spans[0].ref() if spans else None)
    meta = {"page_count": len(pages), "pdf_metadata": {k: v for k, v in md.items() if v}, "flags": flags}
    return ExtractedDocument(obs, title, text, detect_language(text), tuple(spans), pages, meta)
