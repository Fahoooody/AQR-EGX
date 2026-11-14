"""Hardened offline structured news extraction (Next.js RSC flight & WordPress REST JSON).

Reads local bytes only (no network) and builds immutable ``ExtractedDocument`` records
preserving both source publication time (``observation.published_at``) and capture time
(``observation.fetched_at``).

Key invariants enforced by this module:
1. String/escape-aware JSON object decoding inside Next.js RSC flight scripts (closing
   braces inside string literals never truncate an object).
2. Key-order-independent object matching on decoded dicts rather than key-order regexes.
3. Explicit timezone offsets on source timestamps are preserved verbatim; ``Africa/Cairo``
   is applied only when a source timestamp is naive.
4. Item-level validation errors quarantine only the offending item rather than failing
   valid siblings in the same batch.
5. WordPress ``date_gmt`` timestamps with a trailing ``Z`` or explicit offset parse cleanly
   without constructing invalid ``Z+00:00`` strings.
6. Conflicting duplicate item IDs quarantine the conflicting identifier so neither payload
   is silently admitted, while canonically identical repeats are deduplicated cleanly.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from typing import Any
from zoneinfo import ZoneInfo

from egxlab import contracts as C
from egxlab.contracts import canonical_json, content_hash
from egxlab.extract.common import (
    CAIRO,
    ExtractedDocument,
    ExtractError,
    detect_language,
    end_of_day_cairo,
    lead_spans,
    make_observation,
)

PARSER_VERSION = "structured/stdlib-json/1"

_NEXT_PUSH_RE = re.compile(r"self\.__next_f\.push\(\[\s*1\s*,")
_ISIN_RE = re.compile(r"\bEG[A-Z0-9]{10}\b")
_LATIN_RE = re.compile(r"[A-Za-z]")
_ARABIC_SEQ_RE = re.compile(r"[؀-ۿ]{3}")


class _StripHTML(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() == "br":
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in ("p", "div", "li", "h1", "h2", "h3", "h4"):
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def _plain_html(text: str | None) -> str:
    if not text:
        return ""
    parser = _StripHTML()
    parser.feed(str(text))
    cleaned = "".join(parser.parts)
    lines = [" ".join(line.split()) for line in cleaned.splitlines()]
    return "\n".join(line for line in lines if line).strip()


@dataclass(frozen=True)
class QuarantinedItem:
    source_id: str
    record_key: str | None
    reason: str
    detail: str
    raw_fragment: str


@dataclass(frozen=True)
class StructuredBatchResult:
    accepted: tuple[ExtractedDocument, ...]
    quarantined: tuple[QuarantinedItem, ...]
    exact_duplicates_dropped: int = 0


def _read_bytes(source: bytes | str | Path) -> bytes:
    raw = Path(source).read_bytes() if isinstance(source, (str, Path)) else bytes(source)
    if not raw.strip():
        raise ExtractError("empty structured input")
    return raw


def _require_aware_fetched_at(fetched_at: datetime) -> None:
    if fetched_at.tzinfo is None:
        raise ValueError("fetched_at must be timezone-aware")


def _parse_int_id(val: Any) -> int | None:
    if isinstance(val, bool):
        return None
    if isinstance(val, int):
        return val
    if isinstance(val, str):
        s = val.strip()
        if s.isascii() and s.isdigit():
            return int(s)
    return None


def _parse_timestamp(value: Any, *, naive_tz: timezone | ZoneInfo, source_label: str) -> tuple[datetime, str]:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("missing timestamp")
    raw = value.strip()
    normalized = raw[:-1] + "+00:00" if raw[-1] in ("Z", "z") else raw
    dt = datetime.fromisoformat(normalized)
    if len(raw) <= 10 and "T" not in raw and " " not in raw:
        return end_of_day_cairo(dt.date()), f"{source_label} (date only, end of day)"
    if dt.tzinfo is not None:
        return dt, f"{source_label} (explicit offset)"
    return dt.replace(tzinfo=naive_tz), f"{source_label} (naive, assumed {getattr(naive_tz, 'key', str(naive_tz))})"


def _collect_egx_dicts(node: Any, out: list[dict[str, Any]]) -> None:
    if isinstance(node, dict):
        if "code" in node and ("dateStamp" in node or "heading" in node or "content" in node or "title" in node):
            out.append(node)
            return
        for val in node.values():
            if isinstance(val, (dict, list)):
                _collect_egx_dicts(val, out)
    elif isinstance(node, list):
        for item in node:
            if isinstance(item, (dict, list)):
                _collect_egx_dicts(item, out)


def decode_rsc_objects(html_text: str) -> list[dict[str, Any]]:
    """Decode candidate EGX news JSON dicts from Next.js ``self.__next_f.push([1, ...])`` payloads.

    Uses ``json.JSONDecoder.raw_decode`` so escaped characters and braces inside JSON string
    values are parsed accurately regardless of property order.
    """
    decoder = json.JSONDecoder()
    chunks: list[str] = []
    for match in _NEXT_PUSH_RE.finditer(html_text):
        pos = match.end()
        while pos < len(html_text) and html_text[pos].isspace():
            pos += 1
        if pos >= len(html_text) or html_text[pos] != '"':
            continue
        try:
            decoded, _ = decoder.raw_decode(html_text, pos)
        except json.JSONDecodeError:
            continue
        if isinstance(decoded, str):
            chunks.append(decoded)
    payload = "".join(chunks)
    if not payload:
        return []

    items: list[dict[str, Any]] = []
    pos = 0
    while pos < len(payload):
        idx = payload.find("{", pos)
        if idx < 0:
            break
        try:
            obj, end_pos = decoder.raw_decode(payload, idx)
        except json.JSONDecodeError:
            pos = idx + 1
            continue
        _collect_egx_dicts(obj, items)
        pos = end_pos
    return items


class _BatchAccumulator:
    def __init__(self, *, source_id: str) -> None:
        self.source_id = source_id
        self.accepted_order: list[str] = []
        self.accepted_by_key: dict[str, tuple[str, ExtractedDocument]] = {}
        self.conflicted_keys: set[str] = set()
        self.quarantined: list[QuarantinedItem] = []
        self.exact_duplicates_dropped = 0

    def quarantine(self, record_key: str | None, reason: str, detail: str, fragment: Any) -> None:
        frag_text = fragment if isinstance(fragment, str) else canonical_json(fragment)
        self.quarantined.append(
            QuarantinedItem(
                source_id=self.source_id,
                record_key=record_key,
                reason=reason,
                detail=detail,
                raw_fragment=frag_text[:1000],
            )
        )

    def admit(self, record_key: str, item_hash: str, doc: ExtractedDocument, raw_obj: Any) -> None:
        if record_key in self.conflicted_keys:
            self.quarantine(
                record_key,
                "CONFLICTING_DUPLICATE_ID",
                f"{record_key} already conflicted earlier in this batch (new hash {item_hash[:12]})",
                raw_obj,
            )
            return
        existing = self.accepted_by_key.get(record_key)
        if existing is not None:
            prev_hash, _ = existing
            if prev_hash == item_hash:
                self.exact_duplicates_dropped += 1
                return
            self.conflicted_keys.add(record_key)
            del self.accepted_by_key[record_key]
            self.accepted_order = [k for k in self.accepted_order if k != record_key]
            self.quarantine(
                record_key,
                "CONFLICTING_DUPLICATE_ID",
                f"conflicting payloads for {record_key} ({prev_hash[:12]} vs {item_hash[:12]})",
                raw_obj,
            )
            return
        self.accepted_order.append(record_key)
        self.accepted_by_key[record_key] = (item_hash, doc)

    def finish(self) -> StructuredBatchResult:
        docs = tuple(self.accepted_by_key[k][1] for k in self.accepted_order)
        return StructuredBatchResult(
            accepted=docs,
            quarantined=tuple(self.quarantined),
            exact_duplicates_dropped=self.exact_duplicates_dropped,
        )


def _pick_english_company(raw_names: list[Any]) -> str | None:
    for candidate in raw_names:
        if isinstance(candidate, str):
            text = candidate.strip()
            if text and _LATIN_RE.search(text) and not _ARABIC_SEQ_RE.search(text):
                return text
    return None


def extract_egx_rsc_news(
    source: bytes | str | Path,
    *,
    origin: C.Origin,
    source_id: str,
    source_identity: str,
    fetched_at: datetime,
    source_url: str | None = None,
    retention_basis: str = "unspecified",
) -> StructuredBatchResult:
    """Extract EGX Next.js RSC news items from local HTML bytes into accepted/quarantined results."""
    _require_aware_fetched_at(fetched_at)
    raw = _read_bytes(source)
    html_text = raw.decode("utf-8", errors="replace")
    batch_hash = content_hash(raw)
    acc = _BatchAccumulator(source_id=source_id)

    for obj in decode_rsc_objects(html_text):
        code = _parse_int_id(obj.get("code"))
        if code is None:
            acc.quarantine(None, "INVALID_RECORD_ID", f"invalid EGX code {obj.get('code')!r}", obj)
            continue
        rkey = f"code={code}"

        try:
            pub_dt, pub_src = _parse_timestamp(obj.get("dateStamp"), naive_tz=CAIRO, source_label="egx_rsc:dateStamp")
        except (TypeError, ValueError) as exc:
            acc.quarantine(rkey, "INVALID_TIMESTAMP", str(exc), obj)
            continue

        title_raw = obj.get("heading") if obj.get("heading") is not None else obj.get("title")
        title = str(title_raw).strip() or None if title_raw is not None else None
        body = _plain_html(obj.get("content"))
        text = "\n".join(part for part in (title, body) if part)
        if not text:
            acc.quarantine(rkey, "EMPTY_CONTENT", "missing heading and content", obj)
            continue

        section = str(obj.get("section") or "").strip() or None
        raw_isin = str(obj.get("isin") or "").strip()
        isin = raw_isin if _ISIN_RE.fullmatch(raw_isin) else None
        company_en = _pick_english_company([obj.get("companyName"), obj.get("companyNameArabic")])
        canonical_payload = {
            "record_key": rkey,
            "published_at_utc": pub_dt.astimezone(timezone.utc).isoformat(),
            "title": title,
            "body": body,
            "section": section,
            "company_en": company_en,
            "isin": isin,
            "heading_ar": obj.get("headingArabic"),
        }
        canonical_bytes = canonical_json(canonical_payload).encode("utf-8")
        item_hash = content_hash(canonical_bytes)
        spans = lead_spans(text)
        obs = make_observation(
            canonical_bytes,
            kind="structured_egx",
            origin=origin,
            source_id=source_id,
            source_identity=source_identity,
            fetched_at=fetched_at,
            parser_version=PARSER_VERSION,
            published_at=pub_dt,
            source_url=source_url,
            retention_basis=retention_basis,
            discriminator=rkey,
            notes=f"published_at from {pub_src}",
            evidence_span=spans[0].ref() if spans else None,
        )
        doc = ExtractedDocument(
            observation=obs,
            title=title,
            text=text,
            language=detect_language(text),
            spans=tuple(spans),
            meta={
                "record_key": rkey,
                "code": code,
                "published_source": pub_src,
                "section": section,
                "company_en": company_en,
                "isin": isin,
                "batch_content_hash": batch_hash,
            },
        )
        acc.admit(rkey, item_hash, doc, obj)

    return acc.finish()


def _wp_rendered_text(field_val: Any) -> str:
    if isinstance(field_val, dict):
        return _plain_html(field_val.get("rendered"))
    if isinstance(field_val, str):
        return _plain_html(field_val)
    return ""


def extract_wp_rest_news(
    source: bytes | str | Path,
    *,
    origin: C.Origin,
    source_id: str,
    source_identity: str,
    fetched_at: datetime,
    retention_basis: str = "unspecified",
) -> StructuredBatchResult:
    """Extract WordPress REST JSON post arrays with Z/offset timestamp support and item quarantine."""
    _require_aware_fetched_at(fetched_at)
    raw = _read_bytes(source)
    try:
        posts = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ExtractError(f"invalid WordPress JSON feed: {exc}") from exc
    if not isinstance(posts, list):
        raise ExtractError("expected JSON list of WordPress posts")

    batch_hash = content_hash(raw)
    acc = _BatchAccumulator(source_id=source_id)

    for post in posts:
        if not isinstance(post, dict):
            acc.quarantine(None, "INVALID_ITEM", "post entry is not a JSON object", str(post))
            continue
        pid = _parse_int_id(post.get("id"))
        if pid is None:
            acc.quarantine(None, "INVALID_RECORD_ID", f"invalid WordPress id {post.get('id')!r}", post)
            continue
        rkey = f"id={pid}"

        raw_gmt = post.get("date_gmt")
        raw_local = post.get("date")
        try:
            if isinstance(raw_gmt, str) and raw_gmt.strip():
                pub_dt, pub_src = _parse_timestamp(raw_gmt, naive_tz=timezone.utc, source_label="wp_rest:date_gmt")
            elif isinstance(raw_local, str) and raw_local.strip():
                pub_dt, pub_src = _parse_timestamp(raw_local, naive_tz=CAIRO, source_label="wp_rest:date")
            else:
                raise ValueError("missing both date_gmt and date")
        except (TypeError, ValueError) as exc:
            acc.quarantine(rkey, "INVALID_TIMESTAMP", str(exc), post)
            continue

        title = _wp_rendered_text(post.get("title")) or None
        body = _wp_rendered_text(post.get("content") if post.get("content") is not None else post.get("excerpt"))
        text = "\n".join(part for part in (title, body) if part)
        if not text:
            acc.quarantine(rkey, "EMPTY_CONTENT", "missing title and content", post)
            continue

        link = str(post.get("link") or "").strip() or None
        canonical_payload = {
            "record_key": rkey,
            "published_at_utc": pub_dt.astimezone(timezone.utc).isoformat(),
            "title": title,
            "body": body,
            "link": link,
        }
        canonical_bytes = canonical_json(canonical_payload).encode("utf-8")
        item_hash = content_hash(canonical_bytes)
        spans = lead_spans(text)
        obs = make_observation(
            canonical_bytes,
            kind="structured_wp",
            origin=origin,
            source_id=source_id,
            source_identity=source_identity,
            fetched_at=fetched_at,
            parser_version=PARSER_VERSION,
            published_at=pub_dt,
            source_url=link,
            retention_basis=retention_basis,
            discriminator=rkey,
            notes=f"published_at from {pub_src}",
            evidence_span=spans[0].ref() if spans else None,
        )
        doc = ExtractedDocument(
            observation=obs,
            title=title,
            text=text,
            language=detect_language(text),
            spans=tuple(spans),
            meta={
                "record_key": rkey,
                "post_id": pid,
                "published_source": pub_src,
                "batch_content_hash": batch_hash,
            },
        )
        acc.admit(rkey, item_hash, doc, post)

    return acc.finish()


__all__ = [
    "PARSER_VERSION",
    "QuarantinedItem",
    "StructuredBatchResult",
    "decode_rsc_objects",
    "extract_egx_rsc_news",
    "extract_wp_rest_news",
]
