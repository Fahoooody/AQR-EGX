"""Read-only market-data view: the newest built snapshot, served as descriptive data.

Contract (see ``CONTRACT.md`` §2/§4): every figure carries its source, its observation time and its state; the three
display labels (Observed / Checked / Needs review) describe the evidence for what is shown and never replace the research
admission status, which travels separately on every card. Nothing here admits a price to a report, a forecast, a portfolio
value, a backtest or a recommendation, and no endpoint in this group can change an admission decision.

The snapshot is built offline by ``egxlab market build`` and is append-only, so this service never writes and never
reaches a provider.
"""
from __future__ import annotations

import json
import logging
import re
import threading
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from egxlab.api import contracts as A
from egxlab.api.service import NotFound, ReadService
from egxlab.market.official_notices import read_feed


class SnapshotInvalid(RuntimeError):
    """The snapshot exists but cannot satisfy the served contract: a server-side condition, not a bad request."""


log = logging.getLogger(__name__)


def _served(model: type, payload: Any, file: str | None):
    """Validate one part of the snapshot, naming the file and field instead of quoting the schema at the client."""
    try:
        return model(**payload)
    except ValidationError as e:
        first = (e.errors() or [{}])[0]
        where = ".".join(str(p) for p in first.get("loc") or ()) or "document"
        # The detail goes to the log, where an operator can read it; the response names the file and field only, so a
        # server-side data fault does not come back to the caller as a lesson in the internal schema.
        log.error("market snapshot %s violates its contract at %s: %s", file, where, e)
        raise SnapshotInvalid(
            f"The market snapshot {file or ''} does not satisfy the served contract at {where}. "
            "It is not displayed from that file; rebuild the snapshot.") from e


NOTES = [
    "Collected market information, shown for inspection only: it is not admitted to reports, forecasts, portfolio "
    "values, backtests or recommendations.",
    "A price labelled UNVERIFIED describes the session the source claims, not a session confirmed against the calendar.",
    "Traded value is the value the source reported. close x volume, where shown, is an estimate and is labelled as one.",
]
NO_HOME = ("No market snapshot has been built yet. Run: egxlab market build --collector-root <collector data folder> "
           "--mubasher-export <capture.json>")


def _as_utc(value: Any) -> datetime | None:
    """A recorded clock, in UTC. A clock that cannot be read stays unknown; it is never guessed or defaulted to now."""
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return (dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc))


def snapshot_data_status(*, available: bool, built_at_utc: Any, published_at_utc: Any, outcome: Any,
                         reason: str | None, now: datetime | None = None,
                         problems: list[str] | None = None) -> dict[str, Any]:
    """Fresh / partial / missing, from recorded evidence only — never from a trading calendar.

    A snapshot does not age by itself: ``latest_snapshot`` serves the newest usable file whatever its age, so a missed
    capture used to look exactly like a fresh one. Publication is the moment the build became servable, so it is the
    as-of clock when recorded. The build's own ``outcome`` (state and reasons) is preserved verbatim: on 10 November the
    primary EGX feeds succeeded while Yahoo histories and EGX documents were BLOCKED, and that legitimate PARTIAL with
    its reasons must not be hidden by a freshness label.

    Precedence is MISSING > STALE > PARTIAL > RECENT, but every applicable reason is retained, so a stale partial stays
    traceable. ``calendar_verified`` is always False: the EGX calendar is UNVERIFIED, and no state here claims a session.
    """
    from egxlab.market.build import FRESH_DAYS

    if not available:
        return {"state": "MISSING", "basis": "No servable snapshot in the market home",
                "reasons": [reason] if reason else [], "calendar_verified": False}
    published = _as_utc(published_at_utc)
    built = _as_utc(built_at_utc)
    as_of = published or built
    basis = ("published_at_utc (when this build became servable)" if published
             else "built_at_utc (no readable publication time)")
    if as_of is None:
        unknown = ["The served snapshot has no readable build or publication time, so its age is unknown."]
        if isinstance(outcome, dict):
            unknown.extend(str(x) for x in (outcome.get("reasons") or []) if x)
        return {"state": "UNKNOWN", "as_of_utc": None, "age_days": None, "basis": basis,
                "reasons": unknown, "calendar_verified": False}
    clock = now if now is not None else datetime.now(timezone.utc)
    verdict = outcome if isinstance(outcome, dict) else None
    verdict_state = verdict.get("state") if verdict else None
    verdict_reasons = [str(x) for x in (verdict.get("reasons") or []) if x] if verdict else []
    partial = isinstance(verdict_state, str) and verdict_state != "OK"
    # A build that exists but cannot be served (damaged or explicitly unpublished) is a missing capture for its own
    # attempt. It is a reason, not a new state: the served snapshot's own clocks still decide the state.
    problems_reason = ([f"{len(problems)} snapshot file(s) in this home could not be served: "
                        + "; ".join(problems[:3]) + ". The newest servable snapshot is the one shown."]
                       if problems else [])
    delta = clock - as_of
    if delta.total_seconds() < 0:
        # A recorded clock ahead of the service clock (skew, or a bad build time) is NOT fresh. Clamping a negative
        # age to zero would assert "recently published" from a clock we cannot reconcile (independent review F1).
        return {"state": "UNKNOWN", "as_of_utc": as_of.isoformat(), "age_days": None, "basis": basis,
                "reasons": (["The recorded as-of time is later than the service clock, so freshness is unknown."]
                            + (verdict_reasons if partial else [])
                            + (["The served snapshot records no build verdict, so completeness is unknown."]
                               if verdict_state is None else []) + problems_reason),
                "calendar_verified": False}
    age_days = delta.days
    reasons: list[str] = []
    stale = age_days > FRESH_DAYS
    if stale:
        reasons.append(f"No newer market snapshot has been published for {age_days} elapsed days, beyond the "
                       f"{FRESH_DAYS}-day freshness window. This is elapsed time since the recorded as-of time, "
                       "not a claim that a trading session was missed.")
    if partial:
        reasons.extend(verdict_reasons)             # verbatim: a legitimate partial keeps its reasons
    if verdict_state is None:
        reasons.append("The served snapshot records no build verdict, so completeness is unknown.")
    if not reasons:
        reasons.append(f"A snapshot was published {age_days} elapsed day(s) ago and its build verdict is "
                       f"{verdict_state}.")
    reasons.extend(problems_reason)
    state = "STALE" if stale else ("PARTIAL" if partial else "UNKNOWN" if verdict_state is None else "RECENT")
    return {"state": state, "as_of_utc": as_of.isoformat(), "age_days": age_days, "basis": basis,
            "reasons": reasons, "calendar_verified": False}


class MarketService:
    def __init__(self, svc: ReadService, market_home: Path | None):
        self.svc = svc
        self.home = Path(market_home) if market_home else None
        self._lock = threading.Lock()
        self._doc: dict[str, Any] | None = None
        self._key: tuple[str, float] | None = None
        self._problems: list[str] = []

    # ------------------------------------------------------------------ loading
    def _path(self) -> tuple[Path | None, list[str]]:
        problems: list[str] = []
        if self.home is None:
            return None, problems
        from egxlab.market.build import latest_snapshot

        p = latest_snapshot(self.home, problems) if self.home.is_dir() else None
        return p, problems

    def _load_locked(self) -> tuple[dict[str, Any] | None, list[str]]:
        p, problems = self._path()
        self._problems = problems
        if p is None:
            self._doc = None
            self._key = None
            return None, list(problems)
        try:
            st = p.stat()
            key = (str(p), st.st_mtime_ns, st.st_size)
            if self._key != key:
                self._doc = json.loads(p.read_text(encoding="utf-8"))
                self._doc["_file"] = p.name
                self._key = key
        except (OSError, ValueError):
            self._doc = None
            self._key = None
        return self._doc, list(problems)

    def _load(self) -> dict[str, Any] | None:
        with self._lock:
            doc, _ = self._load_locked()
            return doc

    def _unavailable(self, problems: list[str] | None = None) -> tuple[str, dict[str, Any] | None, Any, dict[str, Any] | None]:
        """Why nothing is served, in the same words whichever endpoint asks: a damaged build is not 'nothing built'."""
        attempt: dict[str, Any] | None = None
        attempt_file = None
        outcome: dict[str, Any] | None = None
        if self.home is not None and self.home.is_dir():
            from egxlab.market.build import newest_snapshot_document
            attempt, attempt_file = newest_snapshot_document(self.home)
            outcome = attempt.get("outcome") if isinstance(attempt, dict) else None
        probs = list(self._problems if problems is None else problems)
        if self.home is None:
            reason = "No market home is configured (start the app with --market-home)."
        elif isinstance(outcome, dict) and outcome.get("publishable") is False:
            reason = (f"No snapshot is being served: the newest build ({attempt.get('built_at_utc')}) is "
                      f"{outcome.get('state')} (exit {outcome.get('exit_code')}) and was not published. "
                      + "; ".join(outcome.get("reasons") or [])).strip()
        elif probs:
            reason = ("No servable market snapshot: " + "; ".join(probs[:3])
                      + ". Nothing is displayed rather than a corrupt or unpublished build.")
        else:
            reason = NO_HOME
        return reason, attempt, attempt_file, outcome

    def _require(self) -> dict[str, Any]:
        with self._lock:
            doc, probs = self._load_locked()
            if doc is None:
                raise NotFound(self._unavailable(probs)[0])
            return doc

    def _meta(self, notes: list[str] | None = None) -> A.Meta:
        return self.svc.meta("MARKET_DATA", notes=(notes if notes is not None else NOTES))

    # ------------------------------------------------------------------ endpoints
    def status(self) -> A.Envelope[A.MarketStatus]:
        with self._lock:
            doc, probs = self._load_locked()
            if doc is None:
                reason, attempt, attempt_file, outcome = self._unavailable(probs)
                data = A.MarketStatus(available=False, reason=reason, official_notices=read_feed(self.home),
                                      built_at_utc=(attempt or {}).get("built_at_utc"),
                                      published_at_utc=(attempt or {}).get("published_at_utc"),
                                      snapshot_file=(attempt_file.name if attempt_file else None), outcome=outcome,
                                      data_status=snapshot_data_status(
                                          available=False, built_at_utc=(attempt or {}).get("built_at_utc"),
                                          published_at_utc=(attempt or {}).get("published_at_utc"),
                                          outcome=outcome, reason=reason),
                                      notes=[NOTES[0]])
                return A.Envelope[A.MarketStatus](meta=self._meta([NOTES[0]]), data=data)
            f = doc.get("_file")
            data = _served(A.MarketStatus, {
                "available": True, "official_notices": read_feed(self.home),
                "built_at_utc": doc.get("built_at_utc"),
                "published_at_utc": doc.get("published_at_utc"), "snapshot_file": f,
                "outcome": doc.get("outcome"), "collection": doc.get("collection") or [],
                "counts": doc.get("counts") or _counts(doc),
                "data_status": snapshot_data_status(
                    available=True, built_at_utc=doc.get("built_at_utc"),
                    published_at_utc=doc.get("published_at_utc"), outcome=doc.get("outcome"), reason=None,
                    problems=probs or None),
                # A newer snapshot that could not be served is named even when an older one is being served: otherwise the
                # operator sees current-looking data and no hint that today's build is damaged.
                "notes": [NOTES[0]] + ([f"Newer snapshot file(s) could not be served: {'; '.join(probs[:3])}."]
                                       if probs else []),
            }, f)
            return A.Envelope[A.MarketStatus](meta=self._meta(), data=data)

    def pulse(self) -> A.Envelope[A.MarketPulse]:
        from egxlab.extract.common import CAIRO
        from egxlab.market.pulse import build_market_pulse

        with self._lock:
            doc, probs = self._load_locked()
            reason = self._unavailable(probs)[0] if doc is None else None
        built = _as_utc((doc or {}).get("built_at_utc"))
        cutoff = built.astimezone(CAIRO).date() if built else None
        data = A.MarketPulse.model_validate(build_market_pulse(self.home, doc, cutoff=cutoff))
        notes = [reason] if reason else None
        return A.Envelope[A.MarketPulse](meta=self._meta(notes), data=data)

    def securities(self, q: str | None = None, limit: int = 200, offset: int = 0) -> A.Envelope[A.MarketSecurityList]:
        doc = self._require()
        rows = [_row(c) for c in doc.get("securities") or []]
        if q:
            needle = q.strip().lower()
            rows = [r for r in rows if needle in (r["isin"] or "").lower() or needle in (r["name_en"] or "").lower()
                    or needle in (r["ticker"] or "").lower()]
        total = len(rows)
        limit = max(1, min(int(limit or 200), 1000))
        offset = max(0, int(offset or 0))
        page = rows[offset:offset + limit]
        data = A.MarketSecurityList(total=total, returned=len(page),
                                    rows=[_served(A.MarketSecurityRow, r, doc.get("_file")) for r in page])
        return A.Envelope[A.MarketSecurityList](meta=self._meta(), data=data)

    def security(self, isin: str) -> A.Envelope[A.MarketSecurityCard]:
        doc = self._require()
        card = next((c for c in doc.get("securities") or [] if str(c.get("isin")) == isin), None)
        if card is None:
            raise NotFound("No such security in the current market snapshot.")
        enriched = _enrich_card_price_status(doc, card, self.home)
        data = _served(A.MarketSecurityCard, enriched, doc.get("_file"))
        return A.Envelope[A.MarketSecurityCard](meta=self._meta(), data=data)

    def history(self, isin: str, limit: int | None = None) -> A.Envelope[A.MarketHistorySeries]:
        """Dated closes and volumes for one security, from the source that supplied them.

        Closing prices only: the official route supplies no open/high/low, so none is invented and no candle is drawn. The
        price basis is reported as UNKNOWN when the source does not state it, which is the normal case here.

        The series is addressed by the CONTENT ADDRESS the serving snapshot recorded, not by the ISIN: two builds that
        observe different sessions must not replace each other's history under one name, and a snapshot must keep resolving
        to the history it was built with. Both the ISIN and the address are validated before either becomes a path.
        """
        doc = self._require()
        if self.home is None:
            raise NotFound(NO_HOME)
        # The ISIN comes from the URL. Anything that is not an ISIN shape is refused before it becomes a path, so
        # `..%2f..%2fsomewhere` cannot read a file outside the market home.
        if not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}[0-9]", isin or ""):
            raise NotFound("No such security in the current market snapshot.")
        card = next((c for c in doc.get("securities") or [] if str(c.get("isin")) == isin), None)
        if card is None:
            raise NotFound("No such security in the current market snapshot.")
        hist = card.get("history") or {}
        series_id = hist.get("series_id")
        if isinstance(series_id, str) and re.fullmatch(r"[0-9a-f]{64}", series_id):
            # The snapshot names its own series: resolve exactly that address, never an older file under the same ISIN.
            p = self.home / "history" / f"{series_id}.json"
        else:
            p = self.home / "history" / f"{isin}.json"          # snapshots written before histories were addressed
        if not p.is_file():
            raise NotFound("No price history was built for this security.")
        try:
            hist_doc = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise NotFound("The price history for this security cannot be read.")
        points = hist_doc.get("points") or []
        if limit:
            points = points[-max(1, int(limit)):]
        data = _served(A.MarketHistorySeries, {
            "isin": str(hist_doc.get("isin") or isin), "source": str(hist_doc.get("source") or "UNKNOWN"),
            "price_basis": str(hist_doc.get("price_basis") or "UNKNOWN"),
            "built_at_utc": hist_doc.get("built_at_utc") or doc.get("built_at_utc"),
            "points": [_served(A.MarketHistoryPoint, {k: pt.get(k) for k in ("session", "close", "volume")}, p.name)
                       for pt in points],
            "note": "Closing prices only; no open/high/low is admitted, so no candlestick is drawn. The price basis is "
                    "the source's own and is UNKNOWN unless stated.",
        }, p.name)
        return A.Envelope[A.MarketHistorySeries](meta=self._meta(), data=data)


def _counts(doc: dict[str, Any]) -> dict[str, int]:
    cards = doc.get("securities") or []
    return {"securities": len(cards),
            "equities": sum(1 for c in cards if c.get("instrument_type") == "EQUITY"),
            "non_equity_instruments": sum(1 for c in cards if c.get("instrument_type") != "EQUITY"),
            "with_quote": sum(1 for c in cards if (c.get("latest_quote") or {}).get("price") is not None),
            "with_history": sum(1 for c in cards if (c.get("history") or {}).get("available")),
            "with_financials": sum(1 for c in cards if c.get("financials")),
            "needing_review": sum(1 for c in cards if "Needs review" in (c.get("display_labels") or []))}


def _row(card: dict[str, Any]) -> dict[str, Any]:
    q = card.get("latest_quote") or {}
    tv = card.get("traded_value") or {}
    states = card.get("states") or {}
    return {
        "isin": card.get("isin"), "name_en": card.get("name_en"),
        "ticker": (card.get("provider_tickers") or {}).get("egx") or (card.get("provider_tickers") or {}).get("mubasher"),
        "instrument_type": card.get("instrument_type") or "UNKNOWN", "currency": card.get("currency"),
        "display_labels": card.get("display_labels") or [],
        "last_price": q.get("price"), "session_label": q.get("session_label"), "age_days": q.get("age_days"),
        "volume": (card.get("volume") or {}).get("value"), "traded_value": tv.get("amount"),
        "traded_value_kind": tv.get("kind"),
        "history_available": bool((card.get("history") or {}).get("available")),
        "states_count": sum(len(v or []) for v in states.values() if isinstance(v, list)),
    }


_QUOTE_SOURCE_TO_COMPONENT = {
    "EGX_PUBLIC_BETA": "egx_whole_market",
    "MUBASHER": "mubasher",
}
_HISTORY_SOURCE_TO_COMPONENT = {
    "EGX_PUBLIC_BETA": "egx_price_history",
    "YAHOO_FINANCE_CHART_API": "yahoo_price_history",
}


def _parse_date(value: Any) -> date | None:
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _component_failure(comp: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(comp, dict):
        return None
    state = str(comp.get("state") or "")
    if state not in ("FAILED", "BLOCKED"):
        return None
    errors = comp.get("errors") or []
    first_err = errors[0] if errors and isinstance(errors[0], dict) else {}
    la = comp.get("latest_attempt") if isinstance(comp.get("latest_attempt"), dict) else {}
    ls = comp.get("latest_success") if isinstance(comp.get("latest_success"), dict) else {}
    code = str(first_err.get("code")) if first_err.get("code") else None
    reason = str(first_err.get("text") or la.get("error") or f"{comp.get('component')} is {state}").strip()
    return {
        "component": str(comp.get("component") or "unknown"),
        "label": str(comp.get("label") or comp.get("component") or "unknown"),
        "state": state,
        "code": code,
        "reason": reason,
        "attempt_date": _parse_date(la.get("session_date")),
        "last_success_date": _parse_date(ls.get("session_date")),
        "last_success_collected_at_utc": _as_utc(ls.get("collected_at_utc")),
    }


def _series_closes_for(home: Path | None, isin: str, hist: dict[str, Any], target_dates: set[str]) -> dict[str, Any]:
    if home is None or not target_dates:
        return {}
    series_id = hist.get("series_id")
    if isinstance(series_id, str) and re.fullmatch(r"[0-9a-f]{64}", series_id):
        p = home / "history" / f"{series_id}.json"
    elif re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}[0-9]", isin or ""):
        p = home / "history" / f"{isin}.json"
    else:
        return {}
    if not p.is_file():
        return {}
    try:
        hdoc = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    out: dict[str, Any] = {}
    for pt in hdoc.get("points") or []:
        sess = str(pt.get("session") or "")[:10]
        if sess in target_dates:
            out[sess] = pt.get("close")
    return out


def _enrich_card_price_status(doc: dict[str, Any], card: dict[str, Any], home: Path | None) -> dict[str, Any]:
    """Attach scoped feed-failure, chart-end lag, and date-conflict context without mutating cached ``doc``."""
    out = dict(card)
    raw_states = card.get("states") if isinstance(card.get("states"), dict) else {}
    states = {
        k: list(raw_states.get(k) or [])
        for k in ("missing", "stale", "conflicts", "quarantined", "failed")
    }
    out["states"] = states

    comp_map = {
        str(c.get("component")): c
        for c in (doc.get("collection") or [])
        if isinstance(c, dict) and c.get("component")
    }

    q = card.get("latest_quote") if isinstance(card.get("latest_quote"), dict) else None
    h = card.get("history") if isinstance(card.get("history"), dict) else None

    q_source = str(q.get("source") or "") if q else ""
    q_comp_name = _QUOTE_SOURCE_TO_COMPONENT.get(q_source) if q_source else ("egx_whole_market" if "egx_whole_market" in comp_map else None)
    q_failure = _component_failure(comp_map.get(q_comp_name)) if q_comp_name else None

    h_source = str(h.get("source") or "") if h else ""
    h_comp_name = _HISTORY_SOURCE_TO_COMPONENT.get(h_source) if h_source else None
    # Quarantined Yahoo histories are already surfaced explicitly via history.quality == QUARANTINED.
    h_quarantined = bool(h and not h.get("available") and "QUARANTINED" in str(h.get("quality") or "").upper())
    h_failure = None if h_quarantined else (_component_failure(comp_map.get(h_comp_name)) if h_comp_name else None)

    if q_failure and q_failure["state"] == "FAILED":
        code_part = f"{q_failure['code']} - " if q_failure.get("code") else ""
        msg = f"{q_failure['component']}: {code_part}{q_failure['reason']}"
        if not any(q_failure["component"] in x and (q_failure.get("code") or "") in x for x in states["failed"]):
            states["failed"].append(msg)

    if h_failure and h_failure["state"] == "FAILED":
        code_part = f"{h_failure['code']} - " if h_failure.get("code") else ""
        msg = f"{h_failure['component']}: {code_part}{h_failure['reason']}"
        if not any(h_failure["component"] in x and (h_failure.get("code") or "") in x for x in states["failed"]):
            states["failed"].append(msg)

    q_date = _parse_date(q.get("session_label")) if q else None
    h_last = _parse_date(h.get("last_session")) if (h and h.get("available")) else None
    lag_days: int | None = None
    date_conflict: dict[str, Any] | None = None

    if q_date is not None and h_last is not None:
        lag_days = (q_date - h_last).days
        if h_last > q_date:
            closes = _series_closes_for(home, str(card.get("isin") or ""), h or {}, {q_date.isoformat(), h_last.isoformat()})
            h_last_close = closes.get(h_last.isoformat())
            h_quote_date_close = closes.get(q_date.isoformat())
            q_label_state = str(q.get("session_label_state") or "UNVERIFIED") if q else "UNVERIFIED"
            q_price = q.get("price") if q else None
            q_src_label = f"{q_source or 'unknown'} market-watch"
            h_src_label = f"{h_source or 'unknown'} price history"
            parts = [
                f"{q_src_label} reports {q_price} with source session label {q_date.isoformat()} ({q_label_state})",
                f"{h_src_label} ends on {h_last.isoformat()}"
                + (f" (close {h_last_close})" if h_last_close is not None else "")
                + (f" and records {h_quote_date_close} on {q_date.isoformat()}" if h_quote_date_close is not None else ""),
            ]
            note = (
                f"Date disagreement: {parts[0]}, whereas {parts[1]}. "
                "Both readings are preserved; the quote is not re-dated."
            )
            date_conflict = {
                "quote_source": q_src_label,
                "quote_price": q_price,
                "quote_session_label": q_date,
                "quote_session_label_state": q_label_state,
                "history_source": h_src_label,
                "history_last_session": h_last,
                "history_last_close": h_last_close,
                "history_close_on_quote_date": h_quote_date_close,
                "note": note,
            }
            if not any(q_date.isoformat() in x and h_last.isoformat() in x for x in states["conflicts"]):
                states["conflicts"].append(note)

    absence_reason: str | None = None
    absence_note: str | None = None
    if (q_failure and q_failure["state"] == "FAILED") or (h_failure and h_failure["state"] == "FAILED"):
        absence_reason = "CAPTURE_FAILED"
        failed_comp = q_failure if (q_failure and q_failure["state"] == "FAILED") else h_failure
        absence_note = (
            f"Latest {failed_comp['label']} capture failed"
            + (f" ({failed_comp['code']})" if failed_comp.get("code") else "")
            + "; displayed figures are carried forward from an earlier successful capture."
        )
    elif lag_days is not None and lag_days > 0:
        absence_reason = "STALE_HISTORY"
        absence_note = (
            f"Plotted price history ends on {h_last.isoformat()}, which is {lag_days} calendar day(s) "
            f"behind the quote's source session label ({q_date.isoformat()})."
        )
    elif q is None or q.get("price") is None:
        absence_reason = "UNRESOLVED"
        absence_note = (
            "No closing price is available for this security; without affirmative dated exchange evidence, "
            "the reason (no trades, suspension, or missing fetch) remains unresolved."
        )

    out["price_status"] = {
        "snapshot_built_at_utc": _as_utc(doc.get("built_at_utc")),
        "quote_feed_component": q_comp_name,
        "quote_feed_failure": q_failure,
        "history_feed_component": h_comp_name,
        "history_feed_failure": h_failure,
        "history_lag_behind_quote_days": lag_days,
        "date_conflict": date_conflict,
        "absence_reason": absence_reason,
        "absence_reason_note": absence_note,
    }
    return out


__all__ = ["MarketService", "NOTES", "NO_HOME", "snapshot_data_status"]
