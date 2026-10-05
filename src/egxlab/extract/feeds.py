"""RSS/Atom extraction (feedparser) from local bytes: one ExtractedDocument per entry."""
from __future__ import annotations

import calendar
import hashlib
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

import feedparser

from egxlab import contracts as C
from egxlab.contracts import canonical_json
from egxlab.extract.common import ExtractedDocument, ExtractError, detect_language, lead_spans, make_observation

PARSER_VERSION = f"feed/feedparser-{feedparser.__version__}/1"


class _Strip(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def _plain(s: str | None) -> str:
    p = _Strip()
    p.feed(s or "")
    return " ".join("".join(p.parts).split())


def extract_feed(source: bytes | str | Path, *, origin: C.Origin, source_id: str, source_identity: str, fetched_at: datetime,
                 retention_basis: str = "unspecified") -> list[ExtractedDocument]:
    """Each entry's ``content_hash`` is the SHA-256 of its canonical fields (title, link, id, raw date, summary), so
    entries of one feed dedupe independently; the whole-feed byte hash is kept in ``meta['feed_content_hash']``.
    ``published_at`` comes only from the entry's own date (feedparser normalises it to UTC); undated entries stay None."""
    raw = Path(source).read_bytes() if isinstance(source, (str, Path)) else bytes(source)
    parsed = feedparser.parse(raw)
    if not parsed.entries:
        raise ExtractError("no feed entries" + (f" ({parsed.bozo_exception})" if parsed.get("bozo") else ""))
    feed_hash = hashlib.sha256(raw).hexdigest()
    feed_link = parsed.feed.get("link")
    out: list[ExtractedDocument] = []
    for e in parsed.entries:
        title = _plain(e.get("title")) or None
        summary = _plain(e.get("summary") or e.get("description"))
        raw_date = e.get("published") or e.get("updated")
        struct = e.get("published_parsed") or e.get("updated_parsed")
        pub = datetime.fromtimestamp(calendar.timegm(struct), tz=timezone.utc) if struct else None
        entry_raw = canonical_json({"title": e.get("title"), "link": e.get("link"), "id": e.get("id"), "date": raw_date, "summary": e.get("summary")}).encode()
        text = "\n".join(x for x in (title, summary) if x)
        spans = lead_spans(text)
        obs = make_observation(entry_raw, kind="feed", origin=origin, source_id=source_id, source_identity=source_identity,
                               fetched_at=fetched_at, parser_version=PARSER_VERSION, published_at=pub, source_url=e.get("link") or feed_link,
                               retention_basis=retention_basis, discriminator=feed_hash,
                               notes=None if pub else "entry has no publication date", evidence_span=spans[0].ref() if spans else None)
        out.append(ExtractedDocument(obs, title, text, detect_language(text), tuple(spans), (),
                                     {"feed_content_hash": feed_hash, "entry_id": e.get("id"), "raw_date": raw_date, "feed_title": parsed.feed.get("title")}))
    return out
