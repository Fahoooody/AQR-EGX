"""Qualitative-only Gemini 4 Hydrogen router via official google-genai Interactions API.

Strict invariant: NO stock price, dividend amount, yield, ratio, or date may ever be parsed,
computed, rounded, or emitted by LLM schemas here. All numbers come solely from pipeline/refinery.py.
"""
from __future__ import annotations

import base64
from dataclasses import dataclass
import json
import logging
import os
from pathlib import Path
import time
from typing import Any, Literal

from google import genai
from google.genai import types
from pydantic import BaseModel, Field

log = logging.getLogger(__name__)

MODEL_NAME = "gemini-4-hydrogen"


class NewsItemClassification(BaseModel):
    article_hash: str = Field(description="Exact SHA-256 article_hash echoed back from the input item.")
    canonical_ticker: str | None = Field(
        default=None,
        description="Canonical EGX ticker (e.g. COMI, TMGH) or null if the story is macro/market-wide.",
    )
    sentiment: Literal["Bullish", "Bearish", "Neutral"] = Field(
        description="Qualitative sentiment classification for equity investors."
    )
    is_material: bool = Field(
        description="True if earnings, dividends, M&A, regulatory action, capital increase, or contract win."
    )
    takeaway: str = Field(
        description="Concise 2-sentence qualitative investor takeaway explaining the catalyst without calculating numbers."
    )


class NewsBatchClassification(BaseModel):
    items: list[NewsItemClassification]


class DisclosureQualitativeSummary(BaseModel):
    canonical_ticker: str | None = Field(
        default=None,
        description="Canonical EGX ticker identified from the disclosure header or null if unclear.",
    )
    company_name: str | None = Field(default=None, description="Issuer company name from the disclosure.")
    event_category: Literal["Distribution", "Record", "DividendNotice", "Earnings", "Governance", "Other"]
    is_material: bool
    qualitative_notes: str = Field(
        description="Concise 1-2 sentence qualitative summary of the filing. Never include computed yields or prices."
    )


@dataclass(frozen=True)
class NewsPromptInput:
    article_hash: str
    source: str
    headline: str
    body_text: str


def load_local_env(root: Path | None = None) -> None:
    """Minimal stdlib .env reader preserving already-set process environment variables."""
    env_file = (root or Path(__file__).resolve().parents[1]) / ".env"
    if not env_file.is_file():
        return
    for raw_line in env_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and val and key not in os.environ:
            os.environ[key] = val


def is_configured() -> bool:
    """Return True when GEMINI_API_KEY or GOOGLE_API_KEY is available after loading .env."""
    load_local_env()
    return bool((os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "").strip())


def _build_client(client: Any | None = None) -> Any | None:
    if client is not None:
        return client
    load_local_env()
    api_key = (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "").strip()
    if not api_key:
        return None
    gc = genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(
            timeout=30_000,
            retry_options=types.HttpRetryOptions(attempts=1),
        ),
    )
    try:
        from google.genai._gaos.utils.retries import RetryConfig  # type: ignore[import-untyped]

        gc.interactions.sdk_configuration.retry_config = RetryConfig("none", None, False)
    except Exception:  # noqa: BLE001
        pass
    return gc


def _normalize_ticker(raw: str | None, known_tickers: set[str]) -> str | None:
    if not raw:
        return None
    cleaned = raw.strip().upper().replace("EGX:", "").removesuffix(".CA").removesuffix(".EGX")
    if known_tickers and cleaned not in known_tickers:
        return None
    return cleaned or None


def _call_with_retry(fn: Any, *, label: str) -> tuple[Any, bool]:
    """Execute one Interactions API call with at most one fast transient retry.

    Returns ``(response, should_stop_batch)`` so callers fail fast when upstream
    capacity (503) or rate/quota limits (429) are hit instead of hammering remaining chunks.
    """
    stop_batch = False
    for attempt in range(2):
        try:
            return fn(), False
        except Exception as exc:  # noqa: BLE001 - network/quota faults must degrade gracefully
            msg = str(exc).lower()
            is_503 = "503" in msg or "service_unavailable" in msg or "high demand" in msg
            is_429 = "429" in msg or "ratelimiterror" in msg or "rate limit" in msg or "quota" in msg
            is_daily_quota = "per day" in msg or "free tier" in msg
            is_transient = is_503 or (is_429 and not is_daily_quota) or any(
                tok in msg for tok in ("timeout", "timed out", "500", "502", "504", "connection", "internalservererror")
            )
            stop_batch = is_503 or is_429
            if attempt == 0 and is_transient:
                log.warning("Hydrogen %s transient error (%s); retrying once in 1.5s...", label, type(exc).__name__)
                time.sleep(1.5)
                continue
            log.warning("Hydrogen %s failed (%s: %s)", label, type(exc).__name__, str(exc)[:180])
            return None, stop_batch
    return None, stop_batch


def classify_news_batch(
    items: list[NewsPromptInput],
    known_tickers: set[str],
    *,
    client: Any | None = None,
    batch_size: int = 10,
) -> dict[str, NewsItemClassification]:
    """Classify new EGX news items in chunked Interactions API calls (thinking_level=low)."""
    if not items:
        return {}
    gc = _build_client(client)
    if gc is None:
        log.info("GEMINI_API_KEY not configured; storing %d news item(s) with offline neutral defaults.", len(items))
        return {}

    tickers_csv = ", ".join(sorted(known_tickers))
    system_instruction = (
        "You are AER Hydrogen, a qualitative EGX equities analyst. "
        "Classify each news item's sentiment, materiality, canonical EGX ticker, and a crisp 2-sentence qualitative takeaway. "
        "STRICT RULE: Never compute, estimate, round, or emit stock prices, dividend amounts, yields, or dates."
    )
    schema = NewsBatchClassification.model_json_schema()
    step = max(1, batch_size)
    out: dict[str, NewsItemClassification] = {}

    for start in range(0, len(items), step):
        chunk = items[start : start + step]
        payload = [
            {
                "article_hash": it.article_hash,
                "source": it.source,
                "headline": it.headline,
                "body_excerpt": it.body_text[:1200],
            }
            for it in chunk
        ]
        prompt = (
            f"Known EGX tickers (use exact symbol or null): {tickers_csv}\n\n"
            f"News items JSON:\n{json.dumps(payload, ensure_ascii=False)}"
        )

        interaction, stop_batch = _call_with_retry(
            lambda p=prompt: gc.interactions.create(
                model=MODEL_NAME,
                input=p,
                system_instruction=system_instruction,
                generation_config={"temperature": 0.0, "thinking_level": "low"},
                response_format={
                    "type": "text",
                    "mime_type": "application/json",
                    "schema": schema,
                },
                store=False,
                timeout=60.0,
            ),
            label=f"news chunk {start // step + 1}",
        )
        if interaction is None or not getattr(interaction, "output_text", None):
            if stop_batch:
                log.warning("Hydrogen upstream 429/503 limit reached; failing fast on remaining news chunks.")
                break
            continue
        try:
            parsed = NewsBatchClassification.model_validate_json(interaction.output_text)
        except Exception as exc:  # noqa: BLE001
            log.warning("Hydrogen news chunk %d schema parse failed: %s", start // step + 1, exc)
            continue
        for item in parsed.items:
            item.canonical_ticker = _normalize_ticker(item.canonical_ticker, known_tickers)
            out[item.article_hash] = item

    return out


def summarize_disclosure_pdf(
    pdf_bytes: bytes,
    known_tickers: set[str],
    *,
    client: Any | None = None,
) -> DisclosureQualitativeSummary | None:
    """Read an Arabic/English EGX disclosure PDF natively via Gemini 4 Hydrogen (thinking_level=medium)."""
    if not pdf_bytes:
        return None
    gc = _build_client(client)
    if gc is None:
        log.info("GEMINI_API_KEY not configured; skipping LLM summary for disclosure PDF.")
        return None

    b64_pdf = base64.b64encode(pdf_bytes).decode("utf-8")
    tickers_csv = ", ".join(sorted(known_tickers))
    system_instruction = (
        "You are AER Hydrogen inspecting an official Egyptian Exchange (EGX) disclosure PDF (Arabic or English). "
        "Return only qualitative metadata: canonical_ticker, company_name, event_category, is_material, and 1-2 sentence qualitative_notes. "
        "STRICT RULE: Never output numerical payout calculations, yields, prices, or dates — numbers are parsed separately."
    )
    interaction, _is_503 = _call_with_retry(
        lambda: gc.interactions.create(
            model=MODEL_NAME,
            input=[
                {"type": "document", "data": b64_pdf, "mime_type": "application/pdf"},
                {
                    "type": "text",
                    "text": (
                        f"Identify the EGX issuer ticker (from known list if applicable: {tickers_csv}) "
                        "and provide concise qualitative context."
                    ),
                },
            ],
            system_instruction=system_instruction,
            generation_config={"temperature": 0.0, "thinking_level": "medium"},
            response_format={
                "type": "text",
                "mime_type": "application/json",
                "schema": DisclosureQualitativeSummary.model_json_schema(),
            },
            store=False,
            timeout=60.0,
        ),
        label="PDF disclosure summary",
    )
    if interaction is None or not getattr(interaction, "output_text", None):
        return None
    try:
        summary = DisclosureQualitativeSummary.model_validate_json(interaction.output_text)
    except Exception as exc:  # noqa: BLE001
        log.warning("Hydrogen PDF disclosure schema parse failed: %s", exc)
        return None
    summary.canonical_ticker = _normalize_ticker(summary.canonical_ticker, known_tickers)
    return summary
