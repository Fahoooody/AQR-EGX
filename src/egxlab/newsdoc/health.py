"""Source health derived from recorded attempts only.

Nothing here invents a status. A state exists only if the attempt rows in the store support it, the
record names the attempts it rests on, and ``UNKNOWN`` is available as an answer — a source with no
attempts is not healthy, and a source whose last content is old is not "complete". The verdicts never
touch ``api/status.py`` run scoring and never imply anything about licence or coverage.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Iterable

from egxlab import contracts as C
from egxlab.db.store import Store
from egxlab.newsdoc.records import AttemptOutcome, FetchAttempt, SourceHealth, SourceState

DEFAULT_STALE_HOURS = 24 * 7   # one week without usable content is stale
BLOCKING_HTTP = frozenset({401, 403, 407})
_BLOCKING_OUTCOMES = frozenset({AttemptOutcome.CHALLENGE, AttemptOutcome.ROBOTS_DISALLOWED})
_MAX_BASIS = 400


def attempts_for(store: Store, source_id: str, *, as_of: datetime,
                 window_from: datetime | None = None) -> list[FetchAttempt]:
    """Attempts this system had recorded for one source at ``as_of`` — nothing recorded later counts.

    The bound is the attempt's ``usable_at`` — the later of the time the delivery declares and the instant
    this system actually wrote the row — so a retry re-recorded today with yesterday's timestamp cannot make
    yesterday's health judgement look busier, or healthier, than it was. The ``window_from`` floor stays on
    the declared clock: it describes the slice of *source* history under review, not our own write order.
    """
    rows = store.query(FetchAttempt, where="json_extract(payload,'$.source_id') = ?", params=(source_id,))
    out = [a for a in rows if a.usable_at <= as_of and (window_from is None or a.requested_at >= window_from)]
    return sorted(out, key=lambda a: (a.requested_at, a.attempt_id))


def _counts(attempts: Iterable[FetchAttempt]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for a in attempts:
        key = a.outcome.value if isinstance(a.outcome, AttemptOutcome) else str(a.outcome)
        counts[key] = counts.get(key, 0) + 1
    return counts


def _blocked(attempts: list[FetchAttempt]) -> list[FetchAttempt]:
    return [a for a in attempts
            if (a.outcome in _BLOCKING_OUTCOMES)
            or (a.outcome is AttemptOutcome.HTTP_ERROR and a.http_status in BLOCKING_HTTP)]


def decide(attempts: list[FetchAttempt], *, as_of: datetime,
           stale_after: timedelta = timedelta(days=7)) -> tuple[SourceState, str]:
    """State plus the evidence sentence that justifies it. Pure: the same rows always give the same answer.

    Manual intake is excluded from the judgement. A file a human handed us is material about the issuer;
    it is not evidence that the route reached anyone, and folding it in would let a busy drop folder read
    as a healthy feed.
    """
    manual = [a for a in attempts if a.outcome is AttemptOutcome.MANUAL_INTAKE]
    route = [a for a in attempts if a.outcome is not AttemptOutcome.MANUAL_INTAKE]
    state, reason = _decide_route(route, as_of=as_of, stale_after=stale_after)
    if manual:
        reason += (f"; {len(manual)} manual intake attempt(s) in the window are excluded from this judgement "
                   "— a file a human handed us is not evidence that the route works")
    return state, reason


def _decide_route(attempts: list[FetchAttempt], *, as_of: datetime,
                  stale_after: timedelta = timedelta(days=7)) -> tuple[SourceState, str]:
    if not attempts:
        return SourceState.UNKNOWN, "no fetch attempt recorded for this source in the window; absence of evidence is not health"

    counts = _counts(attempts)
    content = [a for a in attempts if a.outcome is AttemptOutcome.CONTENT]
    newest = attempts[-1]
    failures = len(attempts) - len(content)
    parts = [f"{len(attempts)} attempt(s): " + ", ".join(f"{v} {k}" for k, v in sorted(counts.items()))]

    if not content:
        blocked = _blocked(attempts)
        if blocked:
            who = blocked[-1]
            return SourceState.BLOCKED, (f"no usable content arrived; the source refused us: {who.outcome.value} "
                                         f"at {who.requested_at.isoformat()}" + (" (access control, not a licence finding)"
                                                                                if who.outcome is AttemptOutcome.CHALLENGE else "")
                                         + "; " + parts[0])
        if set(counts) <= {AttemptOutcome.EMPTY_TEMPLATE.value}:
            return SourceState.DEGRADED, ("reachable but empty in every attempt; an empty template may mean nothing was published, "
                                          "which is not evidence of a working feed; " + parts[0])
        return SourceState.DEGRADED, "no usable content arrived in the window; " + parts[0]

    last_content = max(a.responded_at or a.requested_at for a in content)
    if newest.outcome is not AttemptOutcome.CONTENT and as_of - last_content >= stale_after:
        return SourceState.STALE, (f"last usable content at {last_content.isoformat()}, {as_of - last_content} before "
                                   f"{as_of.isoformat()} (stale after {stale_after}); the most recent attempt was "
                                   f"{newest.outcome.value}; " + parts[0])
    if failures:
        worst = [a for a in attempts if a.outcome is not AttemptOutcome.CONTENT][-1]
        return SourceState.DEGRADED, (f"content does arrive (last at {last_content.isoformat()}) but the window also contains "
                                      f"failures; latest failure {worst.outcome.value} at {worst.requested_at.isoformat()}; " + parts[0])
    return SourceState.HEALTHY, f"every attempt in the window returned usable content; last at {last_content.isoformat()}; " + parts[0]


def _origin_for(origin: C.Origin | None, attempts: list[FetchAttempt], source_id: str) -> C.Origin:
    if origin is not None:
        return origin
    if attempts:
        return attempts[-1].origin
    raise ValueError(f"no attempt recorded for {source_id}: pass origin explicitly, a health record must say "
                     "what kind of material it describes")


def derive(store: Store, *, source_id: str, as_of: datetime, window_from: datetime | None = None,
          origin: C.Origin | None = None, coverage_note: str | None = None,
          stale_after: timedelta = timedelta(hours=DEFAULT_STALE_HOURS), record: bool = True) -> SourceHealth:
    """Derive one source's health from its attempts and append it as a record."""
    attempts = attempts_for(store, source_id, as_of=as_of, window_from=window_from)
    state, reason = decide(attempts, as_of=as_of, stale_after=stale_after)
    basis = [a.attempt_id for a in attempts]
    if len(basis) > _MAX_BASIS:
        reason += f"; the window holds {len(basis)} attempts, the first {_MAX_BASIS} ids are named here"
    content = [a for a in attempts if a.outcome is AttemptOutcome.CONTENT]
    errors = [a.error for a in reversed(attempts) if a.error]
    health = SourceHealth(
        health_id=SourceHealth.make_id(source_id=source_id, as_of=as_of, state=state, attempts=len(attempts)),
        source_id=source_id, origin=_origin_for(origin, attempts, source_id), as_of=as_of,
        window_from=window_from or (attempts[0].requested_at if attempts else None), state=state,
        attempts=len(attempts), by_outcome=_counts(attempts),
        last_content_at=(max(a.responded_at or a.requested_at for a in content) if content else None),
        last_error=errors[0] if errors else None, coverage_note=coverage_note,
        basis_attempts=tuple(basis[:_MAX_BASIS]), reason=reason)
    if record:
        store.put(health, id_field="health_id", as_of=as_of.date())
    return health


def snapshot(store: Store, *, as_of: datetime, source_ids: Iterable[str] | None = None,
             window_from: datetime | None = None, coverage_notes: dict[str, str] | None = None,
             origin: C.Origin | None = None,
             stale_after: timedelta = timedelta(hours=DEFAULT_STALE_HOURS)) -> list[SourceHealth]:
    """One health record per source; sources never seen are reported as UNKNOWN, not skipped."""
    seen = source_ids
    if seen is None:
        seen = sorted({a.source_id for a in store.query(FetchAttempt)})
    return [derive(store, source_id=s, as_of=as_of, window_from=window_from, stale_after=stale_after,
                   coverage_note=(coverage_notes or {}).get(s), origin=origin) for s in seen]


def latest(store: Store, source_id: str, *, as_of: datetime) -> SourceHealth | None:
    rows = [h for h in store.query(SourceHealth, where="json_extract(payload,'$.source_id') = ?", params=(source_id,))
            if h.as_of <= as_of]
    return max(rows, key=lambda h: (h.as_of, h.health_id)) if rows else None
