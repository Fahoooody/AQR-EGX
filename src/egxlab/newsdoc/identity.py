"""Issuer linking through the existing security master, with uncertainty kept as a state.

``egxlab.identity.master`` already resolves a name *as of a date* through dated versions and already
refuses to auto-accept a fuzzy suggestion. This module adds no second master and no second identifier
scheme: it maps the master's three answers onto the news boundary's ``LinkStatus``, keeps every
suggestion the master returned, and quarantines an unresolved issuer when the caller is about to write
a record that needs an owner decision. A link is never guessed to make a field non-null.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from egxlab.db.store import Store
from egxlab.identity import master as M
from egxlab.newsdoc.records import LinkStatus

_MAP = {M.ResolutionStatus.RESOLVED: LinkStatus.MATCHED,
        M.ResolutionStatus.AMBIGUOUS: LinkStatus.AMBIGUOUS,
        M.ResolutionStatus.NOT_FOUND: LinkStatus.UNMATCHED}


@dataclass(frozen=True)
class LinkCandidate:
    """One suggestion from the master. Suggestions are evidence, never a chosen security."""

    security_id: str
    ticker: str
    name: str | None
    match: str      # "isin" | "ticker" | "alias" | "fuzzy"
    score: float


@dataclass(frozen=True)
class LinkOutcome:
    query: str
    on_date: date
    status: LinkStatus
    security_id: str | None = None
    issuer_id: str | None = None
    ticker: str | None = None
    candidates: tuple[LinkCandidate, ...] = ()
    reason: str = ""
    master_status: M.ResolutionStatus | None = None
    quarantine_id: str | None = None

    @property
    def resolved(self) -> bool:
        return self.status is LinkStatus.MATCHED


def _candidates(res: M.Resolution) -> tuple[LinkCandidate, ...]:
    return tuple(LinkCandidate(c.security_id, c.ticker, c.name, c.match, c.score) for c in res.candidates)


def _named(cands: tuple[LinkCandidate, ...]) -> str:
    if not cands:
        return "no candidate was returned"
    return "suggestions (not decisions): " + ", ".join(f"{c.security_id}/{c.ticker} {c.match} {c.score}" for c in cands)


def link(store: Store, issuer_text: str, on_date: date, *, record_kind: str = "DocumentEvent",
         payload: dict | None = None, observation_id: str | None = None,
         quarantine_unmatched: bool = True) -> LinkOutcome:
    """Resolve issuer text exactly as it was true on ``on_date``.

    ``on_date`` is not decorative: an issuer that only joined the master on a later date resolves to
    UNMATCHED here, because the master's versions are valid-from/valid-to and the news boundary must
    report what was knowable then rather than what is knowable now.
    """
    text = (issuer_text or "").strip()
    if not text:
        return LinkOutcome("", on_date, LinkStatus.UNMATCHED,
                           reason="the document carries no issuer text to match; an absent name is recorded "
                                  "as UNMATCHED, not guessed into a security")
    res = M.resolve(store, text, on_date)
    status = _MAP[res.status]
    cands = _candidates(res)
    if res.resolved:
        v = M.version_on(store, res.security_id, on_date)
        return LinkOutcome(text, on_date, status, security_id=res.security_id,
                           issuer_id=v.issuer_id if v else None, ticker=v.ticker if v else None,
                           candidates=cands,
                           reason=f"resolved to {res.security_id}"
                                  + (f" ({v.ticker}" + (f", issuer {v.issuer_id}" if v.issuer_id else "") + ")" if v else "")
                                  + f" as at {on_date.isoformat()} by the master ({res.reason})",
                           master_status=res.status)

    why = (f"issuer '{text}' on {on_date.isoformat()} is AMBIGUOUS between "
           f"{len(sorted({c.security_id for c in cands}))} securities; no security id was chosen"
           if status is LinkStatus.AMBIGUOUS else
           f"issuer '{text}' is not in the security master for {on_date.isoformat()}; treated as UNMATCHED")
    qid = None
    if quarantine_unmatched and payload is not None:
        body = {**payload, "_query": text, "_on_date": on_date.isoformat(),
                "_suggestions": [{"security_id": c.security_id, "ticker": c.ticker, "match": c.match, "score": c.score}
                                 for c in cands]}
        qid = store.quarantine(record_kind, why, body, observation_id)
    return LinkOutcome(text, on_date, status, candidates=cands, reason=f"{why}; {_named(cands)}",
                       master_status=res.status, quarantine_id=qid)


def identity_component(outcome: LinkOutcome) -> str:
    """The identity part of a dedupe key, built only from what this link actually knew.

    Matched links key on the security id. Unresolved links key on the issuer text as written — a
    security id learned later must not retroactively make two tags look like they were always the same
    event, so a later resolution changes the key and the new record supersedes the old one instead of
    rewriting it.
    """
    if outcome.status is LinkStatus.MATCHED and outcome.security_id:
        return f"sid:{outcome.security_id}"
    return f"q:{M.normalize_alias(outcome.query)}" if outcome.query.strip() else "q:none"


__all__ = ["LinkCandidate", "LinkOutcome", "link", "identity_component"]
