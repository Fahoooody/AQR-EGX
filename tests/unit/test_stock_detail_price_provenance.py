"""T-106 regressions: Stock Detail price date, chart end, and scoped capture-failure provenance.

All fixtures are synthetic, clearly labeled snapshots written under ``tmp_path`` and modeled directly
on the retained 2026-11-19, 2026-11-21, and 2026-10-25 market snapshots without reading any live
collector or owner market-home directory.
"""
from __future__ import annotations

import hashlib
import json
import warnings
from datetime import date
from pathlib import Path

warnings.filterwarnings("ignore", category=DeprecationWarning)
from starlette.testclient import TestClient  # noqa: E402

from egxlab.api import contracts as A  # noqa: E402
from egxlab.api.app import create_app  # noqa: E402
from egxlab.config import load_settings  # noqa: E402

PORT = 8806
ORIGIN = f"http://127.0.0.1:{PORT}"

COMI_ISIN = "EGS60121C018"
CFGH_ISIN = "EGS672I2C014"
SWDY_ISIN = "EGS3G0Z1C014"
BOND_ISIN = "EGB69881L018"


def _write_series(market_home: Path, isin: str, points: list[dict], source: str = "EGX_PUBLIC_BETA") -> str:
    payload = {"schema": "aqr.market.history/1", "isin": isin, "source": source, "price_basis": "UNKNOWN", "points": points}
    raw = json.dumps(payload, sort_keys=True).encode("utf-8")
    series_id = hashlib.sha256(raw).hexdigest()
    hdir = market_home / "history"
    hdir.mkdir(parents=True, exist_ok=True)
    (hdir / f"{series_id}.json").write_bytes(raw)
    return series_id


def _write_snapshot(market_home: Path, filename: str, doc: dict) -> None:
    market_home.mkdir(parents=True, exist_ok=True)
    (market_home / filename).write_text(json.dumps(doc), encoding="utf-8")


def _client(tmp_path: Path, market_home: Path) -> TestClient:
    st = load_settings(None, home=tmp_path / "home", mode="demo")
    return TestClient(create_app(st, port=PORT, token="tok-t106", market_home=market_home), base_url=ORIGIN)


def _get_card(client: TestClient, isin: str) -> A.MarketSecurityCard:
    r = client.get(f"/api/v1/market/securities/{isin}")
    assert r.status_code == 200, (isin, r.status_code, r.text[:400])
    body = r.json()
    A.Meta.model_validate(body["meta"])
    return A.MarketSecurityCard.model_validate(body["data"])


def _base_card(
    *,
    isin: str,
    name_en: str,
    ticker: str,
    currency: str = "EGP",
    instrument_type: str = "EQUITY",
    quote: dict | None,
    history: dict,
    warnings_list: list[str] | None = None,
    states: dict | None = None,
    volume: dict | None = None,
) -> dict:
    return {
        "isin": isin,
        "name_en": name_en,
        "name_ar": None,
        "instrument_type": instrument_type,
        "instrument_type_basis": "DEFAULT_EQUITY" if instrument_type == "EQUITY" else "SOURCE_TYPE_FIELD",
        "currency": currency,
        "provider_tickers": {"egx": ticker, "yahoo": None, "mubasher": ticker.split(".")[0]},
        "admission": {"research_admission": "NOT_ADMITTED", "reason": "Synthetic T-106 fixture."},
        "latest_quote": quote,
        "volume": volume if volume is not None else {"value": 1000, "state": "OBSERVED", "source": "EGX_PUBLIC_BETA"},
        "traded_value": {"amount": 100000.0, "currency": currency, "kind": "ACTUAL_REPORTED", "source": "EGX_PUBLIC_BETA", "note": "fixture"},
        "trade_count": {"value": 50, "state": "OBSERVED", "source": "EGX_PUBLIC_BETA"},
        "sources": [],
        "financials": [],
        "announcements": [],
        "corporate_actions": [],
        "warnings": list(warnings_list or []),
        "derived": {},
        "history": history,
        "states": states or {"missing": [], "stale": [], "conflicts": [], "quarantined": [], "failed": []},
        "display_labels": ["Observed", "Needs review"],
    }


def test_case1_failed_whole_market_capture_propagates_to_affected_card_only(tmp_path: Path):
    """Modeled on 2026-11-19 COMI: egx_whole_market FAILED (SNAPSHOT_ABORTED) while older 15 Nov quote remains visible."""
    mh = tmp_path / "market_20261119"
    sid = _write_series(
        mh,
        COMI_ISIN,
        [
            {"session": "2026-11-14", "close": 127.10, "volume": 2100000},
            {"session": "2026-11-15", "close": 128.82, "volume": 3444823},
        ],
    )
    doc = {
        "schema": "aqr.market.snapshot/1",
        "built_at_utc": "2026-11-19T17:35:45.297394+00:00",
        "published_at_utc": "2026-11-19T17:36:32.140036+00:00",
        "outcome": {
            "state": "PARTIAL",
            "publishable": True,
            "exit_code": 2,
            "failed_components": ["egx_whole_market", "mubasher"],
            "reasons": [
                "egx_whole_market is FAILED — SNAPSHOT_ABORTED: The collector discarded the whole-market snapshot: URLError: <urlopen error [Errno 11001] getaddrinfo failed>.",
            ],
        },
        "collection": [
            {
                "component": "egx_whole_market",
                "label": "Whole-market snapshot (EGX official)",
                "state": "FAILED",
                "latest_success": {
                    "session_date": "2026-11-16",
                    "collected_at_utc": "2026-11-16T17:30:07.349218+00:00",
                    "rows": 222,
                    "capture": "20261116T173007344090Z_783",
                },
                "latest_attempt": {
                    "session_date": "2026-11-19",
                    "collected_at_utc": "2026-11-19T17:30:06.065573+00:00",
                    "status": "failed",
                    "error": "URLError: <urlopen error [Errno 11001] getaddrinfo failed>",
                    "capture": "20261119T173006052900Z_831",
                },
                "freshness_days": 3,
                "errors": [
                    {
                        "code": "SNAPSHOT_ABORTED",
                        "text": "The collector discarded the whole-market snapshot: URLError: <urlopen error [Errno 11001] getaddrinfo failed>.",
                        "action": "The application recovers the retained pages; the collector's failure stands until a run succeeds.",
                    }
                ],
                "notes": [],
            },
            {
                "component": "egx_price_history",
                "label": "Price history (EGX official)",
                "state": "OK",
                "latest_success": {"session_date": "2026-11-19", "collected_at_utc": "2026-11-19T17:30:10+00:00"},
                "latest_attempt": {"session_date": "2026-11-19", "status": "succeeded", "error": None},
                "freshness_days": 0,
                "errors": [],
                "notes": [],
            },
            {
                "component": "mubasher",
                "label": "Mubasher",
                "state": "FAILED",
                "errors": [{"code": "FAILED", "text": "quote for COMI: parser failed"}],
                "notes": [],
            },
        ],
        "securities": [
            _base_card(
                isin=COMI_ISIN,
                name_en="Commercial International Bank-Egypt (CIB)",
                ticker="COMI.CA",
                quote={
                    "source": "EGX_PUBLIC_BETA",
                    "price": 128.82,
                    "price_field": "closePrice",
                    "session_label": "2026-11-15",
                    "session_label_state": "UNVERIFIED",
                    "write_time": "202611161535",
                    "collected_at_utc": "2026-11-16T17:30:07.349218+00:00",
                    "age_days": 3,
                    "session_label_lag_days": 1,
                    "state": "FRESHNESS_UNKNOWN",
                    "capture": "20261116T173007344090Z_783",
                },
                history={
                    "available": True,
                    "source": "EGX_PUBLIC_BETA",
                    "first_session": "2023-10-08",
                    "last_session": "2026-11-15",
                    "n_rows": 735,
                    "price_basis": "UNKNOWN",
                    "quality": "PARSED_RESEARCH_ONLY",
                    "series_id": sid,
                    "notes": ["official close and volume only; no open/high/low is admitted"],
                },
                states={
                    "missing": [],
                    "stale": ["the quote's session label (2026-11-15) is not verified against the trading calendar"],
                    "conflicts": [],
                    "quarantined": [],
                    "failed": ["quote: FAILED - the page text did not contain a price block this parser recognises"],
                },
            )
        ],
    }
    _write_snapshot(mh, "market_snapshot_20261119T173545Z.json", doc)

    card = _get_card(_client(tmp_path, mh), COMI_ISIN)
    assert card.price_status is not None
    assert card.price_status.quote_feed_component == "egx_whole_market"
    assert card.price_status.quote_feed_failure is not None
    assert card.price_status.quote_feed_failure.state == "FAILED"
    assert card.price_status.quote_feed_failure.code == "SNAPSHOT_ABORTED"
    assert "getaddrinfo failed" in card.price_status.quote_feed_failure.reason
    assert card.price_status.quote_feed_failure.attempt_date == date(2026, 11, 19)
    assert card.price_status.quote_feed_failure.last_success_date == date(2026, 11, 16)
    # History feed itself succeeded, so history_feed_failure stays None (scoped to affected feed).
    assert card.price_status.history_feed_failure is None
    assert card.price_status.absence_reason == "CAPTURE_FAILED"
    assert card.price_status.snapshot_built_at_utc is not None
    # states.failed must include egx_whole_market SNAPSHOT_ABORTED (not only Mubasher).
    assert any("SNAPSHOT_ABORTED" in item and "egx_whole_market" in item for item in card.states.failed)
    # Quote date is preserved untouched (never re-dated).
    assert card.latest_quote is not None and card.latest_quote.session_label == date(2026, 11, 15)


def test_unrelated_source_failure_leaves_current_quote_accurate(tmp_path: Path):
    """During a partial market run where mubasher/yahoo/documents fail but egx_whole_market & egx_price_history are OK."""
    mh = tmp_path / "market_partial_ok"
    sid = _write_series(mh, COMI_ISIN, [{"session": "2026-11-19", "close": 127.50, "volume": 2263137}])
    doc = {
        "schema": "aqr.market.snapshot/1",
        "built_at_utc": "2026-11-21T17:32:06+00:00",
        "published_at_utc": "2026-11-21T17:33:00+00:00",
        "outcome": {"state": "PARTIAL", "publishable": True, "exit_code": 2, "failed_components": ["mubasher"]},
        "collection": [
            {"component": "egx_whole_market", "label": "Whole-market snapshot (EGX official)", "state": "OK", "errors": [], "notes": []},
            {"component": "egx_price_history", "label": "Price history (EGX official)", "state": "OK", "errors": [], "notes": []},
            {"component": "mubasher", "label": "Mubasher", "state": "FAILED", "errors": [{"code": "FAILED", "text": "parser error"}], "notes": []},
            {"component": "yahoo_price_history", "label": "Yahoo", "state": "BLOCKED", "errors": [{"code": "INSTRUMENT_TYPE_MISMATCH", "text": "quarantined"}], "notes": []},
        ],
        "securities": [
            _base_card(
                isin=COMI_ISIN,
                name_en="Commercial International Bank-Egypt (CIB)",
                ticker="COMI.CA",
                quote={
                    "source": "EGX_PUBLIC_BETA",
                    "price": 127.5,
                    "price_field": "closePrice",
                    "session_label": "2026-11-19",
                    "session_label_state": "UNVERIFIED",
                    "write_time": "202611191547",
                    "collected_at_utc": "2026-11-21T17:30:04+00:00",
                    "age_days": 0,
                    "session_label_lag_days": 2,
                    "state": "FRESHNESS_UNKNOWN",
                },
                history={
                    "available": True,
                    "source": "EGX_PUBLIC_BETA",
                    "first_session": "2026-11-19",
                    "last_session": "2026-11-19",
                    "n_rows": 1,
                    "price_basis": "UNKNOWN",
                    "quality": "PARSED_RESEARCH_ONLY",
                    "series_id": sid,
                    "notes": [],
                },
            )
        ],
    }
    _write_snapshot(mh, "market_snapshot_20261121T173206Z.json", doc)

    card = _get_card(_client(tmp_path, mh), COMI_ISIN)
    assert card.price_status is not None
    assert card.price_status.quote_feed_failure is None
    assert card.price_status.history_feed_failure is None
    assert card.price_status.date_conflict is None
    assert card.price_status.history_lag_behind_quote_days == 0
    assert card.price_status.absence_reason is None
    assert not any("egx_whole_market" in item for item in card.states.failed)


def test_case2_quote_newer_than_chart_history_preserves_currency_warning(tmp_path: Path):
    """Modeled on 2026-11-21 CFGH: quote labeled 17 Nov (USD), history ends 4 Oct."""
    mh = tmp_path / "market_cfgh"
    sid = _write_series(mh, CFGH_ISIN, [{"session": "2026-10-04", "close": 0.112, "volume": 5000}])
    usd_warning = "Currency conflict: the exchange route reports this security in USD. Prices and traded value are shown in that currency exactly as reported; nothing is converted and no EGP figure is derived."
    usd_conflict = "the source labels this security in USD while most of the exchange's listings are in EGP; the currency is not verified and no FX rate is applied"
    doc = {
        "schema": "aqr.market.snapshot/1",
        "built_at_utc": "2026-11-21T17:32:06+00:00",
        "published_at_utc": "2026-11-21T17:33:00+00:00",
        "outcome": {"state": "PARTIAL", "publishable": True, "exit_code": 2},
        "collection": [
            {"component": "egx_whole_market", "label": "Whole-market snapshot (EGX official)", "state": "OK", "errors": [], "notes": []},
            {"component": "egx_price_history", "label": "Price history (EGX official)", "state": "OK", "errors": [], "notes": []},
        ],
        "securities": [
            _base_card(
                isin=CFGH_ISIN,
                name_en="Concrete Fashion Group",
                ticker="CFGH.CA",
                currency="USD",
                quote={
                    "source": "EGX_PUBLIC_BETA",
                    "price": 0.107,
                    "price_field": "closePrice",
                    "session_label": "2026-11-17",
                    "session_label_state": "UNVERIFIED",
                    "write_time": "202611191547",
                    "collected_at_utc": "2026-11-21T17:30:04+00:00",
                    "age_days": 0,
                    "session_label_lag_days": 4,
                    "state": "FRESHNESS_UNKNOWN",
                },
                history={
                    "available": True,
                    "source": "EGX_PUBLIC_BETA",
                    "first_session": "2023-10-08",
                    "last_session": "2026-10-04",
                    "n_rows": 666,
                    "price_basis": "UNKNOWN",
                    "quality": "PARSED_RESEARCH_ONLY",
                    "series_id": sid,
                    "notes": [],
                },
                warnings_list=[usd_warning],
                states={"missing": [], "stale": [], "conflicts": [usd_conflict], "quarantined": [], "failed": []},
            )
        ],
    }
    _write_snapshot(mh, "market_snapshot_20261121T173206Z.json", doc)

    card = _get_card(_client(tmp_path, mh), CFGH_ISIN)
    assert card.price_status is not None
    assert card.price_status.history_lag_behind_quote_days == (date(2026, 11, 17) - date(2026, 10, 4)).days
    assert card.price_status.absence_reason == "STALE_HISTORY"
    assert card.price_status.date_conflict is None
    assert card.price_status.quote_feed_failure is None
    assert usd_warning in card.warnings
    assert usd_conflict in card.states.conflicts
    assert card.latest_quote is not None and card.latest_quote.session_label == date(2026, 11, 17)


def test_case3_sources_report_different_dates_preserves_both_without_redating(tmp_path: Path):
    """Modeled on 2026-11-21 COMI: market-watch 127.50 labeled 18 Nov vs history 128.00 on 18 Nov and 127.50 on 19 Nov."""
    mh = tmp_path / "market_comi_conflict"
    sid = _write_series(
        mh,
        COMI_ISIN,
        [
            {"session": "2026-11-17", "close": 128.22, "volume": 4947808},
            {"session": "2026-11-18", "close": 128.0, "volume": 2859469},
            {"session": "2026-11-19", "close": 127.5, "volume": 2263137},
        ],
    )
    doc = {
        "schema": "aqr.market.snapshot/1",
        "built_at_utc": "2026-11-21T17:32:06+00:00",
        "published_at_utc": "2026-11-21T17:33:00+00:00",
        "outcome": {"state": "PARTIAL", "publishable": True, "exit_code": 2},
        "collection": [
            {"component": "egx_whole_market", "label": "Whole-market snapshot (EGX official)", "state": "OK", "errors": [], "notes": []},
            {"component": "egx_price_history", "label": "Price history (EGX official)", "state": "OK", "errors": [], "notes": []},
        ],
        "securities": [
            _base_card(
                isin=COMI_ISIN,
                name_en="Commercial International Bank-Egypt (CIB)",
                ticker="COMI.CA",
                quote={
                    "source": "EGX_PUBLIC_BETA",
                    "price": 127.5,
                    "price_field": "closePrice",
                    "session_label": "2026-11-18",
                    "session_label_state": "UNVERIFIED",
                    "write_time": "202611191547",
                    "collected_at_utc": "2026-11-21T17:30:04+00:00",
                    "age_days": 0,
                    "session_label_lag_days": 3,
                    "state": "FRESHNESS_UNKNOWN",
                },
                history={
                    "available": True,
                    "source": "EGX_PUBLIC_BETA",
                    "first_session": "2023-10-08",
                    "last_session": "2026-11-19",
                    "n_rows": 739,
                    "price_basis": "UNKNOWN",
                    "quality": "PARSED_RESEARCH_ONLY",
                    "series_id": sid,
                    "notes": [],
                },
            )
        ],
    }
    _write_snapshot(mh, "market_snapshot_20261121T173206Z.json", doc)

    card = _get_card(_client(tmp_path, mh), COMI_ISIN)
    # Quote MUST NOT be re-dated from 2026-11-18 to 2026-11-19.
    assert card.latest_quote is not None and card.latest_quote.session_label == date(2026, 11, 18)
    assert card.latest_quote.price == 127.5
    assert card.price_status is not None
    dc = card.price_status.date_conflict
    assert dc is not None
    assert dc.quote_session_label == date(2026, 11, 18)
    assert dc.history_last_session == date(2026, 11, 19)
    assert dc.history_close_on_quote_date == 128.0
    assert dc.history_last_close == 127.5
    assert "EGX_PUBLIC_BETA" in dc.quote_source
    assert "EGX_PUBLIC_BETA" in dc.history_source
    assert any("2026-11-18" in c and "2026-11-19" in c for c in card.states.conflicts)


def test_case4_missing_quarantined_and_zero_volume_never_claims_no_trades_or_suspended(tmp_path: Path):
    """Preserve missing history (EGBKRSK01CV), quarantined Yahoo history (SWDY.CA), and restraint on zero-volume/missing."""
    mh = tmp_path / "market_case4"
    doc = {
        "schema": "aqr.market.snapshot/1",
        "built_at_utc": "2026-11-21T17:32:06+00:00",
        "published_at_utc": "2026-11-21T17:33:00+00:00",
        "collection": [
            {"component": "egx_whole_market", "label": "Whole-market snapshot (EGX official)", "state": "OK", "errors": [], "notes": []},
            {"component": "egx_price_history", "label": "Price history (EGX official)", "state": "OK", "errors": [], "notes": []},
        ],
        "securities": [
            _base_card(
                isin=BOND_ISIN,
                name_en="Bokra Taskeek Bond",
                ticker="EGBKRSK01CV",
                instrument_type="BOND",
                quote={
                    "source": "EGX_PUBLIC_BETA",
                    "price": 104.35,
                    "price_field": "closePrice",
                    "session_label": "2026-11-18",
                    "session_label_state": "UNVERIFIED",
                    "write_time": "202611191547",
                    "collected_at_utc": "2026-11-21T17:30:04+00:00",
                    "age_days": 0,
                    "state": "FRESHNESS_UNKNOWN",
                },
                volume={"value": 0, "state": "OBSERVED", "source": "EGX_PUBLIC_BETA"},
                history={
                    "available": False,
                    "source": None,
                    "first_session": None,
                    "last_session": None,
                    "n_rows": None,
                    "price_basis": None,
                    "quality": None,
                    "series_id": None,
                    "notes": ["no history capture exists for this security"],
                },
            ),
            _base_card(
                isin=SWDY_ISIN,
                name_en="ELSWEDY ELECTRIC",
                ticker="SWDY.CA",
                quote={
                    "source": "EGX_PUBLIC_BETA",
                    "price": 117.5,
                    "price_field": "closePrice",
                    "session_label": "2026-11-18",
                    "session_label_state": "UNVERIFIED",
                    "write_time": "202611191547",
                    "collected_at_utc": "2026-11-21T17:30:04+00:00",
                    "age_days": 0,
                    "state": "FRESHNESS_UNKNOWN",
                },
                history={
                    "available": False,
                    "source": "YAHOO_FINANCE_CHART_API",
                    "first_session": None,
                    "last_session": None,
                    "n_rows": 5077,
                    "price_basis": "UNKNOWN",
                    "quality": "QUARANTINED",
                    "series_id": None,
                    "notes": ["a Yahoo history exists but is quarantined; it is not shown as a price history"],
                },
            ),
        ],
    }
    _write_snapshot(mh, "market_snapshot_20261121T173206Z.json", doc)
    c = _client(tmp_path, mh)

    bond = _get_card(c, BOND_ISIN)
    assert bond.history is not None and bond.history.available is False
    assert "no history capture exists for this security" in bond.history.notes
    assert bond.price_status is not None
    assert bond.price_status.absence_reason not in ("NO_TRADES", "SUSPENDED")

    swdy = _get_card(c, SWDY_ISIN)
    assert swdy.history is not None and swdy.history.available is False
    assert swdy.history.quality == "QUARANTINED"
    assert any("quarantined" in n.lower() for n in swdy.history.notes)
    assert swdy.price_status is not None
    assert swdy.price_status.absence_reason not in ("NO_TRADES", "SUSPENDED")


def test_older_snapshot_with_incomplete_metadata_stays_compatible(tmp_path: Path):
    """Modeled on 2026-10-25 snapshot: no outcome, no collection, no published_at_utc, no price_status."""
    mh = tmp_path / "market_legacy"
    doc = {
        "schema": "aqr.market.snapshot/1",
        "built_at_utc": "2026-10-25T18:41:23+00:00",
        "securities": [
            _base_card(
                isin=SWDY_ISIN,
                name_en="ELSWEDY ELECTRIC",
                ticker="SWDY.CA",
                quote={
                    "source": "EGX_PUBLIC_BETA",
                    "price": 102.02,
                    "price_field": "closePrice",
                    "session_label": "2026-10-22",
                    "session_label_state": "UNVERIFIED",
                    "write_time": "202610251534",
                    "collected_at_utc": None,
                    "age_days": 3,
                    "state": "FRESH",
                },
                history={
                    "available": False,
                    "source": None,
                    "first_session": None,
                    "last_session": None,
                    "n_rows": None,
                    "price_basis": None,
                    "quality": None,
                    "series_id": None,
                    "notes": ["no history capture exists for this security"],
                },
            )
        ],
    }
    _write_snapshot(mh, "market_snapshot_20261025T184123Z.json", doc)
    c = _client(tmp_path, mh)
    st = c.get("/api/v1/market/status")
    assert st.status_code == 200
    card = _get_card(c, SWDY_ISIN)
    assert card.isin == SWDY_ISIN
    assert card.price_status is not None
    assert card.price_status.quote_feed_failure is None
    assert card.price_status.snapshot_built_at_utc is not None
