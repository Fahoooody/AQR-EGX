from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
import hashlib
import io
import json
import sqlite3
from urllib.error import HTTPError

import pytest

from egxlab import contracts as C
from egxlab.extract.pdf_benchmark import benchmark_pdf_bytes
from egxlab.staging import egx_disclosures as ed
from egxlab.staging import scheduled_disclosures as scheduled
from egxlab.staging.daily_backoff import select_daily_candidates
from egxlab.staging.daily_enrichment import reconcile_eodhd_vs_official, run_enrichment
from egxlab.staging.egypt_macro import (
    MacroFetchError,
    MacroLedger,
    MacroObservation,
    _default_get,
    _validate_indicator,
    parse_open_er_api_response,
)
from egxlab.staging.research_admission_check import evaluate_admission_readiness


def test_select_daily_candidates_skips_recent_waf_failures_unless_forced():
    secs = [
        {"isin": "EGB69881L018", "symbol": None},
        {"isin": "EGS30AL1C012", "symbol": "OLFI.CA"},
        {"isin": "EGS60121C018", "symbol": "COMI.CA"},
        {"isin": "EGS48031C016", "symbol": "ETEL.CA"},
    ]
    # Exact 7-day boundary with today_cairo=2026-11-28 (cutoff=2026-11-21):
    # 2026-11-22 is within 7 days (skipped); 2026-11-21 is 7 days old (retried).
    last_cap = {"EGS60121C018": "2026-11-20T17:30:00+00:00", "EGS48031C016": "2026-11-25T17:30:00+00:00"}
    last_fail = {"EGB69881L018": "2026-11-27", "EGS30AL1C012": "2026-11-22", "EGS60121C018": "2026-11-21"}
    picked = select_daily_candidates(secs, last_cap, last_fail, today_cairo=date(2026, 11, 28), backoff_days=7)
    assert [r["isin"] for r in picked] == ["EGS60121C018", "EGS48031C016"]

    forced = select_daily_candidates(secs, last_cap, last_fail, today_cairo=date(2026, 11, 28), backoff_days=7, force=True)
    assert len(forced) == 4


def test_open_er_api_cross_rates_and_macro_polish():
    raw = json.dumps(
        {
            "result": "success",
            "time_last_update_utc": "Sat, 28 Nov 2026 00:02:31 +0000",
            "rates": {"USD": 1, "EGP": "49.50", "EUR": "0.95", "SAR": "3.75"},
        }
    ).encode("utf-8")
    now = datetime(2026, 11, 28, 13, 0, tzinfo=timezone.utc)
    obs = parse_open_er_api_response(raw, retrieved_at=now, currencies=("USD", "EUR", "SAR"))
    by_ind = {o.indicator: o for o in obs}
    assert by_ind["EGP_USD_MID"].value == Decimal("49.500000")
    assert by_ind["EGP_EUR_MID"].value == (Decimal("49.50") / Decimal("0.95")).quantize(Decimal("0.000001"))
    assert by_ind["EGP_SAR_MID"].value == Decimal("13.200000")
    assert by_ind["EGP_USD_MID"].source_tier == "PUBLIC_FX_AGGREGATOR_UNVERIFIED_PRIMARY"
    assert by_ind["EGP_USD_MID"].available_at_utc is None

    with pytest.raises(MacroFetchError):
        _default_get("https://evil.example/v6/latest/USD")
    with pytest.raises(MacroFetchError):
        _default_get("https://user:pass@api.worldbank.org/v2/country/EGY")
    with pytest.raises(ValueError):
        _validate_indicator("..")


def test_macro_ledger_multi_revision_and_round2_guards(tmp_path):
    ledger = MacroLedger(tmp_path / "macro.sqlite")
    t1 = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)
    t2 = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)
    o1 = MacroObservation("WB", "OFFICIAL", "CPI", "CPI", "EGY", "2024", Decimal("28.25"), "%", t1.isoformat(), None, "a" * 64, "https://api.worldbank.org/x")
    o2 = MacroObservation("WB", "OFFICIAL", "CPI", "CPI", "EGY", "2024", Decimal("28.30"), "%", t2.isoformat(), None, "b" * 64, "https://api.worldbank.org/x")
    assert ledger.record_fetch(source="WB", source_url="u", recorded_at=t1, http_status=200, raw_sha256="a" * 64, byte_count=10, observations=[o1]) == 1
    assert ledger.record_fetch(source="WB", source_url="u", recorded_at=t2, http_status=200, raw_sha256="b" * 64, byte_count=10, observations=[o2]) == 1
    with sqlite3.connect(ledger.path) as conn:
        assert conn.execute("SELECT count(*) FROM macro_observations").fetchone()[0] == 2

    # Bool rejected as page_size / page
    with pytest.raises(ValueError):
        ed.build_payload(page_size=True)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        ed.build_financial_statements_payload(page=True)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        scheduled._validated_page_size("true")

    # LOAD_FAILED preserved in pdf_benchmark
    import pymupdf
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "hello")
    raw_pdf = doc.tobytes()
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr("egxlab.extract.pdf_benchmark.probe_available_engines", lambda: {
            "pymupdf": {"status": "INSTALLED", "version": "1"},
            "docling": {"status": "LOAD_FAILED", "version": None},
            "paddleocr": {"status": "NOT_INSTALLED", "version": None},
            "ocrmypdf": {"status": "NOT_INSTALLED", "version": None},
        })
        bench = benchmark_pdf_bytes(raw_pdf, fetched_at=t1, origin=C.Origin.DEMO)
        assert bench["engines"]["docling"]["status"] == "LOAD_FAILED"


def test_reconcile_eodhd_vs_official_and_admission_readiness(tmp_path):
    market_home = tmp_path / "market"
    (market_home / "history").mkdir(parents=True)
    eodhd_home = tmp_path / "eodhd"
    stock_dir = eodhd_home / "2026-11-28" / "COMI"
    stock_dir.mkdir(parents=True)

    hist_bytes = json.dumps(
        {
            "schema": "egx.history/1",
            "isin": "EGS60121C018",
            "points": [
                {"session": "2026-11-25", "close": "100.00", "volume": 1000, "price_basis": "UNVERIFIED", "capture": "20261125T173000Z_48"},
                {"session": "2026-11-26", "close": "101.00", "volume": 1200, "price_basis": "UNVERIFIED", "capture": "2026-11-26T17:30:00+00:00"},
            ],
        }
    ).encode("utf-8")
    series_id = hashlib.sha256(hist_bytes).hexdigest()
    (market_home / "history" / f"{series_id}.json").write_bytes(hist_bytes)
    snap = {
        "schema": "aqr.market.snapshot/1",
        "built_at_utc": "2026-11-28T12:00:00+00:00",
        "outcome": {"state": "PARTIAL", "publishable": True},
        "securities": [
            {"isin": "EGS60121C018", "symbol": "COMI.CA", "history": {"available": True, "series_id": series_id}},
            {"isin": "EGS99999C019", "symbol": "MISS.CA", "history": {"available": False, "series_id": None}},
        ],
    }
    (market_home / "market_snapshot_20261128T120000Z.json").write_text(json.dumps(snap), encoding="utf-8")

    (stock_dir / "case.json").write_text(
        json.dumps({"isin": "EGS60121C018", "symbol": "COMI.EGX", "captured_at": "2026-11-28T10:00:00+00:00"}),
        encoding="utf-8",
    )
    (stock_dir / "eodhd.json").write_text(
        json.dumps([
            {"date": "2026-11-25", "close": 100.00, "volume": 1000},
            {"date": "2026-11-25", "close": 100.00, "volume": 1000},
            {"date": "2026-11-26", "close": 101.00, "volume": 1200},
        ]),
        encoding="utf-8",
    )

    recon = reconcile_eodhd_vs_official(market_home, eodhd_home)
    assert recon["stocks_compared"] == 1
    assert recon["totals_by_status"]["MATCH"] == 2
    assert recon["infers_exchange_closure"] is False
    assert any("duplicate EODHD date 2026-11-25" in err for err in recon["eodhd_load_errors"])

    adm = evaluate_admission_readiness(market_home, eodhd_home, min_bars=2)
    assert adm["admission"] == "RESEARCH_ONLY"
    assert adm["calendar_verified"] is False
    assert adm["canonical_admitted"] is False
    assert adm["counts_by_status"] == {
        "ELIGIBLE_RESEARCH_ONLY": 1,
        "QUARANTINED_CONFLICT": 0,
        "INSUFFICIENT_HISTORY": 1,
        "EXCLUDED_NON_EQUITY": 0,
    }

    # Verify QUARANTINED_CONFLICT on missing/SHA-mismatched/QUARANTINED history + EXCLUDED_NON_EQUITY for FUND
    tampered_sha = hashlib.sha256(b"{}").hexdigest()
    (market_home / "history" / f"{tampered_sha}.json").write_bytes(b"[]")
    snap["securities"].extend(
        [
            {"isin": "EGS11111C011", "symbol": "BADSHA.CA", "history": {"available": True, "series_id": "f" * 64}},
            {"isin": "EGS22222C012", "symbol": "QUAR.CA", "history": {"available": True, "series_id": tampered_sha, "quality": "QUARANTINED"}},
            {"isin": "EGS33333C013", "symbol": "ETF1.CA", "instrument_type": "FUND", "history": {"available": True, "series_id": series_id}},
        ]
    )
    (market_home / "market_snapshot_20261128T130000Z.json").write_text(json.dumps(snap), encoding="utf-8")
    adm2 = evaluate_admission_readiness(market_home, eodhd_home, min_bars=2)
    by_sym = {row["symbol"]: row for row in adm2["securities"]}
    assert by_sym["BADSHA.CA"]["status"] == "QUARANTINED_CONFLICT"
    assert "missing_history_file" in by_sym["BADSHA.CA"]["reasons"]
    assert by_sym["QUAR.CA"]["status"] == "QUARANTINED_CONFLICT"
    assert "official_history_quarantined" in by_sym["QUAR.CA"]["reasons"]
    assert by_sym["ETF1.CA"]["status"] == "EXCLUDED_NON_EQUITY"
    assert "non_equity_instrument:FUND" in by_sym["ETF1.CA"]["reasons"]

    enrich_out = tmp_path / "out"
    res = run_enrichment(
        market_home=market_home,
        eodhd_home=eodhd_home,
        disclosure_home=tmp_path / "missing_disc",
        macro_home=tmp_path / "missing_macro",
        out_dir=enrich_out,
        run_macro=False,
    )
    assert res["reconciliation_stocks"] == 1
    assert (enrich_out / "reconciliation_summary.json").is_file()


def test_macro_custom_fetcher_http_status_and_cli_skip_open_er(tmp_path, monkeypatch):
    from egxlab.staging import egypt_macro as em

    summary = em.collect_egypt_macro(
        tmp_path / "macro_http",
        fetcher=lambda _url: (503, b"service unavailable"),
        wb_indicators=("FR.INR.LEND",),
        imf_indicators=(),
        include_cbe_mirror=False,
        include_open_er_api=False,
    )
    assert summary["fetches"][0]["status"] == "ERROR"
    assert summary["fetches"][0]["http_status"] == 503

    calls: list[dict[str, object]] = []
    monkeypatch.setattr(em, "collect_egypt_macro", lambda out, **kw: calls.append({"out": out, **kw}) or {"ok": True})
    assert em.main(["--out", str(tmp_path / "macro_cli"), "--skip-open-er"]) == 0
    assert calls == [{"out": tmp_path / "macro_cli", "include_cbe_mirror": False, "include_open_er_api": False}]
