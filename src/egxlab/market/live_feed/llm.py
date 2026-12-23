"""Qualitative-only Gemini 4 Hydrogen router via Interactions API v1 (httpx).

Strict invariant: NO stock price, dividend amount, yield, ratio, or date may ever be parsed,
computed, rounded, or emitted by LLM schemas here. All numbers come solely from ``refinery``.
"""
from __future__ import annotations

import base64
from dataclasses import dataclass
import json
import logging
import os
from pathlib import Path
import re
import time
from types import SimpleNamespace
from typing import Any, Literal

import httpx
from pydantic import BaseModel, Field

log = logging.getLogger(__name__)

MODEL_NAME = "gemini-4-hydrogen"
FALLBACK_MODEL_NAME = "gemini-3.5-flash-lite"             # must exist on the v1 API below
INTERACTIONS_URL = "https://generativelanguage.googleapis.com/v1/interactions"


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


def _extract_interaction_text(data: dict[str, Any]) -> str:
    if isinstance(data.get("output_text"), str) and data["output_text"].strip():
        return data["output_text"].strip()
    outputs = data.get("outputs")
    if isinstance(outputs, list):
        for out in reversed(outputs):
            if isinstance(out, dict) and isinstance(out.get("text"), str) and out["text"].strip():
                return out["text"].strip()
    steps = data.get("steps")
    if isinstance(steps, list):
        for step in reversed(steps):
            if not isinstance(step, dict):
                continue
            for item in step.get("content") or []:
                if isinstance(item, dict) and isinstance(item.get("text"), str) and item["text"].strip():
                    return item["text"].strip()
    return ""


_primary_down_until = [0.0]


class _HttpxInteractionsNamespace:
    def __init__(self, api_key: str, *, timeout: float = 45.0) -> None:
        self._api_key = api_key
        self._timeout = timeout

    def create(
        self,
        *,
        model: str,
        input: Any,
        system_instruction: str | None = None,
        generation_config: dict[str, Any] | None = None,
        response_format: Any = None,
        store: bool = False,
        timeout: float | None = None,
        **extra: Any,
    ) -> SimpleNamespace:
        req_timeout = float(timeout) if timeout is not None else self._timeout
        base_payload: dict[str, Any] = {
            "model": model or MODEL_NAME,
            "input": input,
            "store": store,
        }
        if system_instruction:
            base_payload["system_instruction"] = system_instruction
        if isinstance(generation_config, dict) and generation_config:
            base_payload["generation_config"] = generation_config
        if isinstance(response_format, dict):
            base_payload["response_format"] = response_format

        headers = {"x-goog-api-key": self._api_key, "Content-Type": "application/json"}
        candidates = [base_payload["model"]]
        if FALLBACK_MODEL_NAME not in candidates:
            candidates.append(FALLBACK_MODEL_NAME)
        if time.monotonic() < _primary_down_until[0]:
            candidates = [FALLBACK_MODEL_NAME, base_payload["model"]]

        last_exc: Exception | None = None
        for idx, cand in enumerate(candidates):
            payload = {**base_payload, "model": cand}
            try:
                with httpx.Client(timeout=req_timeout) as http:
                    resp = http.post(INTERACTIONS_URL, json=payload, headers=headers)
            except httpx.TimeoutException as exc:
                last_exc = exc
                continue
            if resp.status_code == 200:
                if idx and cand == FALLBACK_MODEL_NAME:     # an overloaded model takes up to 45 s to say so: skip it for a while
                    _primary_down_until[0] = time.monotonic() + 1800
                data = resp.json()
                txt = _extract_interaction_text(data)
                return SimpleNamespace(
                    output_text=txt,
                    outputs=[SimpleNamespace(type="text", text=txt)] if txt else [],
                    raw=data,
                )
            last_exc = RuntimeError(f"HTTP {resp.status_code}: {resp.text[:220]}")
            if resp.status_code in (400, 404, 429, 500, 502, 503, 504) and idx + 1 < len(candidates):
                continue
            raise last_exc
        assert last_exc is not None
        raise last_exc


class _HttpxInteractionsClient:
    def __init__(self, api_key: str) -> None:
        self.interactions = _HttpxInteractionsNamespace(api_key)


def _resolve_api_key() -> str:
    direct = (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "").strip()
    if direct:
        return direct
    try:
        from egxlab.agents.hydrogen import _resolve_api_key as _h_key

        val, _ = _h_key()
        return (val or "").strip()
    except Exception:
        return ""


def load_local_env(root: Path | None = None) -> None:
    """Minimal stdlib .env reader preserving already-set process environment variables."""
    candidates = (
        [(root / ".env")]
        if root is not None
        else [
            Path(__file__).resolve().parents[4] / ".env",
            Path(__file__).resolve().parents[4] / "aer" / ".env",
        ]
    )
    for env_file in candidates:
        if not env_file.is_file():
            continue
        try:
            text = env_file.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            log.warning("%s is not UTF-8 text and was ignored.", env_file)
            continue
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and val and key not in os.environ:
                os.environ[key] = val


def is_configured() -> bool:
    """Return True when GEMINI_API_KEY, GOOGLE_API_KEY, or DPAPI SecretStore key is configured."""
    load_local_env()
    return bool(_resolve_api_key())


def _build_client(client: Any | None = None) -> Any | None:
    if client is not None:
        return client
    load_local_env()
    api_key = _resolve_api_key()
    if not api_key:
        return None
    return _HttpxInteractionsClient(api_key)


def _without_figures(text: str) -> str:
    """Model text is stored as commentary only: any sentence with a digit in it is dropped, whatever the prompt asked for."""
    kept = [s for s in re.split(r"(?<=[.!?؟])\s+", text.strip()) if s and not re.search(r"\d", s)]
    return " ".join(kept)[:600] or "No qualitative summary (the model's text contained figures)."


def _normalize_ticker(raw: str | None, known_tickers: set[str]) -> str | None:
    if not raw:
        return None
    cleaned = raw.strip().upper().replace("EGX:", "").removesuffix(".CA").removesuffix(".EGX")
    if known_tickers and cleaned not in known_tickers:
        return None
    return cleaned or None


def _call_with_retry(fn: Any, *, label: str) -> tuple[Any, bool]:
    """Execute one Interactions API call with at most one fast transient retry."""
    stop_batch = False
    for attempt in range(2):
        try:
            return fn(), False
        except httpx.TimeoutException as exc:       # every model was already tried and took its full time
            log.warning("Hydrogen %s timed out (%s)", label, type(exc).__name__)
            return None, True
        except Exception as exc:  # noqa: BLE001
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


def _read_output_text(interaction: Any) -> str | None:
    out_text = getattr(interaction, "output_text", None)
    if isinstance(out_text, str) and out_text.strip():
        return out_text.strip()
    outputs = getattr(interaction, "outputs", None)
    if outputs:
        for out in reversed(outputs):
            t = getattr(out, "text", None)
            if isinstance(t, str) and t.strip():
                return t.strip()
    return None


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
        raw_out = _read_output_text(interaction) if interaction is not None else None
        if not raw_out:
            if stop_batch:
                log.warning("Hydrogen upstream 429/503 limit reached; failing fast on remaining news chunks.")
                break
            continue
        try:
            parsed = NewsBatchClassification.model_validate_json(raw_out)
        except Exception as exc:  # noqa: BLE001
            log.warning("Hydrogen news chunk %d schema parse failed: %s", start // step + 1, exc)
            continue
        for item in parsed.items:
            item.canonical_ticker = _normalize_ticker(item.canonical_ticker, known_tickers)
            item.takeaway = _without_figures(item.takeaway)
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
    raw_out = _read_output_text(interaction) if interaction is not None else None
    if not raw_out:
        return None
    try:
        summary = DisclosureQualitativeSummary.model_validate_json(raw_out)
    except Exception as exc:  # noqa: BLE001
        log.warning("Hydrogen PDF disclosure schema parse failed: %s", exc)
        return None
    summary.canonical_ticker = _normalize_ticker(summary.canonical_ticker, known_tickers)
    if summary.qualitative_notes:
        summary.qualitative_notes = _without_figures(summary.qualitative_notes)
    return summary


__all__ = [
    "MODEL_NAME",
    "NewsItemClassification",
    "NewsBatchClassification",
    "DisclosureQualitativeSummary",
    "NewsPromptInput",
    "load_local_env",
    "is_configured",
    "_build_client",
    "_normalize_ticker",
    "_call_with_retry",
    "classify_news_batch",
    "summarize_disclosure_pdf",
]
