"""Shared pieces of the extraction layer: SourceObservation builder, evidence spans, dedupe, issuer linking.

Extractors read *local bytes only* (no network). ``published_at`` is set only when the source itself
carries a publication time; it is never inferred from fetch time or file modification time.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import date, datetime, time
from typing import Any, Iterable, Sequence
from zoneinfo import ZoneInfo

from rapidfuzz import fuzz

from egxlab import contracts as C
from egxlab.contracts import content_hash
from egxlab.db.store import Store
from egxlab.identity import master
from egxlab.identity.master import normalize_alias

CAIRO = ZoneInfo("Africa/Cairo")
_ARABIC = re.compile(r"[؀-ۿ]")
_LETTER = re.compile(r"[^\W\d_]", re.UNICODE)


class ExtractError(ValueError):
    pass


@dataclass(frozen=True)
class Span:
    """Short evidence excerpt: character offsets into the document text (or into one page's text)."""
    start: int
    end: int
    text: str
    page: int | None = None          # 1-based page for PDFs

    def ref(self) -> str:
        return (f"p{self.page}:" if self.page else "") + f"{self.start}-{self.end}"


@dataclass(frozen=True)
class ExtractedDocument:
    observation: C.SourceObservation
    title: str | None
    text: str
    language: str | None
    spans: tuple[Span, ...] = ()
    pages: tuple[str, ...] = ()
    meta: dict[str, Any] = field(default_factory=dict)

    def locate(self, needle: str, *, context: int = 0) -> Span | None:
        """First occurrence of ``needle`` as an evidence span (page-aware for PDFs)."""
        sources: Sequence[tuple[int | None, str]] = [(i + 1, p) for i, p in enumerate(self.pages)] if self.pages else [(None, self.text)]
        for page, body in sources:
            i = body.find(needle)
            if i >= 0:
                a, b = max(0, i - context), min(len(body), i + len(needle) + context)
                return Span(a, b, body[a:b], page)
        return None


def detect_language(text: str) -> str | None:
    letters = _LETTER.findall(text or "")
    if not letters:
        return None
    ar = sum(1 for c in letters if _ARABIC.match(c))
    return "ar" if ar / len(letters) > 0.3 else "en"


def lead_spans(text: str, *, page: int | None = None, n: int = 2, width: int = 200) -> list[Span]:
    """First ``n`` non-empty paragraphs, each truncated to ``width`` chars, with offsets."""
    out: list[Span] = []
    pos = 0
    for para in text.split("\n"):
        start = text.find(para, pos) if para else pos
        pos = start + len(para)
        if para.strip():
            out.append(Span(start, min(pos, start + width), para[:width], page))
            if len(out) >= n:
                break
    return out


def make_observation(raw: bytes, *, kind: str, origin: C.Origin, source_id: str, source_identity: str, fetched_at: datetime,
                     parser_version: str, published_at: datetime | None = None, source_url: str | None = None,
                     retention_basis: str = "unspecified", notes: str | None = None, evidence_span: str | None = None,
                     discriminator: str = "") -> C.SourceObservation:
    chash = hashlib.sha256(raw).hexdigest()
    oid = f"obs_{kind}_" + content_hash({"h": chash, "src": source_id, "at": fetched_at.isoformat(), "pv": parser_version, "d": discriminator, "o": origin.value})[:24]
    return C.SourceObservation(
        observation_id=oid, origin=origin, source_id=source_id, source_url=source_url, source_identity=source_identity,
        published_at=published_at, fetched_at=fetched_at, content_hash=chash, parser_version=parser_version,
        evidence_span=evidence_span, retention_basis=retention_basis, notes=notes)


def end_of_day_cairo(d: date) -> datetime:
    """Date-only publication stamps are taken as the *end* of that day (conservative availability)."""
    return datetime.combine(d, time(23, 59, 59), tzinfo=CAIRO)


# ------------------------------------------------------------------------------ dedupe
def normalize_title(title: str | None) -> str:
    return normalize_alias(title or "")


@dataclass(frozen=True)
class Dropped:
    doc: ExtractedDocument
    duplicate_of: str            # observation_id of the kept document
    reason: str                  # "content_hash" | "title" | "title_fuzzy"


@dataclass(frozen=True)
class DedupeResult:
    kept: tuple[ExtractedDocument, ...]
    dropped: tuple[Dropped, ...]


def dedupe(docs: Iterable[ExtractedDocument], *, near_ratio: float | None = None) -> DedupeResult:
    """Drop exact content-hash duplicates, then documents whose normalised title equals a kept one.

    The first document in input order is kept (deterministic). ``near_ratio`` (0-100) additionally
    drops titles with rapidfuzz ratio >= that value; it is off by default because near-identical
    headlines can describe different events (e.g. Q1 vs Q2 results).
    """
    kept: list[ExtractedDocument] = []
    dropped: list[Dropped] = []
    by_hash: dict[str, ExtractedDocument] = {}
    by_title: dict[str, ExtractedDocument] = {}
    for d in docs:
        h = d.observation.content_hash
        t = normalize_title(d.title)
        if h in by_hash:
            dropped.append(Dropped(d, by_hash[h].observation.observation_id, "content_hash"))
            continue
        if t and t in by_title:
            dropped.append(Dropped(d, by_title[t].observation.observation_id, "title"))
            continue
        if t and near_ratio is not None:
            hit = next((k for nt, k in by_title.items() if fuzz.ratio(t, nt) >= near_ratio), None)
            if hit is not None:
                dropped.append(Dropped(d, hit.observation.observation_id, "title_fuzzy"))
                continue
        kept.append(d)
        by_hash[h] = d
        if t:
            by_title[t] = d
    return DedupeResult(tuple(kept), tuple(dropped))


# ------------------------------------------------------------------------ issuer linking
@dataclass(frozen=True)
class Link:
    security_id: str
    alias: str                # normalised alias that matched
    evidence: str             # snippet of the normalised text around the match


@dataclass(frozen=True)
class AmbiguousMention:
    alias: str
    security_ids: tuple[str, ...]
    evidence: str


@dataclass(frozen=True)
class IssuerLinks:
    links: tuple[Link, ...]
    ambiguous: tuple[AmbiguousMention, ...]

    @property
    def security_ids(self) -> tuple[str, ...]:
        return tuple(sorted({link.security_id for link in self.links}))


def link_issuers(text: str, store: Store, on_date: date) -> IssuerLinks:
    """Exact normalised alias matches (whole words) valid on ``on_date``; no fuzzy matching.

    Aliases that are tickers/ISINs only match as case-sensitive upper-case tokens in the original
    text (so a ticker like "ALL" does not fire on ordinary words). An alias shared by several
    securities is reported in ``ambiguous``, never linked. Matches inside a longer matched alias
    are dropped. Arabic clitic prefixes (و/ب/ل attached to a name) are not stripped.
    """
    d = on_date.isoformat()
    rows = store.conn.execute(
        "SELECT alias_norm, security_id FROM security_aliases WHERE valid_from<=? AND (valid_to IS NULL OR ?<valid_to)", (d, d)).fetchall()
    by_alias: dict[str, set[str]] = {}
    for a, sid in rows:
        by_alias.setdefault(a, set()).add(sid)
    codes: dict[str, set[str]] = {}
    for v in master.versions_on(store, on_date):
        for code in (v.ticker, v.isin):
            if code:
                codes.setdefault(normalize_alias(code), set()).add(code)
    ntext = normalize_alias(text)
    found: list[tuple[int, int, str]] = []
    for alias in by_alias:
        if not alias:
            continue
        if alias in codes:
            if not any(re.search(rf"(?<![A-Za-z0-9]){re.escape(c)}(?![A-Za-z0-9])", text) for c in codes[alias]):
                continue
        for m in re.finditer(rf"(?<!\w){re.escape(alias)}(?!\w)", ntext):
            found.append((m.start(), m.end(), alias))
    found.sort(key=lambda t: (t[0], -(t[1] - t[0]), t[2]))
    keep = [f for f in found if not any(o is not f and o[2] != f[2] and o[0] <= f[0] and f[1] <= o[1] and (o[1] - o[0]) > (f[1] - f[0]) for o in found)]
    links: dict[tuple[str, str], Link] = {}
    amb: dict[str, AmbiguousMention] = {}
    for s, e, alias in keep:
        snippet = ntext[max(0, s - 30):e + 30]
        sids = sorted(by_alias[alias])
        if len(sids) == 1:
            links.setdefault((sids[0], alias), Link(sids[0], alias, snippet))
        else:
            amb.setdefault(alias, AmbiguousMention(alias, tuple(sids), snippet))
    return IssuerLinks(tuple(sorted(links.values(), key=lambda x: (x.security_id, x.alias))),
                       tuple(sorted(amb.values(), key=lambda x: x.alias)))
