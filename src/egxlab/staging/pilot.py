"""Import of the owner's EGX data pilot package into source staging (RESEARCH_ONLY, never admitted).

Everything here is offline. Rules that matter for financial integrity:

* Missing fields stay missing (EGX history is close+volume only; open/high/low are never filled).
* Nothing is merged across sources and nothing is converted (USD instruments stay USD).
* Provider adjusted close is kept in ``adj_close`` and never mixed into ``close``.
* The EGX quote snapshot is labelled 2026-10-04 but was written 2026-10-05 15:35, so which session it describes is an
  unresolved BLOCKING issue; a quote is never used to fill or replace a history close.
* Kaggle zips are read in memory with ``zipfile`` only; no member is ever extracted to disk or executed.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Iterable

from egxlab import contracts as C
from egxlab.db.store import Store
from egxlab.identity.master import add_version
from egxlab.staging.core import (CAIRO, EgxCalendar, StagedBar, StagedIssue, StagedSeries, admission_report, put_issue,
                                 put_series, series_rows)

SRC_HISTORY = "EGX_PUBLIC_BETA"
SRC_QUOTE = "EGX_PUBLIC_BETA_QUOTE"
SRC_YAHOO = "YAHOO_CHART"
OHLC_TOL = Decimal("1e-6")
BASIS_TOL = Decimal("0.005")
MAX_MEMBER_BYTES = 128 * 1024 * 1024          # refuse to read absurdly large zip members into memory
EXAMPLE_CAP = 5
NOT_EXECUTED = "NOT_EXECUTED"
_DATA_EXT = {".csv"}
_DOC_EXT = {".md", ".txt", ".json", ".license", ".licence", ""}


# --------------------------------------------------------------------------- small helpers
def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def _sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _clean(x: Any) -> str | None:
    """Source value as a string, or None when absent. No filling, no coercion of real values."""
    if x is None:
        return None
    s = str(x).strip()
    if s == "" or s.lower() in ("nan", "null", "none"):
        return None
    return s


def _num(x: Any) -> str | None:
    """Like _clean, but also None for anything that is not a finite number."""
    s = _clean(x)
    if s is None:
        return None
    try:
        return s if Decimal(s).is_finite() else None
    except InvalidOperation:
        return None


def _fnum(x: Any) -> str | None:
    """JSON number -> str (floats keep their full repr; integral floats print as integers for volumes)."""
    if x is None:
        return None
    return _num(repr(x) if isinstance(x, float) else x)


def _vol(x: Any) -> str | None:
    if x is None:
        return None
    if isinstance(x, float) and x.is_integer():
        return str(int(x))
    return _num(x)


def _ccy(curr_short: str | None) -> str | None:
    return {"L.E": "EGP", "US$": "USD"}.get((curr_short or "").strip())


def _ticker(reuters: str) -> str:
    return reuters[:-3] if reuters.upper().endswith(".CA") else reuters


def ohlc_violation(b: StagedBar) -> bool:
    """True when open or close lies outside [low, high] by more than a 1e-6 relative tolerance."""
    try:
        o, h, l_, c = (Decimal(x) for x in (b.open, b.high, b.low, b.close))  # type: ignore[arg-type]
    except (InvalidOperation, TypeError):
        return False
    hi, lo = h + abs(h) * OHLC_TOL, l_ - abs(l_) * OHLC_TOL
    return any(v > hi or v < lo for v in (o, c))


class _Rejects:
    def __init__(self) -> None:
        self.by_reason: Counter[str] = Counter()
        self.examples: dict[str, list[str]] = defaultdict(list)

    def add(self, reason: str, example: str = "") -> None:
        self.by_reason[reason] += 1
        if example and len(self.examples[reason]) < EXAMPLE_CAP:
            self.examples[reason].append(example)

    def as_dict(self) -> dict[str, Any]:
        return {"by_reason": dict(self.by_reason), "examples": {k: v for k, v in self.examples.items()}}


def _put_bar(bars: dict[date, StagedBar], b: StagedBar, rej: _Rejects, where: str) -> None:
    if b.session in bars:
        rej.add("duplicate_session", f"{where} {b.session}")      # keep the first, never overwrite
        return
    if ohlc_violation(b):
        b.flags.append("OHLC_RANGE")
    bars[b.session] = b


@dataclass
class _Parsed:
    series: StagedSeries
    issues: list[StagedIssue] = field(default_factory=list)


def _ohlc_issue(s: StagedSeries) -> StagedIssue | None:
    n = sum(1 for b in s.bars if "OHLC_RANGE" in b.flags)
    if not n:
        return None
    return StagedIssue("OHLC_INCONSISTENT", "WARNING", f"{n} of {len(s.bars)} bars have open/close outside [low, high] in {s.source}:{s.source_symbol}",
                       {"source": s.source, "symbol": s.source_symbol, "raw_sha256": s.raw_sha256, "n_flagged": n, "n_bars": len(s.bars),
                        "tolerance": "1e-6 relative"}, s.isin)


# --------------------------------------------------------------------------- snapshot + history (EGX)
@dataclass
class _Snapshot:
    capture: Path
    rows: list[dict[str, str]]                 # current_market_observations.csv
    mapping: list[dict[str, str]]              # current_security_mapping.csv (identity only)


def _snapshots(pilot_dir: Path) -> list[_Snapshot]:
    out = []
    for d in sorted((pilot_dir / "captures").glob("*")):
        obs, mp = d / "current_market_observations.csv", d / "current_security_mapping.csv"
        if obs.exists():
            out.append(_Snapshot(d, _read_csv(obs), _read_csv(mp) if mp.exists() else []))
    return out


def _identity_rows(pilot_dir: Path) -> list[dict[str, str]]:
    """One row per ISIN from the current snapshot (mapping file preferred, quote rows otherwise)."""
    rows: dict[str, dict[str, str]] = {}
    for sn in _snapshots(pilot_dir):
        obs = {r["isin"]: r for r in sn.rows}
        for r in (sn.mapping or sn.rows):
            merged = dict(obs.get(r["isin"], {}))
            merged.update(r)
            rows[r["isin"]] = merged
    return list(rows.values())


def _ticker_map(rows: Iterable[dict[str, str]]) -> dict[str, str]:
    """Ticker (reuters without .CA) -> ISIN, only when unambiguous."""
    seen: dict[str, set[str]] = defaultdict(set)
    for r in rows:
        seen[_ticker(r["reuters"])].add(r["isin"])
    return {t: next(iter(v)) for t, v in seen.items() if len(v) == 1}


def _verify_raw(capture: Path, sha: str) -> tuple[bool, dict[str, Any]]:
    p = capture / "raw" / f"{sha}.json"
    if not p.exists():
        return False, {"file": f"raw/{sha}.json", "expected": sha, "actual": None, "status": "RAW_NOT_MIRRORED"}
    actual = _sha256_file(p)
    return actual == sha, {"file": f"raw/{sha}.json", "expected": sha, "actual": actual, "status": "OK" if actual == sha else "MISMATCH"}


_RAW_FIELDS = {"closePrice": "closePrice", "openPrice": "openPrice", "high": "high", "low": "low", "volume": "volume", "value": "value",
               "lastTradeDate": "lastTradeDate", "writeTime": "writeTime", "currShort": "currShort", "reuters": "reuters"}


def _raw_quote_records(capture: Path, sha: str) -> dict[str, dict[str, Any]] | None:
    """isin -> record from a mirrored, hash-verified market-watch page (None if the page is absent)."""
    p = capture / "raw" / f"{sha}.json"
    if not p.exists():
        return None
    doc = json.loads(p.read_bytes().decode("utf-8"))
    recs = ((doc.get("data") or {}).get("data")) or []
    return {r["isin"]: r for r in recs if r.get("isin")}


def _same(a: Any, b: Any) -> bool:
    if a in (None, "") and b in (None, ""):
        return True
    try:
        return Decimal(str(a)) == Decimal(str(b))
    except (InvalidOperation, ValueError):
        return str(a).strip() == str(b).strip()


def _raw_parse_mismatches(row: dict[str, str], rec: dict[str, Any] | None) -> list[str]:
    """Fields where the owner's parsed CSV row differs from the raw page record (parsing must be reproducible)."""
    if rec is None:
        return ["isin absent from raw page"]
    return [f"{k}: csv={row.get(k)!r} raw={rec.get(v)!r}" for k, v in _RAW_FIELDS.items() if not _same(row.get(k), rec.get(v))]


def _label_date(s: str | None) -> date | None:
    try:
        return date.fromisoformat((s or "")[:10])
    except ValueError:
        return None


def _parse_quotes(sn: _Snapshot, rej: _Rejects, raw_checks: dict[str, dict[str, Any]]) -> list[_Parsed]:
    out = []
    ok_by_sha: dict[str, bool] = {}
    raw_by_sha: dict[str, dict[str, dict[str, Any]] | None] = {}
    for r in sn.rows:
        sha = r.get("raw_sha256", "")
        if sha not in ok_by_sha:
            ok_by_sha[sha], raw_checks[f"{sn.capture.name}/{sha}"] = _verify_raw(sn.capture, sha)
            raw_by_sha[sha] = _raw_quote_records(sn.capture, sha) if ok_by_sha[sha] else None
        ccy = _ccy(r.get("currShort"))
        d = _label_date(r.get("lastTradeDate"))
        if ccy is None:
            rej.add("quote:unknown_currency", f"{r.get('isin')} currShort={r.get('currShort')!r}")
            continue
        if d is None:
            rej.add("quote:unparseable_lastTradeDate", f"{r.get('isin')} {r.get('lastTradeDate')!r}")
            continue
        close = _num(r.get("closePrice"))
        if close is None:
            rej.add("quote:missing_closePrice", f"{r.get('isin')}")      # lastPrice is never substituted
            continue
        label = f"lastTradeDate={r.get('lastTradeDate')};writeTime={r.get('writeTime')}"
        bar = StagedBar(d, close, _vol(_clean(r.get("volume"))), _num(r.get("openPrice")), _num(r.get("high")), _num(r.get("low")),
                        value_traded=_num(r.get("value")), source_date_label=label)
        if ohlc_violation(bar):
            bar.flags.append("OHLC_RANGE")
        s = StagedSeries(SRC_QUOTE, r["reuters"], r["isin"], ccy, "UNKNOWN", sha, r.get("fetched_at_utc") or None, [bar],
                         basis_evidence="provider does not state adjustment basis; single current-quote bar",
                         price_field="closePrice", source_url=r.get("source_url") or None, raw_verified=ok_by_sha[sha],
                         notes=["current market-watch snapshot, not a historical bar", "lastPrice is not used as a close",
                                f"raw page file {'verified' if ok_by_sha[sha] else 'not mirrored/verified'} in this package"],
                         provenance={"prevClose": _num(r.get("prevClose")), "trades": _clean(r.get("trades")), "writeTime": r.get("writeTime")})
        iss = []
        if ok_by_sha[sha]:
            mism = _raw_parse_mismatches(r, (raw_by_sha[sha] or {}).get(r["isin"]))
            s.notes.append("parsed values re-checked against the raw page" if not mism else "parsed values DIFFER from the raw page")
            if mism:
                iss.append(StagedIssue("RAW_PARSE_MISMATCH", "BLOCKING", f"snapshot CSV row differs from raw page {sha[:12]}…: " + "; ".join(mism),
                                       {"raw_sha256": sha, "mismatches": mism}, r["isin"], d))
        wt = r.get("writeTime") or ""
        wdate = None
        try:
            wdate = datetime.strptime(wt, "%Y%m%d%H%M")
        except ValueError:
            pass
        if wdate is None or wdate.date() != d or (r.get("date_status") or "").upper().startswith("UNVERIFIED"):
            iss.append(StagedIssue(
                "SESSION_LABEL_UNVERIFIED", "BLOCKING",
                f"snapshot labelled {d} but writeTime {wt} (timezone unstated) is after that session; which session the quote describes is unresolved",
                {"series_ids": [s.series_id], "lastTradeDate": r.get("lastTradeDate"), "writeTime": wt,
                 "writeTime_parsed": wdate.isoformat(timespec="minutes") if wdate else None, "source_date_status": r.get("date_status"),
                 "fetched_at": r.get("fetched_at_utc"), "raw_sha256": sha}, r["isin"], d))
        oi = _ohlc_issue(s)
        if oi:
            iss.append(oi)
        out.append(_Parsed(s, iss))
    return out


def _route_basis() -> tuple[str, str, dict[str, Any]]:
    """(basis, evidence, provenance) for a pilot EGX history. The series stays UNKNOWN: the route's determination holds only
    event-specific evidence (egxlab.staging.collection.basis_from_tests), which the pilot import does not run."""
    try:
        from egxlab.staging.collection import load_basis
        det = load_basis().get(SRC_HISTORY, {})
    except (OSError, ValueError):
        det = {}
    if det.get("status") == "EMPIRICAL_EVENT_EVIDENCE":
        return ("UNKNOWN", f"ROUTE_INFERRED under determination {det.get('version')} (series not tested)",
                {"basis_status": "ROUTE_INFERRED", "basis_version": det.get("version")})
    return "UNKNOWN", "provider does not state adjustment basis", {"basis_status": "NO_DETERMINATION"}


def _parse_histories(sn: _Snapshot, ident: dict[str, dict[str, str]], rej: _Rejects, raw_checks: dict[str, dict[str, Any]]) -> list[_Parsed]:
    out = []
    for f in sorted(sn.capture.glob("history_*.csv")):
        groups: dict[str, list[dict[str, str]]] = defaultdict(list)
        for r in _read_csv(f):
            groups[(r.get("raw_sha256") or "").strip()].append(r)
        for sha, rows in groups.items():
            first = rows[0]
            isin = first["isin"].strip()
            ok, chk = _verify_raw(sn.capture, sha)
            raw_checks[f"{sn.capture.name}/{f.name}"] = chk
            idr = ident.get(isin)
            ccy = _ccy(idr.get("currShort")) if idr else None
            symbol = idr["reuters"] if idr else isin
            bars: dict[date, StagedBar] = {}
            for r in rows:
                d = _label_date(r.get("session_date"))
                close = _num(r.get("close"))
                if d is None or close is None:
                    rej.add("history:bad_date_or_close", f"{f.name} {r.get('session_date')!r} close={r.get('close')!r}")
                    continue
                _put_bar(bars, StagedBar(d, close, _vol(_clean(r.get("volume"))), _num(r.get("open")), _num(r.get("high")), _num(r.get("low")),
                                         source_date_label=f"session_date={r.get('session_date')};source_trade_date={r.get('source_trade_date')}"),
                         rej, f.name)
            if not bars:
                rej.add("history:no_usable_rows", f.name)
                continue
            det = _route_basis()
            s = StagedSeries(SRC_HISTORY, symbol, isin, ccy, det[0], sha, first.get("fetched_at_utc") or None, list(bars.values()),
                             basis_evidence=det[1], price_field="close", provenance=det[2],
                             derivation={"importer": "pilot-1", "determination_version": det[2].get("basis_version")},
                             source_url=first.get("source_url") or None, raw_verified=ok,
                             notes=[f"price-volume-points history keyed by ISIN; file {f.name}", "close and volume only; open/high/low not provided"])
            iss = []
            if chk["status"] == "MISMATCH":
                iss.append(StagedIssue("RAW_HASH_MISMATCH", "BLOCKING", f"mirrored raw file does not hash to the recorded sha256 for {f.name}",
                                       chk, isin))
            out.append(_Parsed(s, iss))
    return out


# --------------------------------------------------------------------------- Yahoo chart
def parse_yahoo(doc: dict[str, Any], *, isin: str, fetched_at: str | None, source_url: str | None, raw_sha256: str,
                raw_verified: bool, rej: _Rejects | None = None) -> _Parsed | None:
    """Yahoo v8 chart JSON -> staged series. Null rows, the latest row and ``meta`` quote fields are never staged as prices."""
    rej = rej if rej is not None else _Rejects()
    res = ((doc.get("chart") or {}).get("result") or [None])[0]
    if not res:
        rej.add("yahoo:no_result", str(doc.get("chart", {}).get("error")))
        return None
    meta = res.get("meta") or {}
    symbol = meta.get("symbol") or ""
    if meta.get("dataGranularity") != "1d":
        rej.add("yahoo:granularity_not_1d", f"{symbol} dataGranularity={meta.get('dataGranularity')!r}")
        return None
    ts = res.get("timestamp") or []
    q = ((res.get("indicators") or {}).get("quote") or [{}])[0]
    adj = (((res.get("indicators") or {}).get("adjclose") or [{}])[0]).get("adjclose") or [None] * len(ts)
    cols = {k: q.get(k) or [] for k in ("open", "high", "low", "close", "volume")}
    if any(len(v) != len(ts) for v in cols.values()) or len(adj) != len(ts):
        rej.add("yahoo:array_length_mismatch", symbol)
        return None
    cur = meta.get("currency")
    iss: list[StagedIssue] = []
    latest_i = max(range(len(ts)), key=lambda i: ts[i]) if ts else None
    bars: dict[date, StagedBar] = {}
    nulls: list[str] = []
    for i, t in enumerate(ts):
        d = datetime.fromtimestamp(t, CAIRO).date()
        row = {k: v[i] for k, v in cols.items()}
        if i == latest_i:
            iss.append(StagedIssue(
                "LATEST_ROW_QUARANTINED", "WARNING", f"latest Yahoo row {d} not staged (may be an intraday/partial bar)",
                {"symbol": symbol, "session": d.isoformat(), "timestamp": t, **{k: row[k] for k in cols}, "adjclose": adj[i],
                 "fetched_at": fetched_at}, isin, d))
            continue
        if row["close"] is None or None in (row["open"], row["high"], row["low"]):
            nulls.append(d.isoformat())
            continue
        _put_bar(bars, StagedBar(d, _fnum(row["close"]), _vol(row["volume"]), _fnum(row["open"]), _fnum(row["high"]), _fnum(row["low"]),
                                 adj_close=_fnum(adj[i]), source_date_label=f"timestamp={t};tz=Africa/Cairo"), rej, symbol)
    if nulls:
        iss.append(StagedIssue("NULL_ROWS_QUARANTINED", "WARNING", f"{len(nulls)} Yahoo rows with null OHLC/close not staged for {symbol}",
                               {"symbol": symbol, "n": len(nulls), "first": nulls[0], "last": nulls[-1], "sessions_sample": nulls[:20]}, isin))
    rmt, rmp = meta.get("regularMarketTime"), meta.get("regularMarketPrice")
    if rmp is not None or rmt is not None:
        iso = datetime.fromtimestamp(rmt, CAIRO).date().isoformat() if rmt is not None else None
        iss.append(StagedIssue("STALE_QUOTE_METADATA", "WARNING",
                               f"Yahoo meta.regularMarketPrice {rmp} for {symbol} is dated {iso}; never staged as a price",
                               {"symbol": symbol, "regularMarketPrice": rmp, "regularMarketTime": rmt, "regularMarketTime_date": iso,
                                "regularMarketTime_utc": datetime.fromtimestamp(rmt, timezone.utc).isoformat() if rmt is not None else None,
                                "fetched_at": fetched_at}, isin))
    actions: list[dict[str, Any]] = []
    for ev in ((res.get("events") or {}).get("dividends") or {}).values():
        actions.append({"type": "dividend", "date": datetime.fromtimestamp(ev["date"], CAIRO).date().isoformat(), "timestamp": ev["date"],
                        "amount": ev.get("amount")})
    for ev in ((res.get("events") or {}).get("splits") or {}).values():
        actions.append({"type": "split", "date": datetime.fromtimestamp(ev["date"], CAIRO).date().isoformat(), "timestamp": ev["date"],
                        "numerator": ev.get("numerator"), "denominator": ev.get("denominator"), "splitRatio": ev.get("splitRatio")})
    actions.sort(key=lambda a: (a["date"], a["type"]))
    if not bars:
        rej.add("yahoo:no_usable_rows", symbol)
        return None
    s = StagedSeries(SRC_YAHOO, symbol, isin, cur, "PROVIDER_ADJUSTED", raw_sha256, fetched_at, list(bars.values()),
                     basis_evidence=("Yahoo chart close is split-adjusted (not dividend-adjusted); adjclose additionally adjusts for dividends and is kept "
                                     "separately in adj_close. Provider convention is unverified and adjustment vintage is the fetch time."),
                     price_field="close", source_url=source_url, raw_verified=raw_verified, provider_actions=actions,
                     notes=[f"{len(nulls)} null rows and the latest row quarantined (not staged)", "meta.regularMarketPrice never staged"])
    oi = _ohlc_issue(s)
    if oi:
        iss.append(oi)
    return _Parsed(s, iss)


def _yahoo_series(pilot_dir: Path, tmap: dict[str, str], rej: _Rejects, raw_checks: dict[str, dict[str, Any]]) -> list[_Parsed]:
    base = pilot_dir / "backfill_samples"
    probe_p = pilot_dir / "yahoo_kaggle_backfill_probe.json"
    probe = json.loads(probe_p.read_text(encoding="utf-8")) if probe_p.exists() else []
    pr = {x["key"]: x for x in probe if x.get("task") == "yahoo"}
    out = []
    for f in sorted(base.glob("yahoo_*.json")):
        raw = f.read_bytes()
        sha = _sha256_bytes(raw)
        sym = f.stem[len("yahoo_"):]
        info = pr.get(sym, {})
        expected = info.get("sha256")
        ok = expected == sha
        raw_checks[f"backfill_samples/{f.name}"] = {"file": f.name, "expected": expected, "actual": sha,
                                                    "status": "OK" if ok else ("NO_RECORDED_HASH" if expected is None else "MISMATCH")}
        try:
            doc = json.loads(raw)
        except ValueError:
            rej.add("yahoo:unparseable_json", f.name)
            continue
        isin = tmap.get(_ticker(sym))
        if isin is None:
            rej.add("yahoo:unmapped_symbol", sym)
            continue
        p = parse_yahoo(doc, isin=isin, fetched_at=info.get("observed_at_utc"), source_url=info.get("url"), raw_sha256=sha, raw_verified=ok, rej=rej)
        if p is None:
            continue
        if expected is not None and not ok:
            p.issues.append(StagedIssue("RAW_HASH_MISMATCH", "BLOCKING", f"{f.name} does not hash to the recorded sha256",
                                        raw_checks[f"backfill_samples/{f.name}"], isin))
        out.append(p)
    return out


# --------------------------------------------------------------------------- Kaggle zips (read in memory only)
def _kaggle_layout(header: list[str]) -> str | None:
    h = set(header)
    if {"Date", "Open", "High", "Low", "Close", "Volume"} <= h:
        return "yfinance"
    if {"Date", "Price", "Open", "High", "Low"} <= h:
        return "price_mdy"
    if {"date", "open", "high", "low", "close", "volume"} <= h:
        return "ohlcv_iso"
    return None


def _file_ticker(name: str) -> str:
    stem = Path(name).stem
    if stem.startswith("EGX_") and stem.endswith("_ohlcv"):
        stem = stem[4:-6]
    return stem


def _kaggle_dataset_id(zip_path: Path) -> str:
    return zip_path.stem.replace("__", "/", 1)


def _parse_kaggle_member(text: str, layout: str, rej: _Rejects, name: str) -> tuple[list[StagedBar], list[dict[str, Any]], str, bool]:
    bars: dict[date, StagedBar] = {}
    actions: list[dict[str, Any]] = []
    vol_unparsed = False
    price_field = "Price (provisional close)" if layout == "price_mdy" else "close"
    for r in csv.DictReader(io.StringIO(text)):
        try:
            if layout == "price_mdy":
                raw_d = r["Date"]
                d = datetime.strptime(raw_d.strip(), "%m/%d/%Y").date()
                close, v = _num(r.get("Price")), None
                vol_unparsed = vol_unparsed or bool(_clean(r.get("Vol.")))      # "1.02M" style abbreviations are lossy: not parsed
            elif layout == "yfinance":
                raw_d = r["Date"]
                d = date.fromisoformat(raw_d.strip()[:10])
                close, v = _num(r.get("Close")), _vol(_clean(r.get("Volume")))
            else:
                raw_d = r["date"]
                d = date.fromisoformat(raw_d.strip()[:10])
                close, v = _num(r.get("close")), _vol(_clean(r.get("volume")))
        except (ValueError, KeyError, AttributeError):
            rej.add("kaggle:unparseable_date", f"{name} {r}"[:120])
            continue
        if close is None:
            rej.add("kaggle:missing_close", f"{name} {d}")
            continue
        g = (lambda k: r.get(k) if layout != "ohlcv_iso" else r.get(k.lower()))
        _put_bar(bars, StagedBar(d, close, v, _num(g("Open")), _num(g("High")), _num(g("Low")), source_date_label=f"Date={raw_d}"), rej, name)
        if layout == "yfinance":
            div, spl, cg = (_num(r.get(k)) for k in ("Dividends", "Stock Splits", "Capital Gains"))
            for typ, val in (("dividend", div), ("split", spl), ("capital_gain", cg)):
                if val is not None and Decimal(val) != 0:
                    actions.append({"type": typ, "date": d.isoformat(), "value": val})
    return list(bars.values()), actions, price_field, vol_unparsed


def _kaggle(pilot_dir: Path, tmap: dict[str, str], ccy_by_isin: dict[str, str | None], rej: _Rejects) -> tuple[list[_Parsed], list[dict[str, Any]]]:
    base = pilot_dir / "backfill_samples"
    lic = {x["dataset"]: x for x in json.loads((pilot_dir / "kaggle_backfill_summary.json").read_text(encoding="utf-8"))} \
        if (pilot_dir / "kaggle_backfill_summary.json").exists() else {}
    inv = {r["ref"]: r for r in _read_csv(pilot_dir / "kaggle_candidate_inventory.csv")} if (pilot_dir / "kaggle_candidate_inventory.csv").exists() else {}
    probe_p = pilot_dir / "yahoo_kaggle_backfill_probe.json"
    probe = {x["key"]: x for x in json.loads(probe_p.read_text(encoding="utf-8")) if x.get("task") == "kaggle"} if probe_p.exists() else {}
    parsed: list[_Parsed] = []
    inventory: list[dict[str, Any]] = []
    for zp in sorted(base.glob("*.zip")):
        ds = _kaggle_dataset_id(zp)
        zsha = _sha256_file(zp)
        pinfo, linfo, iinfo = probe.get(ds, {}), lic.get(ds, {}), inv.get(ds, {})
        source = f"KAGGLE:{ds}"
        licence = linfo.get("publisher_license") or iinfo.get("licenseName")
        rec: dict[str, Any] = {
            "dataset": ds, "licence": licence, "publisher_last_updated": linfo.get("publisher_last_updated") or iinfo.get("lastUpdated"),
            "version": iinfo.get("currentVersionNumber"), "zip_file": zp.name, "zip_sha256": zsha,
            "zip_sha256_matches_probe": (zsha == pinfo.get("sha256")) if pinfo.get("sha256") else None,
            "n_files": 0, "n_csv": 0, "n_csv_parsed": 0, "n_csv_other": 0, "n_not_executed": 0, "not_executed": [],
            "n_series_staged_candidates": 0, "n_unmapped_not_staged": 0, "unmapped_tickers": [], "n_rows": 0, "n_skipped_members": 0}
        zok = rec["zip_sha256_matches_probe"]
        url = f"https://www.kaggle.com/datasets/{ds}"
        with zipfile.ZipFile(zp) as zf:
            for zi in zf.infolist():
                if zi.is_dir():
                    continue
                rec["n_files"] += 1
                name = zi.filename
                ext = Path(name).suffix.lower()
                if name.startswith("/") or ".." in Path(name).parts or zi.file_size > MAX_MEMBER_BYTES:
                    rec["n_skipped_members"] += 1
                    rej.add("kaggle:unsafe_or_oversized_member", name)
                    continue
                if ext not in _DATA_EXT and ext not in _DOC_EXT:
                    rec["n_not_executed"] += 1
                    rec["not_executed"].append({"name": name, "bytes": zi.file_size, "flag": NOT_EXECUTED})
                    continue
                if ext != ".csv":
                    continue
                rec["n_csv"] += 1
                raw = zf.read(zi)                                         # in memory only
                text = raw.decode("utf-8-sig", errors="replace")
                header = next(csv.reader(io.StringIO(text[:4096].splitlines()[0] + "\n")), []) if text else []
                layout = _kaggle_layout(header)
                if layout is None:
                    rec["n_csv_other"] += 1
                    continue
                rec["n_csv_parsed"] += 1
                tkr = _file_ticker(name)
                isin = tmap.get(tkr)
                bars, actions, price_field, vol_unparsed = _parse_kaggle_member(text, layout, rej, name)
                rec["n_rows"] += len(bars)
                if isin is None:
                    rec["n_unmapped_not_staged"] += 1
                    rec["unmapped_tickers"].append(tkr)
                    continue
                if not bars:
                    rej.add("kaggle:no_usable_rows", name)
                    continue
                rec["n_series_staged_candidates"] += 1
                if layout == "yfinance":
                    evidence = ("yfinance-style export (Dividends/Stock Splits/Capital Gains columns, no Adj Close column; README says sourced from Yahoo "
                                "Finance). Whether Close is auto-adjusted is not stated and the adjustment vintage is unknown, so the basis is not "
                                "asserted; compare BASIS_INCOMPATIBLE evidence against Yahoo close/adjclose.")
                elif layout == "price_mdy":
                    evidence = "column 'Price' treated provisionally as close; source meaning and adjustment basis are not stated"
                else:
                    evidence = "provider does not state adjustment basis; some rows have open/close outside [low, high]"
                notes = [f"member={name}", f"zip_sha256={zsha}", f"dataset_version={iinfo.get('currentVersionNumber')}",
                         "mapped to ISIN only via the current snapshot reuters ticker; not point-in-time"]
                if vol_unparsed:
                    notes.append("volume column abbreviated (e.g. 1.02M): not parsed, volume left missing")
                s = StagedSeries(source, tkr, isin, ccy_by_isin.get(isin), "UNKNOWN", _sha256_bytes(raw), pinfo.get("observed_at_utc"), bars,
                                 basis_evidence=evidence, price_field=price_field, licence=licence, source_url=url, notes=notes,
                                 provider_actions=actions, raw_verified=bool(zok))
                iss = []
                oi = _ohlc_issue(s)
                if oi:
                    iss.append(oi)
                parsed.append(_Parsed(s, iss))
        inventory.append(rec)
    return parsed, inventory


# --------------------------------------------------------------------------- cross-source checks
def _spread_issue(isin: str, kaggle: StagedSeries, yahoo: StagedSeries) -> StagedIssue | None:
    kb = {b.session: b for b in kaggle.bars}
    yb = {b.session: b for b in yahoo.bars}
    common = sorted(set(kb) & set(yb))
    if not common:
        return None
    d = common[0]
    vals = {"kaggle_close": kb[d].close, "yahoo_close": yb[d].close, "yahoo_adj_close": yb[d].adj_close}
    nums = [Decimal(v) for v in vals.values() if v is not None]
    if len(nums) < 2 or min(nums) <= 0:
        return None
    spread = (max(nums) - min(nums)) / min(nums)
    if spread <= BASIS_TOL:
        return None
    return StagedIssue("BASIS_INCOMPATIBLE", "BLOCKING",
                       f"{kaggle.source} close, Yahoo close and Yahoo adjclose disagree by {spread:.2%} on the earliest common session {d}",
                       {**vals, "series_ids": [kaggle.series_id, yahoo.series_id],       # concerns these two series only
                        "kaggle_source": kaggle.source, "kaggle_symbol": kaggle.source_symbol, "yahoo_symbol": yahoo.source_symbol,
                        "relative_spread": f"{spread:.6f}", "threshold": str(BASIS_TOL)}, isin, d)


def _date_conflicts(snap_parsed: list[_Parsed], hist_parsed: list[_Parsed]) -> tuple[list[StagedIssue], list[str]]:
    hist: dict[str, StagedSeries] = {p.series.isin: p.series for p in hist_parsed if p.series.isin}
    out, absent = [], []
    for p in snap_parsed:
        q = p.series
        h = hist.get(q.isin or "")
        if h is None:
            continue
        qb = q.bars[0]
        hb = {b.session: b for b in h.bars}.get(qb.session)
        if hb is None:
            absent.append(q.isin)               # history has no bar on the label date: nothing to compare
            continue
        if Decimal(hb.close) != Decimal(qb.close):
            ev = {"history_close": hb.close, "quote_close": qb.close, "history_source": f"{h.source}:{h.source_symbol}",
                  "history_label": hb.source_date_label, "quote_label": qb.source_date_label, "history_raw_sha256": h.raw_sha256,
                  "quote_raw_sha256": q.raw_sha256, "quote_prevClose": q.provenance.get("prevClose")}
            from egxlab.staging.collection import label_finding
            wt = str(q.provenance.get("writeTime") or "")
            try:
                wdate = datetime.strptime(wt[:12], "%Y%m%d%H%M").date()
            except ValueError:
                wdate = None
            pc, tr = q.provenance.get("prevClose"), q.provenance.get("trades")
            f = label_finding(qb.session, wdate, Decimal(qb.close), Decimal(pc) if pc is not None else None,
                              Decimal(tr) if tr not in (None, "") else None, {b.session: b for b in h.bars}, EgxCalendar.load())
            ev["label_finding"] = f
            explained = f["finding"] == "QUOTE_IS_SESSION_AFTER_LABEL"
            if explained:
                # The quote's own prevClose equals the history close at the label date and it was written after that date: the
                # quote describes a later session under a stale label. The disagreement is the quote's; the history is consistent.
                ev["series_ids"] = [q.series_id]
                ev["finding"] = "QUOTE_IS_SESSION_AFTER_LABEL"
            out.append(StagedIssue(
                "DATE_CONFLICT", "BLOCKING",
                f"history close {hb.close} vs quote closePrice {qb.close} for the same labelled date {qb.session}; "
                + ("the quote's prevClose equals the history close and it was written later, so the quote's label is stale (quote only)"
                   if explained else "neither is assumed correct"), ev, q.isin, qb.session))
    return out, absent


# --------------------------------------------------------------------------- public API
def import_pilot(store: Store, pilot_dir: Path) -> dict[str, Any]:
    """Stage the whole pilot package (idempotent). Returns a JSON-able summary of what was staged and what was refused."""
    pilot_dir = Path(pilot_dir)
    rej = _Rejects()
    raw_checks: dict[str, dict[str, Any]] = {}
    snaps = _snapshots(pilot_dir)
    ident = {r["isin"]: r for r in _identity_rows(pilot_dir)}
    tmap = _ticker_map(ident.values())
    ccy = {i: _ccy(r.get("currShort")) for i, r in ident.items()}

    quotes: list[_Parsed] = []
    hists: list[_Parsed] = []
    for sn in snaps:
        quotes += _parse_quotes(sn, rej, raw_checks)
        hists += _parse_histories(sn, ident, rej, raw_checks)
    yahoo = _yahoo_series(pilot_dir, tmap, rej, raw_checks)
    kaggle, kaggle_inv = _kaggle(pilot_dir, tmap, ccy, rej)

    extra: list[StagedIssue] = []
    conflicts, absent = _date_conflicts(quotes, hists)
    extra += conflicts
    yb: dict[str, list[StagedSeries]] = defaultdict(list)
    for p in yahoo:
        yb[p.series.isin or ""].append(p.series)
    for p in kaggle:
        for y in yb.get(p.series.isin or "", []):
            iss = _spread_issue(p.series.isin or "", p.series, y)
            if iss:
                extra.append(iss)

    new_series: Counter[str] = Counter()
    seen_series: Counter[str] = Counter()
    new_bars = 0
    new_issues = 0
    issue_counts: dict[str, Counter[str]] = defaultdict(Counter)
    all_series = [p for grp in (hists, quotes, yahoo, kaggle) for p in grp]
    for p in all_series:
        seen_series[p.series.source] += 1
        if put_series(store, p.series):
            new_series[p.series.source] += 1
            new_bars += len(p.series.bars)
    all_issues = [i for p in all_series for i in p.issues] + extra
    for i in all_issues:
        issue_counts[i.kind][i.severity] += 1
        new_issues += put_issue(store, i)

    return {
        "pilot_dir": pilot_dir.name,
        "series_new": dict(new_series), "series_seen": dict(seen_series), "bars_new": new_bars,
        "bars_seen": {src: sum(len(p.series.bars) for p in all_series if p.series.source == src) for src in sorted(seen_series)},
        "issues": {"new": new_issues, "by_kind": {k: dict(v) for k, v in sorted(issue_counts.items())}},
        "rejected": rej.as_dict(),
        "snapshot": {"rows": sum(len(s.rows) for s in snaps), "currencies": dict(Counter(c for c in ccy.values())),
                     "snapshot_session_absent_from_history": absent},
        "yahoo": [{"symbol": p.series.source_symbol, "isin": p.series.isin, "n_bars": len(p.series.bars),
                   "n_provider_actions": len(p.series.provider_actions), "raw_verified": p.series.raw_verified,
                   "issues": sorted(i.kind for i in p.issues)} for p in yahoo],
        "kaggle": [{**r, "not_executed": r["not_executed"], "n_series_staged": sum(1 for p in kaggle if p.series.source == f"KAGGLE:{r['dataset']}")}
                   for r in kaggle_inv],
        "raw_verification": {"results": list(raw_checks.values()), "by_status": dict(Counter(v["status"] for v in raw_checks.values()))},
        "price_basis_policy": "all series RESEARCH_ONLY; EGX UNKNOWN; Yahoo PROVIDER_ADJUSTED (close split-adjusted, adjclose separate); Kaggle UNKNOWN",
    }


def _snapshot_identity_evidence(store: Store, pilot_dir: Path) -> dict[str, str]:
    """isin -> observation_id of the hash-verified raw market-watch page that lists it (stored as a REAL observation)."""
    from egxlab.extract.common import make_observation

    out: dict[str, str] = {}
    for sn in _snapshots(pilot_dir):
        for sha in sorted({r.get("raw_sha256", "") for r in sn.rows}):
            ok, _ = _verify_raw(sn.capture, sha)
            recs = _raw_quote_records(sn.capture, sha) if ok else None
            if not recs:
                continue
            row = next(r for r in sn.rows if r.get("raw_sha256") == sha)
            fetched = datetime.fromisoformat(row["fetched_at_utc"]) if row.get("fetched_at_utc") else None
            if fetched is None:
                continue
            obs = make_observation((sn.capture / "raw" / f"{sha}.json").read_bytes(), kind="egx_market_watch", origin=C.Origin.REAL,
                                   source_id=SRC_QUOTE, source_identity="beta.egx.com.eg market-watch (owner capture)", fetched_at=fetched,
                                   parser_version="pilot-1", source_url=row.get("source_url") or None,
                                   retention_basis="owner capture; research only; not redistributed",
                                   notes="current snapshot page: identity evidence from its capture date only")
            store.put_observation(obs)
            for isin in recs:
                out.setdefault(isin, obs.observation_id)
    return out


def register_snapshot_securities(store: Store, pilot_dir: Path, isins: set[str] | None = None) -> int:
    """One SecurityVersion per snapshot row, valid from the snapshot's labelled session date (a current snapshot is not a
    historical master, so nothing is back-dated). The version cites the hash-verified raw page that lists the ISIN as its
    observation (no raw page -> no evidence, which admission reports). Idempotent; returns the number added. ``isins``
    restricts the set."""
    evidence = _snapshot_identity_evidence(store, Path(pilot_dir))
    added = 0
    for r in _identity_rows(Path(pilot_dir)):
        if isins is not None and r["isin"] not in isins:
            continue
        ccy, d = _ccy(r.get("currShort")), _label_date(r.get("lastTradeDate"))
        if ccy is None or d is None:
            continue
        v = C.SecurityVersion(security_id="egx:" + r["isin"], valid_from=d, ticker=_ticker(r["reuters"]), isin=r["isin"],
                              name_en=_clean(r.get("name")), name_ar=_clean(r.get("nameA")), sector=_clean(r.get("sector")), currency=ccy,
                              origin=C.Origin.REAL, observation_id=evidence.get(r["isin"]))
        added += bool(add_version(store, v))
    return added


def coverage_manifest(store: Store, isins: Iterable[str], *, now: datetime, calendar: EgxCalendar) -> list[dict[str, Any]]:
    isins = list(isins)
    expected = calendar.last_expected_completed_session(now)
    decisions = {d.isin: d for d in admission_report(store, isins, now=now, calendar=calendar)}
    out = []
    for isin in isins:
        rows = series_rows(store, isin)
        quote = next((r for r in rows if r["source"] == SRC_QUOTE), None) or (rows[0] if rows else None)
        ticker = None
        if quote and quote["source_symbol"].upper().endswith(".CA"):
            ticker = _ticker(quote["source_symbol"])
        if ticker is None:
            row = store.conn.execute("SELECT ticker FROM security_versions WHERE security_id=? ORDER BY valid_from DESC", ("egx:" + isin,)).fetchone()
            ticker = row[0] if row else None
        series = [{"source": r["source"], "symbol": r["source_symbol"], "price_basis": r["price_basis"], "fields": json.loads(r["fields"]),
                   "first_session": r["first_session"], "last_session": r["last_session"], "n_rows": r["n_rows"], "currency": r["currency"],
                   "sessions_behind": calendar.sessions_behind(date.fromisoformat(r["last_session"]) if r["last_session"] else None, expected)}
                  for r in rows]
        d = decisions[isin]
        hist = [x for x in series if x["source"] != SRC_QUOTE and x["last_session"]]
        h_last = max((x["last_session"] for x in hist), default=None)
        out.append({"isin": isin, "ticker": ticker, "currency": next((r["currency"] for r in rows if r["currency"]), None), "series": series,
                    "best_last_session": max((r["last_session"] for r in rows if r["last_session"]), default=None),
                    "expected_last_completed_session": expected.isoformat(), "sessions_behind": d.sessions_behind,
                    # freshness of dated history only (the quote snapshot's session label is unverified)
                    "history_last_session": h_last,
                    "history_sessions_behind": calendar.sessions_behind(date.fromisoformat(h_last), expected) if h_last else None, "admitted": d.admitted,
                    "reasons": d.reasons})
    return out


def write_coverage(rows: list[dict[str, Any]], path_json: Path, path_csv: Path) -> None:
    Path(path_json).write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
    cols = ["isin", "ticker", "currency", "n_series", "series", "best_last_session", "expected_last_completed_session", "sessions_behind",
            "history_last_session", "history_sessions_behind", "admitted", "reasons"]
    with Path(path_csv).open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        for r in rows:
            w.writerow({
                **{k: r[k] for k in ("isin", "ticker", "currency", "best_last_session", "expected_last_completed_session", "sessions_behind",
                                     "history_last_session", "history_sessions_behind", "admitted")},
                "n_series": len(r["series"]),
                "series": " | ".join(f"{s['source']}:{s['price_basis']}:{s['first_session']}..{s['last_session']}:{s['n_rows']}" for s in r["series"]),
                "reasons": " ; ".join(r["reasons"])})
