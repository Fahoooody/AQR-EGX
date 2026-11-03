"""News and document evidence boundary.

One package, no new infrastructure: attempts, publication claims, per-source health, rule-tagged
events, fact candidates and reviews are all ordinary append-only ``Record``s written through the
existing single ``Store``; raw bytes go through the existing content-addressed library originals.
"""
from __future__ import annotations

from egxlab.newsdoc.records import (
    AttemptOutcome,
    DigitScript,
    DocumentEvent,
    FactCandidate,
    FactReview,
    FactStatus,
    FetchAttempt,
    EventType,
    EventStatus,
    LinkStatus,
    PublicationClaim,
    ReportScope,
    SourceHealth,
    SourceState,
)

__all__ = [name for name in dir() if not name.startswith("_")]
