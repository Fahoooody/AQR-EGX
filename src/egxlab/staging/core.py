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
    provenance: dict[str, Any] = field(default_factory=dict)   # acquisition record (capture/attempt ids, URL, times, hashes)
    # Inputs that DERIVED this series from its raw source (determination/parser/mapping versions, staged-row and event hashes).
    # Empty for legacy pilot series. Part of the immutable series identity, so a revised input yields a new derived series.
    derivation: dict[str, Any] = field(default_factory=dict)
    # Where/how this copy was read (e.g. the collector folder). NOT content: excluded from identity and from the duplicate-id
    # payload check; each distinct occurrence is recorded append-only (staged_series_occurrence).
    occurrence: dict[str, Any] = field(default_factory=dict)

    @property
    def raw_key(self) -> str:
        """Raw-source identity: the same raw bytes read as the same field, whatever was derived from them. A derivation that
        names its acquisition (``capture``, quote-derivation/1) keys per capture: identical bytes fetched in two captures
        are two observations, each current; a re-derivation of the same capture supersedes the earlier one."""
        return _raw_key(self.source, self.source_symbol, self.raw_sha256, self.price_field, (self.derivation or {}).get("capture"))

    @property
    def derivation_hash(self) -> str:
        return content_hash(self.derivation) if self.derivation else ""

    @property
    def series_id(self) -> str:
        key = [self.source, self.source_symbol, self.price_basis, self.raw_sha256, self.price_field]
        if self.derivation:
            key.append(self.derivation_hash)
        return "ser_" + content_hash(key)[:20]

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


def _raw_key(source: str, symbol: str, raw_sha256: str, price_field: str, capture: str | None) -> str:
    parts = [source, symbol, raw_sha256, price_field]
    return "|".join(parts + [f"capture={capture}"] if capture else parts)


# --------------------------------------------------------------------------- store
def select_current(store: Store, s: StagedSeries) -> bool:
    """Record ``s`` as the current derived series of its raw source (append-only; no-op when it already is)."""
    row = store.conn.execute("SELECT series_id FROM staged_series_selection WHERE raw_key=? ORDER BY seq DESC LIMIT 1",
                             (s.raw_key,)).fetchone()
    if row and row[0] == s.series_id:
        return False
    with store.tx():
        store.conn.execute("INSERT INTO staged_series_selection(raw_key,series_id,derivation_hash,selected_at) VALUES (?,?,?,?)",
                           (s.raw_key, s.series_id, s.derivation_hash, utcnow().isoformat()))
    return True


def is_current(store: Store, series_row: dict[str, Any]) -> bool:
    """False only for a derived series whose raw source has since been re-derived (an explicit later selection). Series without
    a selection record (legacy pilot imports) are current."""
    payload = json.loads(series_row["payload"])
    raw_key = _raw_key(series_row["source"], series_row["source_symbol"], series_row["raw_sha256"],
                       payload.get("price_field") or "close", (payload.get("derivation") or {}).get("capture"))
    row = store.conn.execute("SELECT series_id FROM staged_series_selection WHERE raw_key=? ORDER BY seq DESC LIMIT 1", (raw_key,)).fetchone()
    return row is None or row[0] == series_row["series_id"]


class StagedSeriesConflict(RuntimeError):
    """A series id already exists with different content: an identity input is missing from the derivation."""


def _bar_tuples(bars: Iterable[Any]) -> list[list[Any]]:
    out = []
    for b in bars:
        d = b if isinstance(b, dict) else {**asdict(b), "session": b.session.isoformat(), "flags": json.dumps(b.flags)}
        out.append([d["session"], d["open"], d["high"], d["low"], d["close"], d["adj_close"], d["volume"], d["value_traded"],
                    d["source_date_label"], d["flags"]])
    return sorted(out, key=lambda x: x[0])


def _content(meta: dict[str, Any]) -> Any:
    """Series metadata without the occurrence record, in canonical (JSON round-trip) form."""
    return json.loads(canonical_json({k: v for k, v in meta.items() if k != "occurrence"}))


def _record_occurrence(store: Store, s: StagedSeries) -> None:
    if not s.occurrence:
        return
    with store.tx():
        store.conn.execute("INSERT OR IGNORE INTO staged_series_occurrence(series_id,occurrence_hash,occurrence,recorded_at) VALUES (?,?,?,?)",
                           (s.series_id, content_hash(s.occurrence), canonical_json(s.occurrence), utcnow().isoformat()))


def put_series(store: Store, s: StagedSeries) -> bool:
    """Append a staged series and its bars. Idempotent by series id (source, symbol, basis, raw hash and, when present, the
    derivation hash). A series with a derivation also becomes the CURRENT derivative of its raw source (selection is
    recorded even when the series already existed, e.g. after reverting to an earlier determination).

    An existing id must carry IDENTICAL content (metadata other than the occurrence record, and every bar); otherwise
    ``StagedSeriesConflict`` is raised and nothing is written: a different effective payload is never silently dropped."""
    meta = {k: v for k, v in asdict(s).items() if k != "bars"}
    row = store.conn.execute("SELECT payload FROM staged_series WHERE series_id=?", (s.series_id,)).fetchone()
    if row:
        old = json.loads(row[0])
        if _content(old) != _content(meta) or _bar_tuples(bars_of(store, s.series_id)) != _bar_tuples(s.bars):
            diff = sorted(k for k in set(_content(old)) | set(_content(meta)) if _content(old).get(k) != _content(meta).get(k))
            raise StagedSeriesConflict(f"{s.series_id} ({s.source}:{s.source_symbol}) already staged with different content "
                                       f"(fields: {', '.join(diff) or 'bars'}); a derivation input is missing from its identity")
        _record_occurrence(store, s)
        if s.derivation:
            select_current(store, s)
        return False
    sessions = sorted(b.session for b in s.bars)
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
    _record_occurrence(store, s)
    if s.derivation:
        select_current(store, s)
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


def issue_applies(issue: dict[str, Any], series_id: str | None) -> bool:
    """An issue whose evidence names ``series_ids`` concerns only those series; any other issue concerns the whole ISIN."""
    scoped = json.loads(issue["evidence"]).get("series_ids") if issue.get("evidence") else None
    return not scoped or series_id in scoped


def issues(store: Store, isin: str | None = None, open_only: bool = True) -> list[dict[str, Any]]:
    sql, args = "SELECT * FROM staged_issues WHERE 1=1", []
    if isin:
        sql += " AND isin=?"
        args.append(isin)
    if open_only:
        sql += " AND resolved=0"
    return [dict(r) for r in store.conn.execute(sql + " ORDER BY kind, session", args)]


@dataclass(frozen=True)
class SessionHours:
    """Trading-session hours (Africa/Cairo local time) for a given EGX date."""
    open_local: time
    close_local: time
    schedule_kind: str = "REGULAR_HOURS"
    verification: str = "UNVERIFIED"
    notice_ref: str = ""


def _parse_hhmm(raw: str, *, field: str = "time") -> time:
    txt = str(raw or "").strip()
    if ":" not in txt:
        raise ValueError(f"invalid {field} {raw!r}: expected HH:MM")
    try:
        hh, mm = txt.split(":", 1)
        return time(int(hh), int(mm))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"invalid {field} {raw!r}: expected HH:MM") from exc


def _load_session_hours_windows(path: Path | None = None) -> tuple[tuple[date, date, SessionHours], ...]:
    p = path or (ROOT / "config" / "egx_session_hours.csv")
    if not p.is_file():
        return ()
    out: list[tuple[date, date, SessionHours]] = []
    for r in csv.DictReader(p.read_text(encoding="utf-8").splitlines()):
        try:
            d0 = date.fromisoformat(str(r.get("date") or "").strip())
            d1 = date.fromisoformat(str(r.get("until") or r["date"]).strip())
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"session_hours CSV {p} contains invalid date: {r!r}") from exc
        if d0 > d1:
            raise ValueError(f"session_hours CSV {p} has inverted range {d0} > {d1}")
        sh = SessionHours(
            open_local=_parse_hhmm(r.get("open_local", ""), field="open_local"),
            close_local=_parse_hhmm(r.get("close_local", ""), field="close_local"),
            schedule_kind=str(r.get("schedule_kind") or "SPECIAL_HOURS").strip() or "SPECIAL_HOURS",
            verification=str(r.get("verification") or "UNVERIFIED").strip() or "UNVERIFIED",
            notice_ref=str(r.get("notice_ref") or "").strip(),
        )
        out.append((d0, d1, sh))
    return tuple(out)


# --------------------------------------------------------------------------- calendar
@dataclass(frozen=True)
class EgxCalendar:
    """Sun–Thu sessions minus listed holidays. The holiday list is versioned config with its own verification status.

    ``uncertain`` dates have conflicting evidence (e.g. a public holiday moved by the government without an exchange
    notice). They are counted as weekdays like any other, but every session count that touches one, and every count
    made while the calendar itself is not VERIFIED, is labelled PROVISIONAL."""
    holidays: frozenset[date]
    covered_from: date
    covered_to: date
    verification: str
    uncertain: frozenset[date] = frozenset()
    open_local: time = time(10, 0)
    close_local: time = time(14, 30)
    publish_lag_minutes: int = 60          # completed-session data assumed available this long after the close
    hours_windows: tuple[tuple[date, date, SessionHours], ...] = ()

    @classmethod
    def load(cls, path: Path | None = None, *, hours_path: Path | None = None) -> "EgxCalendar":
        path = path or ROOT / "config" / "egx_calendar.csv"
        rows = list(csv.DictReader(path.read_text(encoding="utf-8").splitlines()))
        from egxlab.staging.admission_evidence import calendar_coverage, calendar_status

        covered_from, covered_to = calendar_coverage(rows)
        try:
            hol_set: set[date] = set()
            for r in rows:
                if r["kind"] not in ("holiday", "exceptional_closure"):
                    continue
                d0 = date.fromisoformat(r["date"])
                until_raw = str(r.get("until") or "").strip()
                d1 = date.fromisoformat(until_raw) if until_raw else d0
                if d0 > d1:
                    raise ValueError(f"inverted closure range {d0} > {d1}")
                cur = d0
                while cur <= d1:
                    hol_set.add(cur)
                    cur += timedelta(days=1)
            hol = frozenset(hol_set)
            unc = frozenset(date.fromisoformat(r["date"]) for r in rows if r["kind"] == "uncertain")
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("calendar contains an invalid holiday or uncertain date") from exc
        status, _ = calendar_status(rows)          # derived from EVERY row, not the header's own claim
        # Inline dated session_hours notices take precedence ahead of provisional config/egx_session_hours.csv windows
        inline_windows: list[tuple[date, date, SessionHours]] = []
        import re as _re
        for r in rows:
            if r.get("kind") != "session_hours":
                continue
            try:
                d0 = date.fromisoformat(str(r.get("date") or "").strip())
                d1 = date.fromisoformat(str(r.get("until") or r["date"]).strip())
            except (TypeError, ValueError) as exc:
                raise ValueError(f"calendar contains invalid session_hours date: {r!r}") from exc
            if d0 > d1:
                raise ValueError(f"calendar session_hours has inverted range {d0} > {d1}")
            open_raw = str(r.get("open_local") or "").strip()
            close_raw = str(r.get("close_local") or "").strip()
            if not (open_raw and close_raw):
                m_hh = _re.search(r"(\d{1,2}:\d{2})\s*[-–]\s*(\d{1,2}:\d{2})", str(r.get("note") or ""))
                if not m_hh:
                    raise ValueError(f"session_hours row {r!r} missing HH:MM-HH:MM hours")
                open_raw, close_raw = m_hh.group(1), m_hh.group(2)
            inline_windows.append((
                d0,
                d1,
                SessionHours(
                    open_local=_parse_hhmm(open_raw, field="open_local"),
                    close_local=_parse_hhmm(close_raw, field="close_local"),
                    schedule_kind="NOTICE_HOURS",
                    verification=str(r.get("verification") or "UNVERIFIED").strip() or "UNVERIFIED",
                    notice_ref=str(r.get("primary_source") or r.get("source") or "").strip(),
                ),
            ))
        default_windows = list(_load_session_hours_windows(hours_path) if hours_path is not None or path == ROOT / "config" / "egx_calendar.csv" else ())
        windows = tuple(inline_windows + default_windows)
        return cls(hol, covered_from, covered_to, status, unc, hours_windows=windows)

    def session_hours(self, d: date) -> SessionHours:
        """Return effective (open_local, close_local) in Africa/Cairo for date ``d``, accounting for Ramadan/special notices."""
        for start, end, spec in self.hours_windows:
            if start <= d <= end:
                return spec
        return SessionHours(
            open_local=self.open_local,
            close_local=self.close_local,
            schedule_kind="REGULAR_HOURS",
            verification=self.verification,
        )

    def fingerprint(self) -> dict[str, Any]:
        """Every calendar input that can change a session count (for derivation identity)."""
        return {"holidays": sorted(d.isoformat() for d in self.holidays), "uncertain": sorted(d.isoformat() for d in self.uncertain),
                "covered_from": self.covered_from.isoformat(), "covered_to": self.covered_to.isoformat(), "verification": self.verification,
                "weekend": "Fri,Sat"}

    def is_session(self, d: date) -> bool:
        return d.weekday() not in (4, 5) and d not in self.holidays      # Fri=4, Sat=5

    def next_session(self, d: date) -> date:
        """The first session after ``d`` under this calendar (uncertain dates count as sessions; see provisional_reasons)."""
        n = d + timedelta(days=1)
        while not self.is_session(n):
            n += timedelta(days=1)
        return n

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
        close_t = self.session_hours(d).close_local
        cutoff = (datetime.combine(d, close_t, CAIRO) + timedelta(minutes=self.publish_lag_minutes)).time()
        if not (self.is_session(d) and local.time() >= cutoff):
            d -= timedelta(days=1)
        while not self.is_session(d):
            d -= timedelta(days=1)
        return d

    def sessions_behind(self, last: date | None, expected: date) -> int | None:
        """Sessions after ``last`` up to ``expected``. ``None`` when unknown or when ``last`` is a future label (after the
        expected session): a future label is an anomaly to report, never "0 behind"."""
        if last is None or last > expected:
            return None
        if last == expected:
            return 0
        return len(self.sessions_between(last + timedelta(days=1), expected))

    def provisional_reasons(self, a: date | None, b: date) -> list[str]:
        """Why a session count over [a, b] is PROVISIONAL (empty list = the count rests on a verified calendar)."""
        out = []
        if self.verification != "VERIFIED":
            out.append(f"calendar {self.verification}")
        lo = a if a is not None and a <= b else b
        if not self.covers(lo) or not self.covers(b):
            out.append(f"outside calendar coverage ({self.covered_from} through {self.covered_to})")
        touched = sorted(d for d in self.uncertain if lo <= d <= b)
        if touched:
            out.append("uncertain session status on " + ", ".join(d.isoformat() for d in touched))
        return out

    def covers(self, d: date) -> bool:
        return self.covered_from <= d <= self.covered_to


def calendar_rollover_health(
    as_of: date | None = None,
    *,
    calendar: EgxCalendar | None = None,
    warn_days: int = 60,
) -> dict[str, Any]:
    """Assess rolling annual coverage horizon and special trading-hour notices as of ``as_of``."""
    day = as_of or datetime.now(CAIRO).date()
    cal = calendar or EgxCalendar.load()
    days_remaining = (cal.covered_to - day).days
    hours_today = cal.session_hours(day)
    if not cal.covers(day):
        state = "OUTSIDE_COVERAGE"
    elif days_remaining < warn_days:
        state = "RENEW_SOON"
    else:
        state = "COVERED"
    return {
        "as_of": day.isoformat(),
        "covered_from": cal.covered_from.isoformat(),
        "covered_to": cal.covered_to.isoformat(),
        "days_remaining": days_remaining,
        "coverage_state": state,
        "needs_rollover_warning": days_remaining < warn_days,
        "verification": cal.verification,
        "special_hours_count": len(cal.hours_windows),
        "session_hours_today": {
            "open_local": hours_today.open_local.strftime("%H:%M"),
            "close_local": hours_today.close_local.strftime("%H:%M"),
            "schedule_kind": hours_today.schedule_kind,
            "verification": hours_today.verification,
            "notice_ref": hours_today.notice_ref,
        },
    }


def append_rolling_coverage_year(
    calendar_csv: Path,
    year: int,
    *,
    note: str = "Planning-only provisional Sun-Thu weekday coverage pending official EGX annual notices.",
    source: str = "",
) -> bool:
    """Append next contiguous annual ``coverage`` row (YYYY-01-01..YYYY-12-31, UNVERIFIED) idempotently."""
    import io

    path = Path(calendar_csv)
    rows = list(csv.DictReader(path.read_text(encoding="utf-8").splitlines()))
    fields = list(rows[0].keys()) if rows else ["kind", "date", "until", "verification", "source", "note", "primary_source"]
    target_start = f"{year:04d}-01-01"
    target_end = f"{year:04d}-12-31"
    if any(r.get("kind") == "coverage" and r.get("date") == target_start and r.get("until") == target_end for r in rows):
        return False
    from egxlab.staging.admission_evidence import calendar_coverage

    _from, current_to = calendar_coverage(rows)
    if date(year, 1, 1) != current_to + timedelta(days=1):
        raise ValueError(f"cannot append non-contiguous coverage year {year}: expected start {current_to + timedelta(days=1)}")
    rows.append({
        "kind": "coverage",
        "date": target_start,
        "until": target_end,
        "verification": "UNVERIFIED",
        "source": source,
        "note": note,
        "primary_source": "",
    })
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=fields, lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({k: r.get(k, "") for k in fields})
    path.write_text(buf.getvalue(), encoding="utf-8")
    return True


# --------------------------------------------------------------------------- admission
ADMISSION_RULES = (
    "identity: ISIN present and mapped to a dated security version",
    "currency: EGP (no FX conversion)",
    "basis: RAW unadjusted prices with corporate actions sourced separately (UNKNOWN or PROVIDER_ADJUSTED cannot feed raw replay)",
    "fields: close and volume present; missing OHLC stays missing (close-only is flagged)",
    "conflicts: no open BLOCKING issue for the ISIN (date conflict, basis incompatibility, identity)",
    "freshness: latest session within the configured lag of the last expected completed EGX session; no future labels",
    "calendar: VERIFIED holiday calendar covering the expected session (otherwise counts are PROVISIONAL and block)",
    "raw evidence: the series' raw payload re-hashed and matched (raw_verified)",
    "identity: dated REAL security versions with source evidence covering every staged session of the series",
    "permission: the owner's recorded PERMITTED decision for recommendation use (config/source_permissions.csv)",
)


@dataclass
class AdmissionDecision:
    isin: str
    admitted: bool
    best_series: str | None
    last_session: str | None
    sessions_behind: int | None
    reasons: list[str]
    provisional: list[str] = field(default_factory=list)     # why sessions_behind is only provisional


def _identity_gap(store: Store, isin: str, first: str | None, last: str | None) -> str | None:
    """None when dated REAL security versions with source evidence cover every session from ``first`` to ``last``."""
    if not first or not last:
        return "series has no sessions"
    rows = store.conn.execute("SELECT valid_from, valid_to, origin, payload FROM security_versions WHERE isin=? ORDER BY valid_from",
                              (isin,)).fetchall()
    vs = [(r[0], r[1], json.loads(r[3]).get("observation_id")) for r in rows if r[2] == "REAL"]
    if not vs:
        return f"no dated REAL security version for {isin}"
    cursor = first
    for vf, vt, obs in vs:
        if vf > cursor:
            break                                        # gap before this version starts
        if vt is not None and vt <= cursor:
            continue
        if not obs:
            return f"security version from {vf} has no source evidence (observation_id)"
        if vt is None or vt > last:
            return None
        cursor = vt
    return f"no dated identity evidence covering {cursor} (series {first}..{last}; versions start {vs[0][0]})"


def admission_report(store: Store, isins: Iterable[str], *, now: datetime, calendar: EgxCalendar, max_sessions_behind: int = 0,
                     permitted_sources: frozenset[str] | None = None) -> list[AdmissionDecision]:
    """``permitted_sources=None`` reads the owner's permitted-use registry (``config/source_permissions.csv``)."""
    if permitted_sources is None:
        from egxlab.staging.admission_evidence import permitted_for_recommendation
        permitted_sources = permitted_for_recommendation()
    expected = calendar.last_expected_completed_session(now)
    out = []
    for isin in isins:
        rows = series_rows(store, isin)
        if not rows:
            out.append(AdmissionDecision(isin, False, None, None, None, ["NO_STAGED_DATA"]))
            continue
        # Every dated series is evaluated; the candidate is the one with the fewest blocking reasons (then the latest, then
        # the exchange's own route). A quote snapshot is never the candidate while a dated history exists (unverified label).
        rows = [r for r in rows if is_current(store, r)] or rows          # superseded derivatives never compete
        hist = [r for r in rows if r["source"] != "EGX_PUBLIC_BETA_QUOTE"] or rows
        evaluated = [(_series_reasons(store, isin, r, calendar, expected, max_sessions_behind, permitted_sources), r) for r in hist]
        evaluated.sort(key=lambda e: e[1]["source"] != "EGX_PUBLIC_BETA")
        evaluated.sort(key=lambda e: e[1]["last_session"] or "", reverse=True)
        evaluated.sort(key=lambda e: len(e[0][0]))                       # stable: fewest reasons, then latest, then EGX route
        (reasons, prov, behind), best = evaluated[0]
        out.append(AdmissionDecision(isin, not reasons, best["series_id"], best["last_session"], behind, reasons, prov))
    return out


def basis_superseded(series_row: dict[str, Any]) -> str | None:
    """A series staged under a basis determination version that is no longer current must be re-staged (re-tested) before
    its basis is relied on; returns the reason, or None."""
    prov = json.loads(series_row["payload"]).get("provenance") or {}
    ver = prov.get("basis_version")
    if not ver:
        return None
    from egxlab.staging.collection import load_basis
    cur = load_basis().get(series_row["source"], {}).get("version")
    return None if cur == ver else f"determination {ver} superseded by {cur}; re-import to re-test"


def _series_reasons(store: Store, isin: str, best: dict[str, Any], calendar: EgxCalendar, expected: date, max_sessions_behind: int,
                    permitted_sources: frozenset[str]) -> tuple[list[str], list[str], int | None]:
    """Blocking reasons for admitting ``best`` (one staged series of ``isin``), the provisional-count reasons, sessions behind."""
    reasons: list[str] = []
    last = date.fromisoformat(best["last_session"]) if best["last_session"] else None
    behind = calendar.sessions_behind(last, expected)
    if best["currency"] not in ("EGP",):
        reasons.append(f"CURRENCY:{best['currency']}")
    if best["price_basis"] != "RAW":
        reasons.append(f"BASIS:{best['price_basis']}")
    sup = basis_superseded(best)
    if sup:
        reasons.append(f"BASIS:{sup}")
    fields = json.loads(best["fields"])
    if not {"close", "volume"} <= set(fields):
        reasons.append("FIELDS:close/volume incomplete")
    elif not {"open", "high", "low"} <= set(fields):
        reasons.append("FIELDS:close-only (no OHLC)")
    blocking = [i for i in issues(store, isin) if i["severity"] == "BLOCKING" and issue_applies(i, best["series_id"])]
    reasons += [f"ISSUE:{i['kind']}@{i['session'] or '-'}" for i in blocking]
    if not calendar.covers(expected):
        reasons.append(f"CALENDAR:holidays not covered for {expected}")
    if last is not None and last < expected and not calendar.covers(last):
        reasons.append(f"CALENDAR:latest price session {last} is outside coverage")
    if calendar.verification != "VERIFIED":
        reasons.append(f"CALENDAR_UNVERIFIED:{calendar.verification}")
    prov = calendar.provisional_reasons(last, expected)
    if last is not None and last > expected:
        reasons.append(f"FUTURE_SESSION:{last} is after the expected completed session {expected}")
    elif behind is None or behind > max_sessions_behind:
        reasons.append(f"STALE:{behind} sessions behind expected {expected}" + (" (PROVISIONAL)" if prov else ""))
    if json.loads(best["payload"]).get("raw_verified") is not True:
        reasons.append("RAW_UNVERIFIED:raw payload not re-hashed against its recorded sha256")
    parse = (json.loads(best["payload"]).get("provenance") or {}).get("parse_check")
    if parse is not None and parse.get("status") != "MATCH":
        reasons.append(f"PARSE_UNVERIFIED:staged rows not reconciled with the raw payload ({parse.get('status')})")
    if not is_current(store, best):
        reasons.append("DERIVATIVE_SUPERSEDED:a newer derivation of the same raw source is current")
    ident = _identity_gap(store, isin, best["first_session"], best["last_session"])
    if ident:
        reasons.append(f"IDENTITY:{ident}")
    if best["source"] not in permitted_sources:
        reasons.append(f"PERMISSION:not recorded for {best['source']}")
    return reasons, prov, behind
