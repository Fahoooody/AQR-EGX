"""News and disclosure evidence: extracted documents → source-linked EvidenceClaims → AI evidence spans.

The deterministic part runs first: extraction, content-hash dedupe and exact alias linking.
A document whose issuer cannot be linked is kept as an observation and claims nothing.
"""
from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

from egxlab import contracts as C
from egxlab.agents.roles import EvidenceSpan
from egxlab.contracts import content_hash, utcnow
from egxlab.db.store import Store
from egxlab.extract.common import ExtractedDocument, link_issuers


def ingest_document(store: Store, doc: ExtractedDocument, *, link_date: date | None = None) -> list[str]:
    """Store the observation and one news claim per linked security. Idempotent by content hash."""
    obs = doc.observation
    avail = obs.published_at or obs.fetched_at        # unknown publication -> conservative fetch time
    on = link_date or avail.date()
    links = link_issuers(f"{doc.title or ''}\n{doc.text}", store, on)
    span = doc.spans[0].text if doc.spans else (doc.text[:300] if doc.text else (doc.title or ""))
    created = []
    with store.tx():
        store.put_observation(obs)
        for sid in links.security_ids:
            cid = "nc_" + content_hash([obs.content_hash, sid])[:20]
            if store.get(C.EvidenceClaim, cid) is not None:
                continue
            claim = C.EvidenceClaim(claim_id=cid, observation_id=obs.observation_id, origin=obs.origin, claim_type="news",
                                    security_id=sid, metric="headline", value=(doc.title or "")[:300],
                                    available_at=avail, recorded_at=utcnow(), evidence_span=span[:600],
                                    verification=C.Verification.UNVERIFIED)
            store.put(claim, id_field="claim_id")
            created.append(cid)
        for amb in links.ambiguous:
            store.quarantine("news_link", f"ambiguous issuer mention: {amb}", {"observation_id": obs.observation_id}, obs.observation_id)
    return created


def news_spans(store: Store, *, cutoff: datetime, security_ids: set[str] | None = None, since: datetime | None = None,
               origins: set[C.Origin] | None = None, ignore_recorded: bool = False) -> list[EvidenceSpan]:
    """Claims available AND recorded at or before ``cutoff`` (no backdating of late-discovered items)."""
    out = []
    for c in store.query(C.EvidenceClaim, where="json_extract(payload,'$.claim_type')='news'"):
        if c.available_at > cutoff or (c.recorded_at > cutoff and not ignore_recorded):
            continue
        if since and c.available_at < since:
            continue
        if security_ids is not None and c.security_id not in security_ids:
            continue
        if origins is not None and c.origin not in origins:
            continue
        obs = store.get_observation(c.observation_id)
        out.append(EvidenceSpan(span_id=c.claim_id, observation_id=c.observation_id, source=obs.source_identity if obs else "?",
                                url=obs.source_url if obs else None, available_at=c.available_at,
                                text=f"{c.value or ''} — {c.evidence_span or ''}", security_ids=[c.security_id] if c.security_id else []))
    return sorted(out, key=lambda s: s.available_at)


def ingest_demo_news(store: Store, fixtures_dir: Path) -> int:
    """Load the fictional DEMO news fixtures (HTML/RSS/PDF) through the normal extraction path."""
    from egxlab.extract.feeds import extract_feed
    from egxlab.extract.html import extract_html
    from egxlab.extract.pdf import extract_pdf

    fetched = datetime(2026, 1, 1, tzinfo=utcnow().tzinfo)
    kw = dict(origin=C.Origin.DEMO, source_id="demo:fixtures", fetched_at=fetched, retention_basis="fictional demo fixture")
    docs: list[ExtractedDocument] = []
    for p in sorted(fixtures_dir.glob("*.html")):
        docs.append(extract_html(p, source_identity=f"demo fixture {p.name}", source_url=f"fixture://{p.name}", **kw))
    for p in sorted(fixtures_dir.glob("*.xml")):
        docs.extend(extract_feed(p, source_identity=f"demo fixture {p.name}", **kw))
    for p in sorted(fixtures_dir.glob("*.pdf")):
        docs.append(extract_pdf(p, source_identity=f"demo fixture {p.name}", **kw))
    from egxlab.extract.common import dedupe

    n = 0
    for d in dedupe(docs).kept:                      # exact hash + normalised-title duplicates dropped
        n += len(ingest_document(store, d))
    return n


