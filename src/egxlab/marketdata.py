"""Point-in-time access to price bars.

``bars_asof`` returns, for each (security, session), the latest bar *version* whose
knowledge time is at or before ``cutoff``. ``knowledge="recorded"`` (default for
decisions the system issues) uses the time this system first held the row;
``knowledge="available"`` uses source-certified public availability and is allowed
only for labelled retrospective research.

Sessions are taken from the data (dated trading calendar records can be added via
MarketRuleVersion TRADING_CALENDAR); weekday arithmetic is never assumed.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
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
    (analytics view); canonical Decimal values remain in the store."""
    col = "recorded_at" if knowledge == "recorded" else "available_at"
    where, args = ["1=1"], []
    if cutoff is not None:
        where.append(f"{col} <= ?")
        args.append(cutoff.isoformat())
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
