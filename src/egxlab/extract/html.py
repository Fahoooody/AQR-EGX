"""HTML article extraction (trafilatura main text + metadata) from bytes or a local file."""
from __future__ import annotations

import re
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path

import trafilatura

from egxlab import contracts as C
from egxlab.extract.common import (CAIRO, ExtractedDocument, ExtractError, detect_language, end_of_day_cairo, lead_spans,
                                   make_observation)

PARSER_VERSION = f"html/trafilatura-{trafilatura.__version__}/1"
_PUB_KEYS = {"article:published_time", "og:article:published_time", "datepublished", "date", "dc.date", "dc.date.issued",
             "pubdate", "publishdate", "publish-date"}


class _Meta(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.meta: dict[str, str] = {}
        self.title: str | None = None
        self._in_title = False
        self._skip = 0
        self.chunks: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "meta":
            key = (a.get("property") or a.get("name") or a.get("itemprop") or "").lower()
            if key and a.get("content"):
                self.meta.setdefault(key, a["content"])
        elif tag == "title":
            self._in_title = True
        elif tag in ("script", "style", "nav", "header", "footer", "noscript"):
            self._skip += 1

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False
        elif tag in ("script", "style", "nav", "header", "footer", "noscript") and self._skip:
            self._skip -= 1
        elif tag in ("p", "div", "h1", "h2", "h3", "li", "br"):
            self.chunks.append("\n")

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title = (self.title or "") + data
        elif not self._skip:
            self.chunks.append(data)


def _fallback_text(parser: _Meta) -> str:
    t = "".join(parser.chunks)
    return "\n".join(x.strip() for x in t.split("\n") if x.strip())


def _published(meta: dict[str, str], traf_date: str | None) -> tuple[datetime | None, str | None]:
    for k in _PUB_KEYS:
        v = meta.get(k)
        if not v:
            continue
        try:
            dt = datetime.fromisoformat(v.strip().replace("Z", "+00:00"))
        except ValueError:
            continue
        if dt.tzinfo is not None:
            return dt, f"meta:{k}"
        if len(v.strip()) > 10:      # naive datetime: assume the source timezone (Africa/Cairo)
            return dt.replace(tzinfo=CAIRO), f"meta:{k} (naive, assumed Africa/Cairo)"
        return end_of_day_cairo(dt.date()), f"meta:{k} (date only, end of day)"
    if traf_date:
        try:
            return end_of_day_cairo(datetime.fromisoformat(traf_date).date()), "trafilatura:date (date only, end of day)"
        except ValueError:
            return None, None
    return None, None


def extract_html(source: bytes | str | Path, *, origin: C.Origin, source_id: str, source_identity: str, fetched_at: datetime,
                 source_url: str | None = None, retention_basis: str = "unspecified") -> ExtractedDocument:
    raw = Path(source).read_bytes() if isinstance(source, (str, Path)) else bytes(source)
    if not raw.strip():
        raise ExtractError("empty HTML input")
    html_text = raw.decode("utf-8", errors="replace")
    pm = _Meta()
    pm.feed(html_text)
    doc = trafilatura.bare_extraction(raw, with_metadata=True, favor_recall=True, include_comments=False, include_tables=False)
    text = (doc.text or "").strip() if doc is not None else ""
    extractor = "trafilatura"
    if not text:
        text, extractor = _fallback_text(pm), "stdlib_fallback"
    if not text:
        raise ExtractError("no extractable text")
    title = (doc.title if doc is not None and doc.title else None) or (pm.title or "").strip() or None
    pub, pub_src = _published(pm.meta, doc.date if doc is not None else None)
    spans = lead_spans(text)
    notes = f"extractor={extractor}" + (f"; published_at from {pub_src}" if pub_src else "; no publication time in source")
    obs = make_observation(raw, kind="html", origin=origin, source_id=source_id, source_identity=source_identity, fetched_at=fetched_at,
                           parser_version=PARSER_VERSION, published_at=pub, source_url=source_url, retention_basis=retention_basis,
                           notes=notes, evidence_span=spans[0].ref() if spans else None)
    meta = {"author": doc.author if doc is not None else None, "sitename": doc.sitename if doc is not None else None,
            "extractor": extractor, "published_source": pub_src, "html_lang": re.findall(r'<html[^>]*\blang="([^"]+)"', html_text[:2000], re.I)[:1]}
    return ExtractedDocument(obs, title, text, detect_language(text), tuple(spans), (), meta)
