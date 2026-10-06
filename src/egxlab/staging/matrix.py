"""Coverage and admission matrix: by security, source series, date range and intended use.

Capture, parsing, research suitability and recommendation admission are separate questions with separate answers:

* ``capture`` / ``parse``: a series exists for the source and its raw payload re-hashed (``raw_verified``).
* ``research_close_only``: limited close/volume studies (returns, volatility, liquidity, cross-sectional ranks). Needs an
  evidenced price basis (RAW), EGP, re-hashed raw data, no applicable data-integrity issue and enough sessions. Returns
  across provider-reported corporate-action dates and unexplained jumps are masked, never adjusted silently. Status
  ``SUITABLE_LIMITED`` always: the universe is today's listing (survivorship bias) and source-use rights are the owner's
  decision. Market-wide recommendation gates (calendar, freshness, permission) do not apply to retrospective research.
* ``research_ohlc``: studies needing open/high/low. Needs OHLC fields on a consistent basis.
* ``execution_backtest``: replay needs VERIFIED tick, lot and settlement rules and raw OHLC; otherwise DISABLED.
* ``recommendation``: the existing ``admission_report`` decision for the ISIN (its candidate series only).

Nothing here fabricates a field or changes a series; it only reads staging.
"""
from __future__ import annotations

import csv
import json
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Callable

from egxlab import contracts as C
from egxlab.db.store import Store
from egxlab.staging.core import EgxCalendar, admission_report, bars_of, issue_applies, issues, series_rows

MIN_RESEARCH_SESSIONS = 120
JUMP_ABS = Decimal("0.25")          # |close-to-close change| above this is masked unless an evidenced event explains it
INTEGRITY_KINDS = {"RAW_HASH_MISMATCH", "RAW_MISSING", "RAW_PARSE_MISMATCH", "IDENTITY", "CURRENCY_CONFLICT", "DATE_CONFLICT",
                   "BASIS_INCONSISTENT", "BASIS_INCOMPATIBLE", "PROVIDER_INSTRUMENT_TYPE"}
EXECUTION_RULES = (C.RuleType.TICK_SIZE, C.RuleType.LOT_SIZE, C.RuleType.SETTLEMENT_LAG_SESSIONS)
QUOTE = "EGX_PUBLIC_BETA_QUOTE"


def _d(x: Any) -> Decimal | None:
    try:
        v = Decimal(str(x))
    except (InvalidOperation, TypeError):
        return None
    return v if v.is_finite() and v > 0 else None


def masked_sessions(bars: list[dict[str, Any]], event_dates: set[str]) -> dict[str, list[str]]:
    """Sessions whose close-to-close return must not be used: provider event ex-dates, and jumps above JUMP_ABS."""
    events, jumps = [], []
    prev = None
    for b in bars:
        c = _d(b["close"])
        if prev is not None and c is not None:
            if b["session"] in event_dates:
                events.append(b["session"])
            elif abs(c / prev - 1) > JUMP_ABS:
                jumps.append(b["session"])
        prev = c if c is not None else prev
    return {"event_ex_dates": events, "unexplained_jumps": jumps}


def _verified_execution_rules(store: Store) -> set[str]:
    return {r.rule_type.value for r in store.query(C.MarketRuleVersion)
            if r.origin == C.Origin.REAL and r.verification == C.Verification.VERIFIED and r.rule_type in EXECUTION_RULES}


def usage_matrix(store: Store, *, now: datetime, calendar: EgxCalendar) -> list[dict[str, Any]]:
    isins = [r[0] for r in store.conn.execute("SELECT DISTINCT isin FROM staged_series WHERE isin IS NOT NULL ORDER BY isin")]
    registered = {r[0]: r[1] for r in store.conn.execute("SELECT isin, ticker FROM security_versions WHERE isin IS NOT NULL")}
    decisions = {d.isin: d for d in admission_report(store, isins, now=now, calendar=calendar)}
    exec_ok = _verified_execution_rules(store)
    exec_missing = [t.value for t in EXECUTION_RULES if t.value not in exec_ok]
    rows: list[dict[str, Any]] = []
    for isin in sorted(set(isins) | set(registered)):
        series = series_rows(store, isin)
        d = decisions.get(isin)
        if not series:
            rows.append({"isin": isin, "ticker": registered.get(isin), "source": None, "series_id": None, "capture": "NO_CAPTURE",
                         "parse": None, "research_close_only": "NO_DATA", "research_ohlc": "NO_DATA", "execution_backtest": "DISABLED",
                         "recommendation": "NOT_ADMITTED", "masks": None, "conditions": [],
                         "reasons": {"recommendation": ["NO_STAGED_DATA"]}})
            continue
        open_issues = issues(store, isin)
        for s in series:
            payload = json.loads(s["payload"])
            fields = set(json.loads(s["fields"]))
            bars = bars_of(store, s["series_id"])
            app = [i for i in open_issues if issue_applies(i, s["series_id"]) and i["severity"] == "BLOCKING"]
            integrity = sorted({i["kind"] for i in app if i["kind"] in INTEGRITY_KINDS})
            events = {str(t.get("ex_date")) for t in (payload.get("provenance") or {}).get("event_drop_tests", [])}
            events |= {str(e.get("date"))[:10] for e in payload.get("provider_actions", []) if (e.get("event_kind") or "").upper() != "DIVIDEND"}
            masks = masked_sessions(bars, events)
            why_close: list[str] = []
            if s["source"] == QUOTE:
                why_close.append("current quote, not a dated history")
            if s["price_basis"] != "RAW":
                why_close.append(f"price basis {s['price_basis']} (no evidenced basis)")
            if s["currency"] != "EGP":
                why_close.append(f"currency {s['currency']} (no FX or fee support)")
            if payload.get("raw_verified") is not True:
                why_close.append("raw payload not re-hashed")
            if not {"close", "volume"} <= fields:
                why_close.append("close/volume incomplete")
            if s["n_rows"] < MIN_RESEARCH_SESSIONS:
                why_close.append(f"{s['n_rows']} sessions < {MIN_RESEARCH_SESSIONS}")
            why_close += [f"ISSUE:{k}" for k in integrity]
            why_ohlc = list(why_close)
            if not {"open", "high", "low"} <= fields:
                why_ohlc.insert(0, "no open/high/low in this source")
            why_exec = [f"{r} not VERIFIED" for r in exec_missing] + (["no raw OHLC series suitable"] if why_ohlc else [])
            best = d is not None and d.best_series == s["series_id"]
            rows.append({
                "isin": isin, "ticker": registered.get(isin), "source": s["source"], "symbol": s["source_symbol"], "series_id": s["series_id"],
                "currency": s["currency"], "price_basis": s["price_basis"], "first_session": s["first_session"], "last_session": s["last_session"],
                "n_rows": s["n_rows"], "fields": sorted(fields), "capture": "CAPTURED",
                "parse": "RAW_VERIFIED" if payload.get("raw_verified") else "UNVERIFIED",
                "research_close_only": "SUITABLE_LIMITED" if not why_close else "NOT_SUITABLE",
                "research_ohlc": "SUITABLE_LIMITED" if not why_ohlc else "NOT_SUITABLE",
                "execution_backtest": "DISABLED" if why_exec else "ENABLED",
                "recommendation": ("ADMITTED" if d.admitted else "NOT_ADMITTED") if best and d else "NOT_CANDIDATE",
                "masks": masks,
                "conditions": (["universe = current listing only (survivorship bias)", "source-use rights: owner decision pending",
                                f"mask {len(masks['event_ex_dates'])} event and {len(masks['unexplained_jumps'])} jump sessions"]
                               if not why_close else []),
                "reasons": {"research_close_only": why_close, "research_ohlc": why_ohlc, "execution_backtest": why_exec,
                            "recommendation": (d.reasons if best and d else ["not the ISIN's candidate series"])}})
    return rows


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    def count(pred: Callable[[dict[str, Any]], bool]) -> int:
        return len({r["isin"] for r in rows if pred(r)})
    by_source: dict[str, dict[str, int]] = {}
    for r in rows:
        if r["source"]:
            b = by_source.setdefault(r["source"].split(":")[0], {"series": 0, "research_close_only": 0})
            b["series"] += 1
            b["research_close_only"] += r["research_close_only"] == "SUITABLE_LIMITED"
    return {"isins": count(lambda r: True), "isins_captured": count(lambda r: r["capture"] == "CAPTURED"),
            "isins_research_close_only": count(lambda r: r["research_close_only"] == "SUITABLE_LIMITED"),
            "isins_research_ohlc": count(lambda r: r["research_ohlc"] == "SUITABLE_LIMITED"),
            "isins_execution_backtest": count(lambda r: r["execution_backtest"] == "ENABLED"),
            "isins_recommendation_admitted": count(lambda r: r["recommendation"] == "ADMITTED"), "by_source": by_source}


def write_matrix(rows: list[dict[str, Any]], path_json: Path, path_csv: Path) -> None:
    Path(path_json).write_text(json.dumps(rows, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    cols = ["isin", "ticker", "source", "symbol", "currency", "price_basis", "first_session", "last_session", "n_rows", "capture", "parse",
            "research_close_only", "research_ohlc", "execution_backtest", "recommendation", "masked_sessions", "research_reasons",
            "recommendation_reasons"]
    with Path(path_csv).open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        for r in rows:
            m = r.get("masks") or {"event_ex_dates": [], "unexplained_jumps": []}
            w.writerow({**{k: r.get(k) for k in cols if k in r}, "masked_sessions": len(m["event_ex_dates"]) + len(m["unexplained_jumps"]),
                        "research_reasons": " ; ".join(r["reasons"].get("research_close_only", [])),
                        "recommendation_reasons": " ; ".join(r["reasons"].get("recommendation", []))})


__all__ = ["usage_matrix", "summarize", "write_matrix", "masked_sessions", "MIN_RESEARCH_SESSIONS"]
