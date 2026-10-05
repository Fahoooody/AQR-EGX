"""Source staging: research-only series, issues, calendar freshness and the admission policy.

Staged data never reaches the daily lane directly. ``admission_report`` decides, per ISIN, whether any
staged series could be admitted, and lists every blocking reason. In this pilot all supplied series stay
RESEARCH_ONLY, because adjustment basis, session semantics and permitted use are unresolved. The report says
why, rather than silently dropping the security.
"""
from __future__ import annotations

import csv
import json
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any, Iterable, Literal
from zoneinfo import ZoneInfo

from egxlab.config import ROOT
from egxlab.contracts import canonical_json, content_hash, utcnow
from egxlab.db.store import Store

CAIRO = ZoneInfo("Africa/Cairo")
PriceBasis = Literal["RAW", "PROVIDER_ADJUSTED", "UNKNOWN"]


@dataclass
class StagedBar:
    session: date
    close: str | None
    volume: str | None = None
    open: str | None = None
    high: str | None = None
    low: str | None = None
    adj_close: str | None = None
    value_traded: str | None = None
    source_date_label: str | None = None
    flags: list[str] = field(default_factory=list)


@dataclass
class StagedSeries:
    source: str
    source_symbol: str
    isin: str | None
    currency: str | None
    price_basis: PriceBasis
    raw_sha256: str
    fetched_at: str | None
    bars: list[StagedBar]
    basis_evidence: str = ""
    price_field: str = "close"          # what the source's price column means (e.g. "Price (provisional close)")
    licence: str | None = None
    source_url: str | None = None
    notes: list[str] = field(default_factory=list)
    provider_actions: list[dict[str, Any]] = field(default_factory=list)   # provider-reported dividend/split events (never applied)
    raw_verified: bool | None = None    # True only when the raw payload's sha256 was recomputed and matched

    @property
    def series_id(self) -> str:
        return "ser_" + content_hash([self.source, self.source_symbol, self.price_basis, self.raw_sha256, self.price_field])[:20]

    def fields(self) -> list[str]:
        out = []
        for f in ("open", "high", "low", "close", "adj_close", "volume", "value_traded"):
            if any(getattr(b, f) not in (None, "") for b in self.bars):
                out.append(f)
        return out


@dataclass
class StagedIssue:
    kind: str
    severity: Literal["BLOCKING", "WARNING"]
    detail: str
    evidence: dict[str, Any]
    isin: str | None = None
    session: date | None = None

    @property
    def issue_id(self) -> str:
        return "iss_" + content_hash([self.kind, self.isin, self.session, self.evidence])[:20]


# --------------------------------------------------------------------------- store
def put_series(store: Store, s: StagedSeries) -> bool:
    """Append a staged series and its bars. Idempotent by series id (source, symbol, basis, raw hash)."""
    if store.conn.execute("SELECT 1 FROM staged_series WHERE series_id=?", (s.series_id,)).fetchone():
        return False
    sessions = sorted(b.session for b in s.bars)
    meta = {k: v for k, v in asdict(s).items() if k != "bars"}
    with store.tx():
        store.conn.execute(
            "INSERT INTO staged_series(series_id,source,source_symbol,isin,currency,price_basis,fields,first_session,last_session,"
            "n_rows,raw_sha256,fetched_at,admission,payload,recorded_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (s.series_id, s.source, s.source_symbol, s.isin, s.currency, s.price_basis, json.dumps(s.fields()),
             sessions[0].isoformat() if sessions else None, sessions[-1].isoformat() if sessions else None, len(s.bars),
             s.raw_sha256, s.fetched_at, "RESEARCH_ONLY", canonical_json(meta), utcnow().isoformat()))
        store.conn.executemany(
            "INSERT INTO staged_bars(series_id,session,open,high,low,close,adj_close,volume,value_traded,source_date_label,flags) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            [(s.series_id, b.session.isoformat(), b.open, b.high, b.low, b.close, b.adj_close, b.volume, b.value_traded,
              b.source_date_label, json.dumps(b.flags)) for b in s.bars])
    return True


def put_issue(store: Store, i: StagedIssue) -> bool:
    with store.tx():
        cur = store.conn.execute(
            "INSERT OR IGNORE INTO staged_issues(issue_id,kind,isin,session,severity,detail,evidence,recorded_at) VALUES (?,?,?,?,?,?,?,?)",
            (i.issue_id, i.kind, i.isin, i.session.isoformat() if i.session else None, i.severity, i.detail,
             canonical_json(i.evidence), utcnow().isoformat()))
    return cur.rowcount == 1


def series_rows(store: Store, isin: str | None = None) -> list[dict[str, Any]]:
    sql, args = "SELECT * FROM staged_series", ()
    if isin:
        sql, args = sql + " WHERE isin=?", (isin,)
    return [dict(r) for r in store.conn.execute(sql + " ORDER BY source, source_symbol", args)]


def bars_of(store: Store, series_id: str) -> list[dict[str, Any]]:
    return [dict(r) for r in store.conn.execute("SELECT * FROM staged_bars WHERE series_id=? ORDER BY session", (series_id,))]


def issues(store: Store, isin: str | None = None, open_only: bool = True) -> list[dict[str, Any]]:
    sql, args = "SELECT * FROM staged_issues WHERE 1=1", []
    if isin:
        sql += " AND isin=?"
        args.append(isin)
    if open_only:
        sql += " AND resolved=0"
    return [dict(r) for r in store.conn.execute(sql + " ORDER BY kind, session", args)]


# --------------------------------------------------------------------------- calendar
@dataclass(frozen=True)
class EgxCalendar:
    """Sun–Thu sessions minus listed holidays. The holiday list is versioned config with its own verification status."""
    holidays: frozenset[date]
    covered_from: date
    covered_to: date
    verification: str
    close_local: time = time(14, 30)
    publish_lag_minutes: int = 60          # completed-session data assumed available this long after the close

    @classmethod
    def load(cls, path: Path | None = None) -> "EgxCalendar":
        path = path or ROOT / "config" / "egx_calendar.csv"
        rows = list(csv.DictReader(path.read_text(encoding="utf-8").splitlines()))
        meta = [r for r in rows if r["kind"] == "coverage"][0]
        hol = frozenset(date.fromisoformat(r["date"]) for r in rows if r["kind"] == "holiday")
        return cls(hol, date.fromisoformat(meta["date"]), date.fromisoformat(meta["until"]), meta["verification"])

    def is_session(self, d: date) -> bool:
        return d.weekday() not in (4, 5) and d not in self.holidays      # Fri=4, Sat=5

    def sessions_between(self, a: date, b: date) -> list[date]:
        out, d = [], a
        while d <= b:
            if self.is_session(d):
                out.append(d)
            d += timedelta(days=1)
        return out

    def last_expected_completed_session(self, now: datetime) -> date:
        local = now.astimezone(CAIRO)
        d = local.date()
        cutoff = (datetime.combine(d, self.close_local, CAIRO) + timedelta(minutes=self.publish_lag_minutes)).time()
        if not (self.is_session(d) and local.time() >= cutoff):
            d -= timedelta(days=1)
        while not self.is_session(d):
            d -= timedelta(days=1)
        return d

    def sessions_behind(self, last: date | None, expected: date) -> int | None:
        if last is None:
            return None
        if last >= expected:
            return 0
        return len(self.sessions_between(last + timedelta(days=1), expected))

    def covers(self, d: date) -> bool:
        return self.covered_from <= d <= self.covered_to


# --------------------------------------------------------------------------- admission
ADMISSION_RULES = (
    "identity: ISIN present and mapped to a dated security version",
    "currency: EGP (no FX conversion)",
    "basis: RAW unadjusted prices with corporate actions sourced separately (UNKNOWN or PROVIDER_ADJUSTED cannot feed raw replay)",
    "fields: close and volume present; missing OHLC stays missing (close-only is flagged)",
    "conflicts: no open BLOCKING issue for the ISIN (date conflict, basis incompatibility, identity)",
    "freshness: latest session within the configured lag of the last expected completed EGX session",
    "permission: source permitted-use review recorded (none recorded in this pilot)",
)


@dataclass
class AdmissionDecision:
    isin: str
    admitted: bool
    best_series: str | None
    last_session: str | None
    sessions_behind: int | None
    reasons: list[str]


def admission_report(store: Store, isins: Iterable[str], *, now: datetime, calendar: EgxCalendar, max_sessions_behind: int = 0,
                     permitted_sources: frozenset[str] = frozenset()) -> list[AdmissionDecision]:
    expected = calendar.last_expected_completed_session(now)
    out = []
    for isin in isins:
        rows = series_rows(store, isin)
        reasons: list[str] = []
        if not rows:
            out.append(AdmissionDecision(isin, False, None, None, None, ["NO_STAGED_DATA"]))
            continue
        best = max(rows, key=lambda r: (r["last_session"] or "", r["source"] == "EGX_PUBLIC_BETA"))
        last = date.fromisoformat(best["last_session"]) if best["last_session"] else None
        behind = calendar.sessions_behind(last, expected)
        if best["currency"] not in ("EGP",):
            reasons.append(f"CURRENCY:{best['currency']}")
        if best["price_basis"] != "RAW":
            reasons.append(f"BASIS:{best['price_basis']}")
        fields = json.loads(best["fields"])
        if not {"close", "volume"} <= set(fields):
            reasons.append("FIELDS:close/volume incomplete")
        elif not {"open", "high", "low"} <= set(fields):
            reasons.append("FIELDS:close-only (no OHLC)")
        blocking = [i for i in issues(store, isin) if i["severity"] == "BLOCKING"]
        reasons += [f"ISSUE:{i['kind']}@{i['session'] or '-'}" for i in blocking]
        if not calendar.covers(expected):
            reasons.append(f"CALENDAR:holidays not covered for {expected}")
        if behind is None or behind > max_sessions_behind:
            reasons.append(f"STALE:{behind} sessions behind expected {expected}")
        if best["source"] not in permitted_sources:
            reasons.append(f"PERMISSION:not recorded for {best['source']}")
        out.append(AdmissionDecision(isin, not reasons, best["series_id"], best["last_session"], behind, reasons))
    return out
