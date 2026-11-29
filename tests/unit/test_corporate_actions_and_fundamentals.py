from __future__ import annotations

from datetime import date, datetime, timezone
import json
import sqlite3
from types import SimpleNamespace

from starlette.testclient import TestClient

from egxlab.api.app import create_app
from egxlab.api.enrichment_view import corporate_actions_overview, fundamentals_overview
from egxlab.api.service import ReadService
from egxlab.config import load_settings
from egxlab.market.build import SCHEMA as SNAPSHOT_SCHEMA, write_snapshot
from egxlab.staging.corporate_actions import (
    FOUDALENS_URL,
    STOCKANALYSIS_DIV_URL,
    TRADINGVIEW_SCAN_URL,
    build_corporate_actions_summary,
    collect_eodhd_targeted_splits,
    extract_official_egx_corporate_actions,
    parse_foudalens_corporate_actions_html,
    parse_stockanalysis_dividend_json,
)
from egxlab.staging.daily_enrichment import run_enrichment

SAMPLE_FOUDALENS_HTML = b"""
<html><body><main>
  <h2>Coming up</h2>
  <ul>
    <li class="relative px-1">
      <div class="date"><bdi>30</bdi><bdi>Nov</bdi><div class="text-[10px] text-muted">Pays out</div></div>
      <div>
        <span><bdi>17.5 EGP</bdi></span>
        <span class="rounded-md border">Cash dividend</span>
        <div><bdi>MPCI</bdi></div>
        <p>Coupon 22 \xb7 record date 25 Nov</p>
      </div>
      <a aria-label="MPCI, Cash dividend" href="/en/stock/MPCI.CA"></a>
    </li>
    <li class="relative px-1">
      <div class="date"><bdi>04</bdi><bdi>Jan</bdi><div class="text-[10px] text-muted">Meeting</div></div>
      <div>
        <span class="text-[15px] font-medium">Extraordinary assembly</span>
        <div><bdi>POUL</bdi></div>
      </div>
      <a aria-label="POUL, Extraordinary assembly" href="/en/news/297135"></a>
    </li>
  </ul>
  <h2>Already happened</h2>
  <ul>
    <li class="relative px-1">
      <div class="date"><bdi>20</bdi><bdi>Nov</bdi><div class="text-[10px] text-muted">Pays out</div></div>
      <div>
        <span><bdi>2.5 EGP</bdi></span>
        <span class="rounded-md border">Cash dividend</span>
        <div><bdi>COMI</bdi></div>
      </div>
      <a aria-label="COMI, Cash dividend" href="/en/stock/COMI.CA"></a>
    </li>
  </ul>
</main></body></html>
"""

SAMPLE_STOCKANALYSIS_COMI = {
    "type": "data",
    "nodes": [
        {"type": "data", "data": [None]},
        {"type": "data", "data": [{"symbol": 1}, "COMI"]},
        {
            "type": "data",
            "data": [
                {"infoBox": 1, "infoTable": 2, "history": 9},
                "CIB annual dividend",
                {"yield": 3, "annual": 4, "exdiv": 5, "frequency": 6, "payoutRatio": 7, "growth": 8},
                "4.83%",
                "6.00 EGP",
                "Apr 7, 2026",
                "Annual",
                "34.89%",
                "164.00%",
                [10],
                {"dt": 11, "amt": 12, "dec": 13, "record": 14, "pay": 15},
                "2026-04-07",
                "6.000 EGP",
                "n/a",
                "2026-04-08",
                "2026-04-09",
            ],
        },
    ],
}

SAMPLE_TRADINGVIEW_SCAN = {
    "totalCount": 2,
    "data": [
        {
            "s": "EGX:COMI",
            "d": [
                "COMI", "CIB Egypt", 125.12, 1.2, 875091, 423088449646,
                4.8, 6.0, 6.0, 1794294000, 1803470400, 6.34, 1.65, 29.23, 3405140000,
                "Finance", "Regional Banks",
            ],
        },
        {
            "s": "EGX:BADNAN",
            "d": [
                "BADNAN", "Test NaN", float("nan"), 0.0, 0, None,
                None, None, None, None, None, None, None, None, None,
                "Industrial", "Other",
            ],
        },
    ],
}


def _seed_disclosure_db(db_path):
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "CREATE TABLE recovery_sighting (code INTEGER, captured_at TEXT, content_sha256 TEXT, "
            "heading_en TEXT, heading_ar TEXT, source_published_raw TEXT, page_sha256 TEXT)"
        )
        conn.execute(
            "INSERT INTO recovery_sighting VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                298648,
                "2026-11-26T12:00:00+00:00",
                "sha_bonus",
                "Egyptian Media Production City (MPRC.CA) Declares a Stock Dividends",
                "المصرية لمدينة الانتاج الاعلامي (MPRC.CA) تعلن عن توزيع أسهم مجانية",
                "2026-11-26T11:57:07",
                "pg1",
            ),
        )
        conn.execute(
            "INSERT INTO recovery_sighting VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                298686,
                "2026-11-26T17:00:00+00:00",
                "sha_bond",
                "Capital Securitization (EGBCPSC2P12HCF) Declares Bond Dividends for Coupon No. (17)",
                "سندات كابيتال للتوريق (EGBCPSC2P12HCF) يعلن عن توزيع كوبون السند رقم (17)",
                "2026-11-26T16:55:49",
                "pg2",
            ),
        )
        conn.execute(
            "INSERT INTO recovery_sighting VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                298690,
                "2026-11-26T18:00:00+00:00",
                "sha_fin",
                "CIB (COMI.CA) Standalone Financial Statements",
                "القوائم المالية المستقلة للبنك التجاري الدولي",
                "2026-11-26T18:00:00",
                "pg3",
            ),
        )
        conn.commit()


def _seed_market_snapshot(market_home):
    market_home.mkdir(parents=True, exist_ok=True)
    snap = {
        "schema": SNAPSHOT_SCHEMA,
        "built_at_utc": "2026-11-29T12:00:00+00:00",
        "outcome": {"state": "OK", "publishable": True},
        "securities": [
            {
                "isin": "EGS69101C011",
                "instrument_type": "EQUITY",
                "provider_tickers": {"egx": "TMGH.CA"},
                "traded_value": {"amount": 5000000},
                "volume": {"value": 100000},
            },
            {
                "isin": "EGS60121C018",
                "instrument_type": "EQUITY",
                "provider_tickers": {"egx": "COMI.CA"},
                "traded_value": {"amount": 9000000},
                "volume": {"value": 200000},
            },
            {
                "isin": "EGB60000B001",
                "instrument_type": "BOND",
                "provider_tickers": {"egx": "TBOND1"},
                "traded_value": {"amount": 99000000},
            },
        ],
    }
    write_snapshot(snap, market_home)


def test_parsers_and_extractor_unit(tmp_path):
    html_with_commas = SAMPLE_FOUDALENS_HTML.replace(b"17.5 EGP", b"1,250.50 EGP").replace(
        b'aria-label="POUL, Extraordinary assembly"',
        b'aria-label="Cairo Poultry Company, Extraordinary assembly"',
    )
    fl = parse_foudalens_corporate_actions_html(html_with_commas, reference_date=date(2026, 11, 29))
    assert fl["status"] == "OK"
    assert fl["event_count"] == 3
    assert fl["counts_by_section"] == {"UPCOMING": 2, "PAST": 1}
    ev0, ev1, ev2 = fl["items"]
    assert ev0["ticker"] == "MPCI"
    assert ev0["event_date"] == "2026-11-30"
    assert ev0["amount_decimal"] == "1250.50"
    assert ev0["currency"] == "EGP"
    # Multi-word company aria-label does not shadow <bdi>POUL</bdi>; Dec/Jan boundary resolves forward to 2027-01-04
    assert ev1["ticker"] == "POUL"
    assert ev1["event_date"] == "2027-01-04"
    assert ev1["egx_news_code"] == 297135
    assert ev2["ticker"] == "COMI"
    assert ev2["section"] == "PAST"

    # Boolean values in devalue pool must NOT be treated as integer indices
    sa_bool = json.loads(json.dumps(SAMPLE_STOCKANALYSIS_COMI))
    sa_bool["nodes"][2]["data"][10]["dec"] = False
    sa = parse_stockanalysis_dividend_json("COMI", json.dumps(sa_bool).encode("utf-8"))
    assert sa["status"] == "OK"
    assert sa["info_table"]["annual"] == "6.00 EGP"
    assert sa["history"][0]["declared_date"] is None
    assert sa["history"][0]["amount_decimal"] == "6.000"
    assert sa["history"][0]["ex_date"] == "2026-04-07"

    db_path = tmp_path / "disc" / "disclosure_recovery.sqlite"
    _seed_disclosure_db(db_path)
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "INSERT INTO recovery_sighting VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                298699,
                "2026-11-26T19:00:00+00:00",
                "sha_pref",
                "EGM (2026) Notice (USD) Commercial International Bank (COMI.CA) Declares Dividends",
                "",
                "2026-11-26T19:00:00",
                "pg4",
            ),
        )
        conn.commit()
    off = extract_official_egx_corporate_actions(db_path)
    assert off["status"] == "OK"
    assert off["action_count"] == 3
    by_code = {x["code"]: x for x in off["items"]}
    assert by_code[298648]["ticker"] == "MPRC"
    assert by_code[298648]["action_type"] == "STOCK_DIVIDEND_BONUS"
    assert by_code[298686]["coupon_number"] == 17
    assert by_code[298686]["action_type"] == "BOND_COUPON"
    assert by_code[298699]["ticker"] == "COMI"


def test_build_summary_eodhd_splits_and_views(tmp_path):
    disc = tmp_path / "disc"
    mkt = tmp_path / "mkt"
    out = tmp_path / "enrich"
    eodhd = tmp_path / "eodhd"
    macro = tmp_path / "macro"
    _seed_disclosure_db(disc / "disclosure_recovery.sqlite")
    _seed_market_snapshot(mkt)

    def mock_fetcher(url, *, method="GET", body=None, headers=None):
        if url == FOUDALENS_URL:
            return 200, SAMPLE_FOUDALENS_HTML
        if url == TRADINGVIEW_SCAN_URL:
            return 200, json.dumps(SAMPLE_TRADINGVIEW_SCAN, allow_nan=True).replace("NaN", "null").encode("utf-8")
        if url == STOCKANALYSIS_DIV_URL.format(ticker="COMI"):
            return 200, json.dumps(SAMPLE_STOCKANALYSIS_COMI).encode("utf-8")
        if url == STOCKANALYSIS_DIV_URL.format(ticker="TMGH"):
            return 404, b"not found"
        if "eodhd.com/api/splits/WKOL.EGX" in url:
            return 200, json.dumps([{"date": "2025-06-01", "split": "3/2"}]).encode("utf-8")
        if "eodhd.com/api/splits/LUTS.EGX" in url:
            return 429, b"rate limit"
        return 500, b"unexpected"

    recon = {
        "stocks": [
            {"symbol": "WKOL.CA", "eodhd_symbol": "WKOL.EGX", "counts": {"SPLIT_OR_BASIS_DIFF": 12}},
            {"symbol": "LUTS.CA", "eodhd_symbol": "LUTS.EGX", "counts": {"SPLIT_OR_BASIS_DIFF": 3}},
        ]
    }

    summary = build_corporate_actions_summary(
        out,
        disclosure_home=disc,
        market_home=mkt,
        recon_summary=recon,
        run_network=True,
        stockanalysis_limit=5,
        run_eodhd_splits=True,
        eodhd_token="test_secret_token_1234",
        fetcher=mock_fetcher,
        reference_date=date(2026, 11, 29),
        delay_seconds=0.0,
    )
    assert summary["status"] == "OK"
    assert summary["sources"]["egx_official_disclosures"]["action_count"] == 2
    assert summary["sources"]["foudalens"]["upcoming_count"] == 2
    assert summary["sources"]["tradingview_fundamentals"]["row_count"] == 2
    assert summary["sources"]["stockanalysis_dividends"]["tickers_with_history"] == 1
    assert summary["sources"]["eodhd_splits"]["status"] == "QUOTA_EXHAUSTED"
    # Verify real snapshot liquidity ranking puts COMI (9M) before TMGH (5M) and excludes TBOND1 (BOND)
    sa_stored = json.loads((out / "stockanalysis_dividends.json").read_text(encoding="utf-8"))
    assert sa_stored["batch_attempted"] == ["COMI", "TMGH"]

    # run_network=False prevents EODHD splits call even when run_eodhd_splits=True
    offline_summary = build_corporate_actions_summary(
        out,
        disclosure_home=disc,
        market_home=mkt,
        recon_summary=recon,
        run_network=False,
        run_eodhd_splits=True,
        fetcher=lambda *_a, **_kw: (_ for _ in ()).throw(AssertionError("no network allowed")),
    )
    assert offline_summary["status"] == "OK"

    # Never leak API token anywhere in saved files
    for fp in out.glob("*.json"):
        assert "test_secret_token_1234" not in fp.read_text(encoding="utf-8")

    # API routes + real vs demo isolation + invalid query params
    real_home = tmp_path / "real_home"
    st_real = load_settings(None, home=real_home, mode="real")
    st_real.db_path.parent.mkdir(parents=True, exist_ok=True)
    app = create_app(st_real, port=18770, market_home=mkt, macro_home=macro, disclosure_home=disc, enrichment_home=out)
    client = TestClient(app, base_url="http://127.0.0.1:18770")

    r_ca = client.get("/api/v1/research/corporate-actions?ticker=COMI")
    assert r_ca.status_code == 200
    d_ca = r_ca.json()["data"]
    assert d_ca["status"] == "OK"
    assert d_ca["admission"] == "RESEARCH_ONLY"
    assert len(d_ca["stockanalysis_summary"]["dividends"]) == 1
    assert d_ca["stockanalysis_summary"]["dividends"][0]["ticker"] == "COMI"

    r_fn = client.get("/api/v1/research/fundamentals?q=Finance")
    assert r_fn.status_code == 200
    d_fn = r_fn.json()["data"]
    assert d_fn["status"] == "OK"
    assert d_fn["filtered_count"] == 1
    assert d_fn["rows"][0]["symbol"] == "COMI"

    for bad_path in (
        "/api/v1/research/corporate-actions?limit=0",
        "/api/v1/research/corporate-actions?limit=251",
        "/api/v1/research/corporate-actions?limit=abc",
        "/api/v1/research/corporate-actions?section=bad",
        "/api/v1/research/fundamentals?limit=351",
    ):
        assert client.get(bad_path).status_code == 400

    # Demo mode must degrade cleanly to UNAVAILABLE
    st_demo = load_settings(None, home=tmp_path / "demo_home", mode="demo")
    svc_demo = ReadService(st_demo)
    assert corporate_actions_overview(svc_demo, out).data.status == "UNAVAILABLE"
    assert fundamentals_overview(svc_demo, out).data.status == "UNAVAILABLE"

    # Hydrogen tool & quota guardrail checks (.CA stripped cleanly on fundamentals)
    hg = app.state.hydrogen
    ctx = SimpleNamespace(ui_actions=[], allow_live_quota=False)
    hg_out, ok_read, _ = hg._invoke_tool("get_corporate_actions_and_fundamentals", {"ticker": "COMI.CA"}, ctx)
    assert ok_read is True
    assert hg_out["fundamentals"]["rows"][0]["symbol"] == "COMI"

    dry_res, ok_dry, _ = hg._invoke_tool("run_data_collection", {"target": "corporate_actions_refresh", "dry_run": True}, ctx)
    assert ok_dry is True and dry_res["dry_run"] is True

    refused_splits, ok_ref, _ = hg._invoke_tool("run_data_collection", {"target": "eodhd_splits", "dry_run": False}, ctx)
    assert ok_ref is False and "Allow live quota collection" in refused_splits["message"]

    # Targeted EODHD no-token check
    res_nokey = collect_eodhd_targeted_splits(tmp_path / "sp_nokey", recon, max_calls=2, token=None)
    assert res_nokey["status"] == "KEY_REQUIRED"

    # daily_enrichment with run_macro=False runs strictly offline (0 network requests)
    monkeypatch_guard_called: list[str] = []

    def forbid_network(*_a, **_kw):
        monkeypatch_guard_called.append("called")
        raise AssertionError("network must not be called when run_macro=False")

    import egxlab.staging.corporate_actions as ca_mod

    orig_fetcher = ca_mod.default_fetcher
    ca_mod.default_fetcher = forbid_network
    try:
        enr_out = run_enrichment(
            market_home=mkt,
            eodhd_home=eodhd,
            disclosure_home=disc,
            macro_home=macro,
            out_dir=out,
            run_macro=False,
        )
    finally:
        ca_mod.default_fetcher = orig_fetcher
    assert monkeypatch_guard_called == []
    assert enr_out["disclosures_tagged"] == 3
    assert enr_out["official_corporate_actions"] == 2
