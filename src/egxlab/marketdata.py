"""Point-in-time access to price bars.

``bars_asof`` returns, for each (security, session), the latest bar *version* whose
knowledge time is at or before ``cutoff``. ``knowledge="recorded"`` (default for
decisions the system issues) uses the time this system first held the row;
``knowledge="available"`` uses source-certified public availability and is allowed
only for labelled retrospective research.

Knowledge times are compared as instants. Stored ``available_at`` / ``recorded_at`` strings keep the offset their
writer declared (DEMO: Africa/Cairo local time; CSV: the source's), so they are parsed, at their full declared
precision, rather than compared as text; a stored time without an explicit offset, or a timezone-naive cutoff, fails
closed with ``ValueError``.

Sessions are taken from the data (dated trading calendar records can be added via
MarketRuleVersion TRADING_CALENDAR); weekday arithmetic is never assumed.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal
from functools import lru_cache
from typing import Iterable, Literal, Sequence

import pandas as pd

from egxlab import contracts as C
from egxlab.contracts import utcnow
from egxlab.db.store import IdempotencyConflict, Store

BAR_FIELDS = ("open", "high", "low", "close", "volume", "value_traded")


@dataclass(frozen=True)
class Bar:
    security_id: str
    session: date
    open: Decimal | None
    high: Decimal | None
    low: Decimal | None
    close: Decimal | None
    volume: Decimal | None
    value_traded: Decimal | None = None
    trades: int | None = None
    currency: str = "EGP"


class BarValidationError(ValueError):
    pass


def validate_bar(b: Bar) -> list[str]:
    """Deterministic sanity checks; any problem sends the row to quarantine."""
    problems: list[str] = []
    px = [b.open, b.high, b.low, b.close]
    if b.close is None:
        problems.append("missing close")
    for p in px:
        if p is not None and p <= 0:
            problems.append("non-positive price")
            break
    if all(p is not None for p in px):
        if b.high < max(b.open, b.close, b.low) or b.low > min(b.open, b.close, b.high):  # type: ignore[operator]
            problems.append("OHLC inconsistent")
    if b.volume is not None and b.volume < 0:
        problems.append("negative volume")
    return problems


def put_bars(store: Store, bars: Iterable[Bar], obs: C.SourceObservation, *, available_at: datetime,
             verification: C.Verification = C.Verification.UNVERIFIED) -> dict[str, int]:
    """Append bars from one observation. Identical re-imports are no-ops; changed values
    become a new version (a revision), never an overwrite. Invalid rows are quarantined."""
    if available_at.utcoffset() is None:
        raise ValueError("available_at must be timezone-aware (a naive time cannot be placed against a cutoff)")
    counts = {"inserted": 0, "unchanged": 0, "revised": 0, "quarantined": 0}
    recorded = utcnow().isoformat()
    with store.tx():
        store.put_observation(obs)
        for b in bars:
            problems = validate_bar(b)
            if problems:
                store.quarantine("price_bar", "; ".join(problems), _bar_payload(b), obs.observation_id)
                counts["quarantined"] += 1
                continue
            cur = store.conn.execute(
                "SELECT version, open, high, low, close, volume, value_traded FROM price_bars WHERE security_id=? AND session=? ORDER BY version DESC LIMIT 1",
                (b.security_id, b.session.isoformat())).fetchone()
            vals = tuple(_s(getattr(b, f)) for f in BAR_FIELDS)
            if cur is not None and tuple(cur[1:]) == vals:
                counts["unchanged"] += 1
                continue
            version = 1 if cur is None else cur[0] + 1
            store.conn.execute(
                "INSERT INTO price_bars(security_id,session,open,high,low,close,volume,value_traded,trades,currency,adjusted,origin,observation_id,available_at,recorded_at,verification,version) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,0,?,?,?,?,?,?)",
                (b.security_id, b.session.isoformat(), *vals, b.trades, b.currency, obs.origin.value, obs.observation_id,
                 available_at.isoformat(), recorded, verification.value, version))
            counts["inserted" if version == 1 else "revised"] += 1
    return counts


def bars_asof(store: Store, cutoff: datetime | None = None, *, knowledge: Literal["recorded", "available"] = "recorded",
              security_ids: Sequence[str] | None = None, origins: Sequence[C.Origin] | None = None,
              start: date | None = None, end: date | None = None) -> pd.DataFrame:
    """Latest version per (security, session) known at ``cutoff``. Returns float columns
    (analytics view); canonical Decimal values remain in the store.

    With a cutoff, a version is eligible when its knowledge time on the ``knowledge`` clock is, as an instant, at or
    before ``cutoff``; the latest version is chosen among eligible versions only. Every distinct stored time in the
    filtered window is parsed exactly (any offset, ``Z``, any fractional precision) and the eligible strings are
    passed back to SQL verbatim, so no SQLite date conversion (millisecond precision) is involved."""
    col = "recorded_at" if knowledge == "recorded" else "available_at"
    cut = None if cutoff is None else _cutoff_instant(cutoff)
    where, args = ["1=1"], []
    if security_ids:
        where.append(f"security_id IN ({','.join('?' * len(security_ids))})")
        args.extend(security_ids)
    if origins:
        where.append(f"origin IN ({','.join('?' * len(origins))})")
        args.extend(o.value for o in origins)
    if start:
        where.append("session >= ?")
        args.append(start.isoformat())
    if end:
        where.append("session <= ?")
        args.append(end.isoformat())
    if cut is not None:
        stored = store.conn.execute(f"SELECT DISTINCT {col} FROM price_bars WHERE {' AND '.join(where)}", args)
        known = [v for (v,) in stored if _instant(v, col) <= cut]
        where.append(f"{col} IN (SELECT value FROM json_each(?))")
        args.append(json.dumps(known))
    sql = f"""
      SELECT b.* FROM price_bars b JOIN (
        SELECT security_id, session, MAX(version) v FROM price_bars WHERE {' AND '.join(where)} GROUP BY security_id, session
      ) m ON b.security_id=m.security_id AND b.session=m.session AND b.version=m.v
      ORDER BY b.session, b.security_id"""
    df = pd.read_sql_query(sql, store.conn, params=args)
    if df.empty:
        return pd.DataFrame(columns=["security_id", "session", *BAR_FIELDS, "origin", "verification", "version"])
    df["session"] = pd.to_datetime(df["session"]).dt.date
    for f in BAR_FIELDS:
        df[f] = pd.to_numeric(df[f], errors="coerce")
    return df


def sessions(store: Store, *, cutoff: datetime | None = None, origins: Sequence[C.Origin] | None = None) -> list[date]:
    """Trading sessions observed in the data (any security traded or was quoted)."""
    df = bars_asof(store, cutoff, origins=origins)
    return sorted(set(df["session"])) if not df.empty else []


_ISO = re.compile(r"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.(\d+))?(Z|[+-](\d{2}):(\d{2}))", re.ASCII)


@lru_cache(maxsize=65536)
def _instant(text: object, col: str) -> tuple[datetime, Decimal]:
    """A stored knowledge time as (UTC whole second, fraction of a second), exact at its declared precision. Only
    ``YYYY-MM-DDTHH:MM:SS[.f...]`` with ``Z`` or ``+HH:MM``/``-HH:MM`` is accepted: no assumed timezone. The offset is
    checked as written (hours 00-23, minutes 00-59) before any datetime is built, so a malformed ``+00:60`` or ``+01:99``
    is refused rather than normalized into a guessed instant. Stored text is never rewritten."""
    m = _ISO.fullmatch(text) if isinstance(text, str) else None
    if m is None:
        raise ValueError(f"price_bars.{col} value {text!r} is not an ISO-8601 time with an explicit offset; "
                         "it cannot be placed before or after the cutoff")
    whole, frac, off, off_h, off_m = m.groups()
    if off != "Z" and (int(off_h) > 23 or int(off_m) > 59):
        raise ValueError(f"price_bars.{col} value {text!r} is not a valid time: offset {off!r} must have hours 00-23 "
                         "and minutes 00-59")
    try:
        sec = datetime.fromisoformat(whole + ("+00:00" if off == "Z" else off)).astimezone(timezone.utc)
    except ValueError as e:
        raise ValueError(f"price_bars.{col} value {text!r} is not a valid time: {e}") from None
    return sec, Decimal("0." + (frac or "0"))


def _cutoff_instant(cutoff: datetime) -> tuple[datetime, Decimal]:
    """The cutoff as (UTC whole second, fraction of a second), comparable with ``_instant``. The complete datetime is
    converted to UTC first and only then split, so a zone whose offset carries fractional seconds still orders
    correctly; the fraction is built exactly (no Decimal arithmetic, so no dependence on the ambient context)."""
    if not isinstance(cutoff, datetime) or cutoff.utcoffset() is None:
        raise ValueError(f"cutoff must be a timezone-aware datetime, got {cutoff!r}")
    if cutoff.replace(fold=1 - cutoff.fold).utcoffset() != cutoff.utcoffset():
        raise ValueError(f"cutoff {cutoff!r} is an ambiguous or nonexistent local time in its zone; pass it in UTC")
    u = cutoff.astimezone(timezone.utc)
    return u.replace(microsecond=0), Decimal(f"{u.microsecond}E-6")


def close_panel(df: pd.DataFrame, field: str = "close") -> pd.DataFrame:
    """sessions x securities matrix; missing bars stay NaN (never forward-filled here)."""
    if df.empty:
        return pd.DataFrame()
    return df.pivot(index="session", columns="security_id", values=field).sort_index()


def _s(v: object) -> str | None:
    return None if v is None else str(v)


def _bar_payload(b: Bar) -> dict:
    return {"security_id": b.security_id, "session": b.session.isoformat(), **{f: _s(getattr(b, f)) for f in BAR_FIELDS}}


__all__ = ["Bar", "put_bars", "bars_asof", "sessions", "close_panel", "validate_bar", "IdempotencyConflict"]
