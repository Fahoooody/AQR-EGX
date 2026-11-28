"""Arabic/English PDF text & OCR engine benchmark harness.

Probes available local engines (``pymupdf`` plus optional ``docling``, ``paddleocr``,
``ocrmypdf``, and ``bidi``) without installing packages at runtime, benchmarks wall time
and text extraction coverage on PDF bytes, and normalizes Eastern Arabic numerals.
"""
from __future__ import annotations

from datetime import datetime
import importlib
import importlib.util
import time
from typing import Any, Sequence

from egxlab import contracts as C
from egxlab.extract.pdf import extract_pdf

EASTERN_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩٫٬", "0123456789.,")


def normalize_arabic_numerals(text: str) -> str:
    """Convert Eastern Arabic numerals and decimal/thousands marks to Western ASCII."""
    return (text or "").translate(EASTERN_ARABIC_DIGITS)


def probe_available_engines() -> dict[str, dict[str, Any]]:
    """Inspect whether local PDF/OCR/bidi packages are installed in the active Python."""
    specs = (
        ("pymupdf", "pymupdf"),
        ("docling", "docling"),
        ("paddleocr", "paddleocr"),
        ("ocrmypdf", "ocrmypdf"),
        ("bidi", "bidi"),
    )
    out: dict[str, dict[str, Any]] = {}
    for label, mod_name in specs:
        if importlib.util.find_spec(mod_name) is None:
            out[label] = {"status": "NOT_INSTALLED", "version": None}
            continue
        try:
            mod = importlib.import_module(mod_name)
        except (ImportError, OSError):
            out[label] = {"status": "LOAD_FAILED", "version": None}
            continue
        version = getattr(mod, "__version__", None) or getattr(mod, "VersionBind", None)
        out[label] = {"status": "INSTALLED", "version": str(version) if version is not None else "unknown"}
    return out


def benchmark_pdf_bytes(
    raw: bytes,
    *,
    expected_terms: Sequence[str] = (),
    fetched_at: datetime,
    origin: C.Origin = C.Origin.REAL,
    source_id: str = "pdf-benchmark",
    source_identity: str = "benchmark",
) -> dict[str, Any]:
    """Benchmark available PDF text/OCR engines against one PDF byte payload."""
    if fetched_at.tzinfo is None:
        raise ValueError("fetched_at must be timezone-aware")

    availability = probe_available_engines()
    engines: dict[str, dict[str, Any]] = {}

    t0 = time.perf_counter()
    doc = extract_pdf(
        raw,
        origin=origin,
        source_id=source_id,
        source_identity=source_identity,
        fetched_at=fetched_at,
        retention_basis="benchmark_only",
    )
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 3)
    normalized = normalize_arabic_numerals(doc.text)
    terms = [term for term in expected_terms if term]
    matched_terms = [term for term in terms if term in doc.text or term in normalized]
    engines["pymupdf"] = {
        "status": "OK",
        "elapsed_ms": elapsed_ms,
        "page_count": doc.meta.get("page_count"),
        "char_count": len(doc.text),
        "language": doc.language,
        "flags": list(doc.meta.get("flags", [])),
        "matched_terms": matched_terms,
        "term_hit_rate": (len(matched_terms) / len(terms)) if terms else None,
        "raw_sha256": doc.observation.content_hash,
    }

    for optional_name in ("docling", "paddleocr", "ocrmypdf"):
        info = availability[optional_name]
        if info["status"] != "INSTALLED":
            engines[optional_name] = {"status": "NOT_INSTALLED", "version": None}
        else:
            engines[optional_name] = {
                "status": "INSTALLED_READY_FOR_TRIAL",
                "version": info["version"],
            }

    return {
        "raw_bytes": len(raw),
        "availability": availability,
        "engines": engines,
        "admits_financial_figures": False,
    }


__all__ = [
    "EASTERN_ARABIC_DIGITS",
    "benchmark_pdf_bytes",
    "normalize_arabic_numerals",
    "probe_available_engines",
]
