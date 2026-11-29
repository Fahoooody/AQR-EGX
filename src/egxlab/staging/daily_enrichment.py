"""Daily research-only enrichment runner: macro/FX capture, disclosure tagging, and EGX-vs-EODHD reconciliation.

Zero EGX or EODHD quota calls are spent here. Reads existing market snapshots, EODHD
retained captures, and disclosure recovery ledgers strictly read-only, runs optional macro
capture via ``egypt_macro.collect_egypt_macro``, and writes structured JSON summaries.
"""
from __future__ import annotations

import argparse
from datetime import date, datetime, timezone
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
from typing import Any

from egxlab.extract.disclosure_tagger import tag_recovery_ledger
from egxlab.market.build import latest_snapshot
from egxlab.staging.bar_reconciliation import BarObservation, ReconciliationStatus, reconcile_series
from egxlab.staging.corporate_actions import atomic_write_json as _atomic_write_json, build_corporate_actions_summary
from egxlab.staging.egypt_macro import collect_egypt_macro

_SERIES_ID_RE = re.compile(r"^[a-f0-9]{64}$")
_TICKER_RE = re.compile(r"^[A-Z0-9]{1,20}$")


def _load_official_bars(market_home: Path, card: dict[str, Any]) -> tuple[list[BarObservation], list[str]]:
    errors: list[str] = []
    hist = card.get("history") if isinstance(card.get("history"), dict) else {}
    series_id = hist.get("series_id")
    if not hist.get("available") or not isinstance(series_id, str) or not _SERIES_ID_RE.fullmatch(series_id):
        return [], errors
    hist_file = market_home / "history" / f"{series_id}.json"
    if not hist_file.is_file():
        errors.append(f"missing official history file {hist_file.name}")
        return [], errors
    raw = hist_file.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != series_id:
        errors.append(f"sha256 mismatch for {hist_file.name}: expected {series_id}, got {digest}")
        return [], errors
    try:
        doc = json.loads(raw.decode("utf-8-sig"), parse_float=Decimal)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        errors.append(f"invalid JSON in {hist_file.name}: {exc}")
        return [], errors
    raw_points = doc.get("points") if isinstance(doc, dict) else None
    if not isinstance(raw_points, list):
        errors.append(f"missing or non-list points in {hist_file.name}")
        return [], errors
    isin = str(card.get("isin") or "")
    seen: dict[date, BarObservation] = {}
    for idx, row in enumerate(raw_points):
        if not isinstance(row, dict):
            errors.append(f"non-object point at index {idx} in {hist_file.name}")
            continue
        day_str = str(row.get("session") or "")
        close_raw = row.get("close")
        if not day_str or close_raw is None:
            errors.append(f"missing session/close at index {idx} in {hist_file.name}")
            continue
        try:
            day = date.fromisoformat(day_str)
            close = Decimal(str(close_raw))
            if not close.is_finite() or close <= 0:
                errors.append(f"non-positive or non-finite close on {day_str} in {hist_file.name}")
                continue
            vol_raw = row.get("volume")
            vol = Decimal(str(vol_raw)) if vol_raw is not None else None
            if vol is not None and (not vol.is_finite() or vol < 0):
                vol = None
            cap_str = str(row.get("capture") or "").strip()
            cap_token = cap_str.split("_", 1)[0] if cap_str else ""
            if not cap_token:
                errors.append(f"missing capture timestamp on {day_str} in {hist_file.name}")
                continue
            cap_dt = datetime.fromisoformat(cap_token)
            if cap_dt.tzinfo is None:
                cap_dt = cap_dt.replace(tzinfo=timezone.utc)
            basis = str(row.get("price_basis") or "UNSPECIFIED")
        except (ValueError, ArithmeticError) as exc:
            errors.append(f"invalid bar on {day_str} in {hist_file.name}: {exc}")
            continue
        if day in seen:
            errors.append(f"duplicate official session {day_str} in {hist_file.name}")
            continue
        seen[day] = BarObservation(
            isin=isin,
            session_date=day,
            close=close,
            volume=vol,
            source="EGX_OFFICIAL",
            retrieved_at_utc=cap_dt,
            raw_sha256=digest,
            adjustment_basis=basis,
        )
    return [seen[d] for d in sorted(seen)], errors


def _load_latest_eodhd_by_isin(eodhd_home: Path) -> tuple[dict[str, tuple[str, list[BarObservation]]], list[str]]:
    found: dict[str, tuple[str, list[BarObservation]]] = {}
    errors: list[str] = []
    if not eodhd_home.is_dir():
        return found, errors
    for day_dir in sorted(eodhd_home.glob("????-??-??"), reverse=True):
        if not day_dir.is_dir():
            continue
        for ticker_dir in sorted(day_dir.iterdir()):
            if not ticker_dir.is_dir() or not _TICKER_RE.fullmatch(ticker_dir.name):
                continue
            case_file = ticker_dir / "case.json"
            raw_file = ticker_dir / "eodhd.json"
            if not case_file.is_file() or not raw_file.is_file():
                continue
            try:
                case = json.loads(case_file.read_text(encoding="utf-8-sig"))
                if not isinstance(case, dict):
                    errors.append(f"{ticker_dir}: case.json is not an object")
                    continue
                isin = str(case.get("isin") or "")
                if not isin or isin in found:
                    continue
                cap_dt = datetime.fromisoformat(str(case.get("captured_at")))
                if cap_dt.tzinfo is None:
                    errors.append(f"{ticker_dir}: naive captured_at")
                    continue
                raw = raw_file.read_bytes()
                digest = hashlib.sha256(raw).hexdigest()
                expected_sha = (case.get("eodhd") or {}).get("sha256") if isinstance(case.get("eodhd"), dict) else None
                if isinstance(expected_sha, str) and expected_sha and digest != expected_sha:
                    errors.append(f"{ticker_dir}: eodhd.json sha256 mismatch")
                    continue
                rows = json.loads(raw.decode("utf-8-sig"), parse_float=Decimal)
                if not isinstance(rows, list):
                    errors.append(f"{ticker_dir}: eodhd.json is not a list")
                    continue
                seen_dates: dict[date, BarObservation] = {}
                for row in rows:
                    if not isinstance(row, dict):
                        continue
                    day = date.fromisoformat(str(row["date"]))
                    close = Decimal(str(row["close"]))
                    vol_raw = row.get("volume")
                    vol = Decimal(str(vol_raw)) if vol_raw is not None else None
                    if day in seen_dates:
                        errors.append(f"{ticker_dir}: duplicate EODHD date {day.isoformat()}")
                        continue
                    seen_dates[day] = BarObservation(
                        isin=isin,
                        session_date=day,
                        close=close,
                        volume=vol,
                        source="EODHD",
                        retrieved_at_utc=cap_dt,
                        raw_sha256=digest,
                        adjustment_basis="EODHD_CLOSE",
                    )
                found[isin] = (str(case.get("symbol") or f"{ticker_dir.name}.EGX"), [seen_dates[d] for d in sorted(seen_dates)])
            except (OSError, UnicodeDecodeError, ValueError, KeyError, ArithmeticError, TypeError) as exc:
                errors.append(f"{ticker_dir}: {exc}")
                continue
    return found, errors


def reconcile_eodhd_vs_official(
    market_home: Path,
    eodhd_home: Path,
    *,
    official_bars_cache: dict[str, tuple[list[BarObservation], list[str]]] | None = None,
) -> dict[str, Any]:
    """Compare retained EODHD histories against official EGX snapshot histories read-only."""
    snap_path = latest_snapshot(market_home)
    if snap_path is None:
        return {
            "status": "NO_OFFICIAL_SNAPSHOT",
            "admission": "RESEARCH_ONLY",
            "infers_exchange_closure": False,
            "stocks_compared": 0,
            "stocks": [],
        }
    snap = json.loads(snap_path.read_text(encoding="utf-8-sig"))
    cards = {str(c.get("isin") or ""): c for c in snap.get("securities", []) if isinstance(c, dict)}
    eodhd_by_isin, eodhd_load_errors = _load_latest_eodhd_by_isin(eodhd_home)

    stocks: list[dict[str, Any]] = []
    totals = {status.value: 0 for status in ReconciliationStatus}
    for isin, (eodhd_symbol, eodhd_bars) in sorted(eodhd_by_isin.items()):
        card = cards.get(isin, {})
        if official_bars_cache is not None and isin in official_bars_cache:
            official_bars, load_errors = official_bars_cache[isin]
        else:
            official_bars, load_errors = _load_official_bars(market_home, card)
        summary = reconcile_series(official_bars, eodhd_bars, isin=isin)
        for status, cnt in summary.counts.items():
            totals[status.value] += cnt
        stocks.append(
            {
                "isin": isin,
                "symbol": card.get("symbol") or (card.get("provider_tickers") or {}).get("egx") or eodhd_symbol,
                "eodhd_symbol": eodhd_symbol,
                "official_bars": len(official_bars),
                "eodhd_bars": len(eodhd_bars),
                "total_dates": summary.total_dates,
                "counts": {status.value: cnt for status, cnt in summary.counts.items() if cnt},
                "conflict_count": len(summary.conflicts),
                "sample_conflicts": [
                    {
                        "session_date": str(c.session_date),
                        "status": c.status.value,
                        "primary_close": str(c.primary_close) if c.primary_close is not None else None,
                        "secondary_close": str(c.secondary_close) if c.secondary_close is not None else None,
                        "ratio": f"{c.ratio:.4f}" if c.ratio is not None else None,
                    }
                    for c in summary.conflicts[:5]
                ],
                "load_errors": load_errors,
            }
        )

    return {
        "status": "OK",
        "admission": "RESEARCH_ONLY",
        "infers_exchange_closure": False,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "snapshot_file": snap_path.name,
        "stocks_compared": len(stocks),
        "totals_by_status": totals,
        "eodhd_load_errors": eodhd_load_errors,
        "stocks": stocks,
    }


def run_enrichment(
    *,
    market_home: Path,
    eodhd_home: Path,
    disclosure_home: Path,
    macro_home: Path,
    out_dir: Path,
    run_macro: bool = True,
    run_corporate_actions: bool = True,
    run_network: bool | None = None,
    stockanalysis_limit: int = 15,
    run_eodhd_splits: bool = False,
) -> dict[str, Any]:
    """Run non-EGX enrichment tasks and save JSON summaries under ``out_dir``."""
    out_dir.mkdir(parents=True, exist_ok=True)
    effective_network = run_macro if run_network is None else run_network
    macro_summary: dict[str, Any] | None = None
    if run_macro:
        macro_summary = collect_egypt_macro(macro_home)

    ledger_path = disclosure_home / "disclosure_recovery.sqlite"
    if ledger_path.is_file():
        tagged = tag_recovery_ledger(ledger_path, sample_limit=50)
    else:
        tagged = {
            "status": "UNAVAILABLE",
            "reason": "disclosure_recovery.sqlite not found",
            "total_sightings": 0,
            "counts_by_primary_tag": {},
            "recent_samples": [],
            "admits_financial_figures": False,
        }
    _atomic_write_json(out_dir / "tagged_disclosures.json", tagged)

    recon = reconcile_eodhd_vs_official(market_home, eodhd_home)
    _atomic_write_json(out_dir / "reconciliation_summary.json", recon)

    from egxlab.staging.research_admission_check import evaluate_admission_readiness

    readiness = evaluate_admission_readiness(market_home, eodhd_home)
    _atomic_write_json(out_dir / "ADMISSION_READINESS.json", readiness)

    corp_summary: dict[str, Any] | None = None
    if run_corporate_actions:
        corp_summary = build_corporate_actions_summary(
            out_dir,
            disclosure_home=disclosure_home,
            market_home=market_home,
            eodhd_home=eodhd_home,
            recon_summary=recon,
            run_network=effective_network,
            stockanalysis_limit=stockanalysis_limit,
            run_eodhd_splits=run_eodhd_splits,
        )

    return {
        "admission": "RESEARCH_ONLY",
        "production_eligible": False,
        "finished_at_utc": datetime.now(timezone.utc).isoformat(),
        "macro_parsed": macro_summary.get("total_parsed") if macro_summary else None,
        "macro_inserted": macro_summary.get("total_inserted") if macro_summary else None,
        "disclosures_tagged": tagged.get("total_sightings", 0),
        "reconciliation_stocks": recon.get("stocks_compared", 0),
        "admission_counts": readiness.get("counts_by_status") or {},
        "corporate_actions_upcoming": ((corp_summary or {}).get("sources") or {}).get("foudalens", {}).get("upcoming_count"),
        "official_corporate_actions": ((corp_summary or {}).get("sources") or {}).get("egx_official_disclosures", {}).get("action_count"),
        "fundamentals_rows": ((corp_summary or {}).get("sources") or {}).get("tradingview_fundamentals", {}).get("row_count"),
        "stockanalysis_tickers": ((corp_summary or {}).get("sources") or {}).get("stockanalysis_dividends", {}).get("tickers_tracked"),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--market-home", required=True, type=Path)
    parser.add_argument("--eodhd-home", required=True, type=Path)
    parser.add_argument("--disclosure-home", required=True, type=Path)
    parser.add_argument("--macro-home", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--skip-macro", action="store_true")
    parser.add_argument("--skip-corporate-actions", action="store_true")
    parser.add_argument("--offline-corporate-actions", action="store_true")
    parser.add_argument("--stockanalysis-limit", type=int, default=15)
    parser.add_argument("--fetch-eodhd-splits", action="store_true")
    args = parser.parse_args(argv)
    summary = run_enrichment(
        market_home=args.market_home,
        eodhd_home=args.eodhd_home,
        disclosure_home=args.disclosure_home,
        macro_home=args.macro_home,
        out_dir=args.out,
        run_macro=not args.skip_macro,
        run_corporate_actions=not args.skip_corporate_actions,
        run_network=not args.offline_corporate_actions,
        stockanalysis_limit=args.stockanalysis_limit,
        run_eodhd_splits=args.fetch_eodhd_splits,
    )
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["reconcile_eodhd_vs_official", "run_enrichment"]
