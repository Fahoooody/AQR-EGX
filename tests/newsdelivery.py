"""The ordering answer a well-behaved fetcher gives, shared by the news test modules.

Not a test module: pytest collects nothing here. Its one job is to keep one CAS policy out of four copies,
because the policy is the finding. A delivery that revises a document the record already holds has to name the
version it revises (``newsdoc.capture._order_blocker``), and no clock the delivery declares can stand in for that
claim — which is G2-1. A test that models the honest fetcher asks this helper; a test that models the refused
shape says so itself, by passing no claim.
"""
from __future__ import annotations

from datetime import datetime

from egxlab import contracts as C
from egxlab import library as L
from egxlab.db.store import Store
from egxlab.newsdoc.records import FetchAttempt


def chain_claim(store: Store, *, source_id: str, requested_at: datetime, body: bytes, doc_key: str,
                url: str | None = None, file_name: str | None = None) -> str | None:
    """The predecessor a fetcher that has just read the chain would name, or ``None`` if nothing needs naming.

    Two branches, and both are the contract rather than convenience. A delivery the record has already seen
    re-offers the claim it made then: the predecessor is part of a delivery's identity, so answering a retry with
    whatever the head has since become would turn one delivery into two claims and let a late retry adopt a chain
    it never read. And bytes that already *are* the head move nothing backwards, so a re-fetch of a page nobody
    restated stays the ordinary replay it has always been.

    A fetch is identified by the ``url`` it asked for and a hand-in by the ``file_name`` the person saw, which the
    intake provenance uri ends with; either way the instant and the bytes complete the delivery.
    """
    sha = C.content_hash(body)
    for row in store.query(FetchAttempt):
        at_hand = (row.url == url if url is not None
                   else file_name is not None and row.url.endswith(f"/{file_name}"))
        if at_hand and row.requested_at == requested_at and row.source_id == source_id and row.content_sha == sha:
            return row.expected_predecessor
    head = L.versions(store, doc_key)
    return None if not head or head[-1].original_sha256 == sha else head[-1].version_id
