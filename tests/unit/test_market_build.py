"""Snapshot assembly (``egxlab.market.build``): one inspectable document from the collector's retained state plus a
hash-verified Mubasher capture exported by the information service.

The rules these tests hold the builder to, in its own terms:
* a component that failed does not hide a component that succeeded (and a recovery never cancels the collector's failure);
* a missing value stays missing — a traded value the source did not report is null, never 0, and a reported 0 is kept as 0;
* ``close x volume`` is an ESTIMATE and never occupies the field the source's own traded value occupies;
* a security the source labels in another currency carries a conflict, and no FX rate is invented;
* the ``annual budget`` vs ``Fourth Quarter`` factor is kept as EVIDENCE with ``applied: false`` — nothing is multiplied;
* a ``TEMPLATE_ONLY`` page yields zero corporate actions and a reported gap, never a silent empty list.

Fixtures are synthetic: a small collector state directory in the collector's own format, and a small
``aqr.mubasher.capture/1`` export with its raw pages. No vendor data is stored in the repository. The failed-then-recovered
universe, the currency labels, the bond / fund / rights rows and the document-step record are modelled on the owner's real
collector state (25 October 2026) as a six-security synthetic one in ``recovered_collector``; the default tests never leave
``tmp_path`` (T-021).

``live_data`` checks assert the same rules against whatever the owner's real collector state holds, read only, and run only
with ``--live-data``. ``LIVE_COLLECTOR_ROOT`` is the one external path this module declares; a live check pins no value the
collector's data legitimately changes (a count, a price, an ISIN of the day).
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import pytest

from egxlab.market import BUILDER, SCHEMA
from egxlab.market import build as B

LIVE_COLLECTOR_ROOT = Path("C:/Users/mofah/Documents/ChatGPT/AQR/outputs/egx_collection_v1/data")
NOW = datetime(2026, 10, 25, 19, 0, tzinfo=timezone.utc)
DAY = "2026-10-25"
FETCHED = "2026-10-25T17:30:05+00:00"

COMI_ISIN, ETEL_ISIN, USD_ISIN = "EGS60121C018", "EGS48031C016", "EGS60182C010"
COMI_VALUE = 227167339.33        # the exchange's own traded value for COMI in the fixtures: deliberately NOT close x volume
COMI_CLOSE, COMI_VOLUME = "122.03", "1846236"
RIGHTS_ISIN, BOND_ISIN, FUND_ISIN = "EGS924O1C014", "EGS00BOND011", "EGS00ETF0011"


# --------------------------------------------------------------------------- collector-format helpers
def _raw(root: Path, payload: bytes) -> str:
    sha = hashlib.sha256(payload).hexdigest()
    p = root / "raw" / sha[:2] / f"{sha}.bin"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(payload)
    return sha


def _item(*, isin: str, reuters: str, name: str, close: str, volume: str, value: str, ccy: str = "L.E",
          trades: str = "42", type_name: str = "Ordinary Shares") -> dict:
    return {"isin": isin, "reuters": reuters, "name": name, "nameA": "اسم", "currShort": ccy, "typeName": type_name,
            "symbolType": "C", "lastTradeDate": f"{DAY}T00:00:00", "writeTime": "202610251529",
            "lastPrice": close, "closePrice": close, "openPrice": close, "prevClose": close,
            "high": close, "low": close, "volume": volume, "value": value, "trades": trades}


def _snapshot_capture(root: Path, name: str, rows: list[dict], *, failed: bool = False, day_key: str = DAY) -> Path:
    """One whole-market snapshot capture in the collector's own layout. ``failed`` mirrors the collector's behaviour since
    18 Oct 2026: provenance records the error and NO ``rows.csv`` is written."""
    payload = json.dumps({"totalCount": len(rows), "data": {"data": rows}}).encode()
    sha = _raw(root, payload)
    d = root / "captures" / name
    d.mkdir(parents=True)
    prov = {"source": "egx", "kind": "snapshot", "day_key": day_key, "origin": "network",
            "requests": [{"call_id": 1, "url": "https://example.test/market-watch?Page=1&PageSize=50", "method": "GET",
                          "fetched_at_utc": FETCHED, "http_status": 200, "raw_sha256": sha}],
            "finished_at_utc": FETCHED, "parser_quality_status": "PARSED_RESEARCH_ONLY"}
    if failed:
        prov["error"] = "Invalid market-watch source identifier"
    (d / "provenance.json").write_text(json.dumps(prov), encoding="utf-8")
    if not failed:
        cols = ["isin", "reuters", "name", "currShort", "lastTradeDate", "writeTime", "lastPrice", "closePrice",
                "openPrice", "prevClose", "high", "low", "volume", "value", "trades", "raw_sha256", "fetched_at_utc",
                "source_url", "instrument_kind", "raw_verified"]
        with (d / "rows.csv").open("w", encoding="utf-8-sig", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
            w.writeheader()
            for r in rows:
                w.writerow({**r, "raw_sha256": sha, "fetched_at_utc": FETCHED, "source_url": "https://example.test/mw",
                            "instrument_kind": "EQUITY", "raw_verified": "True"})
        (d / "quality.json").write_text(json.dumps({"status": "PARSED_RESEARCH_ONLY", "row_count": len(rows)}),
                                       encoding="utf-8")
    return d


# --------------------------------------------------------------------------- Mubasher export helpers
def _mubasher_export(folder: Path) -> Path:
    """A small ``aqr.mubasher.capture/1`` export: two parsed issuers, one FAILED quote page, one TEMPLATE_ONLY corporate-action
    page, and a statement pair whose two categories differ by a factor of 1 000 for the same fiscal year."""
    folder.mkdir(parents=True, exist_ok=True)
    raw = folder / "raw"
    raw.mkdir(exist_ok=True)

    def page(kind: str, issuer: str, state: str, payload: dict, reason: str | None = None) -> dict:
        body = f"<html><body>{issuer} {kind} {state}</body></html>".encode()
        sha = hashlib.sha256(body).hexdigest()
        (raw / f"{sha}.html").write_bytes(body)
        return {"kind": kind, "issuer": issuer, "url": f"https://example.test/{issuer}/{kind}",
                "fetched_at_utc": "2026-10-25T18:45:00+00:00", "raw_sha256": sha, "raw_file": f"raw/{sha}.html",
                "http_status": 200, "parse_state": state, "reason": reason, **payload}

    statements = {"statements": {"currency": None, "periods": [
        {"label": "Fourth Quarter", "attachments": {},
         "sections": [{"label": "Balance Sheet", "records": [{"label": "Total Assets", "values": {"2024": 1000.0}}]},
                      {"label": "Income Statement", "records": [{"label": "Net Income or Loss", "values": {"2024": 40.0}}]}]},
        {"label": "annual budget", "attachments": {"2024": "https://example.test/doc/annual-2024.pdf"},
         "sections": [{"label": "Balance Sheet", "records": [{"label": "Total Assets", "values": {"2024": 1.0}}]},
                      {"label": "Income Statement", "records": [{"label": "Net Income or Loss", "values": {"2024": 0.04}}]}]},
        # the same figures under an interim label: a determination must mark this as NOT_A_DISTINCT_PERIOD
        {"label": "Second Quarter", "attachments": {},
         "sections": [{"label": "Balance Sheet", "records": [{"label": "Total Assets", "values": {"2024": 1.0}}]},
                      {"label": "Income Statement", "records": [{"label": "Net Income or Loss", "values": {"2024": 0.04}}]}]},
    ]}}
    doc = {
        "schema": "aqr.mubasher.capture/1", "captured_at_utc": "2026-10-25T18:45:17+00:00",
        "adapter": "egx_service.adapters.mubasher/1.0.0", "source": {"name": "Mubasher", "admission": "RESEARCH_ONLY"},
        "pages": [
            page("quote", "COMI", "PARSED", {"quote": {"price": 122.03, "turnover": COMI_VALUE, "volume": 1846236}}),
            page("statements", "COMI", "PARSED", statements),
            page("statements", "ETEL", "PARSED", {"statements": {"currency": None, "periods": [
                {"label": "Third Quarter", "attachments": {},
                 "sections": [{"label": "Balance Sheet",
                               "records": [{"label": "Total Assets", "values": {"2024": 500.0}}]}]}]}}),
            # a page that FAILED must not remove the pages that succeeded
            page("quote", "ETEL", "FAILED", {}, reason="the quote request timed out"),
            # the corporate-action table returns an unexpanded template: zero records, and a reported gap
            page("corporate_actions", "COMI", "TEMPLATE_ONLY", {},
                 reason="the page returned an unexpanded row template and references an endpoint robots.txt disallows"),
        ],
    }
    p = folder / "mubasher_capture.json"
    p.write_text(json.dumps(doc), encoding="utf-8")
    return p


# --------------------------------------------------------------------------- fixtures
@pytest.fixture(scope="module")
def synthetic_export(tmp_path_factory) -> Path:
    return _mubasher_export(tmp_path_factory.mktemp("mubasher"))


@pytest.fixture(scope="module")
def tiny_collector(tmp_path_factory) -> Path:
    """A two-security snapshot capture that SUCCEEDED, one of whose rows has no traded value and one of which reports 0."""
    root = tmp_path_factory.mktemp("tiny") / "data"
    rows = [_item(isin=COMI_ISIN, reuters="COMI.CA", name="Commercial International Bank", close="100", volume="10",
                  value="1000"),
            _item(isin=ETEL_ISIN, reuters="ETEL.CA", name="Telecom Egypt", close="20", volume="5", value="")]
    _snapshot_capture(root, "20261025T173005042033Z_500", rows)
    return root


def _history_capture(root: Path, name: str, isin: str, series: list[tuple[str, str, str]]) -> Path:
    """One official-route price-history capture in the collector's layout: close and volume only, no open/high/low."""
    d = root / "captures" / name
    d.mkdir(parents=True)
    (d / "provenance.json").write_text(json.dumps({"source": "egx", "kind": "backfill", "isin": isin, "symbol": "COMI.CA",
                                                   "fetched_at_utc": FETCHED, "http_status": 200}), encoding="utf-8")
    (d / "quality.json").write_text(json.dumps({"status": "PARSED_RESEARCH_ONLY", "row_count": len(series),
                                                "raw_price_basis": "UNKNOWN"}), encoding="utf-8")
    with (d / "rows.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["isin", "symbol", "currency", "date", "close", "volume"])
        w.writeheader()
        for day, close, volume in series:
            w.writerow({"isin": isin, "symbol": "COMI.CA", "currency": "EGP", "date": day, "close": close, "volume": volume})
    return d


@pytest.fixture(scope="module")
def recovered_collector(tmp_path_factory) -> Path:
    """The owner's 25 October 2026 collector state in miniature (synthetic, no vendor data), in the collector's own format:

    * two FAILED snapshot captures, each thrown away by the collector with ``Invalid market-watch source identifier`` and
      recoverable from its retained page: the older holds 2 securities, the newer all 6 (so the SUM of recovered rows across
      captures, 8, differs from the distinct universe, 6);
    * the universe: COMI (EGP, an exchange traded value that is not close x volume), ETEL, a security labelled ``US$``, the
      subscription-rights instrument (lowercase provider token), a bond (its own ``typeName`` says so) and an index ETF;
    * a three-session official close/volume history for COMI;
    * the document step's run record: two reports and three headlines saved, one source refused.
    """
    root = tmp_path_factory.mktemp("recovered") / "data"
    rows = [_item(isin=COMI_ISIN, reuters="COMI.CA", name="Commercial International Bank", close=COMI_CLOSE,
                  volume=COMI_VOLUME, value=str(COMI_VALUE)),
            _item(isin=ETEL_ISIN, reuters="ETEL.CA", name="Telecom Egypt", close="20", volume="5", value="100"),
            _item(isin=USD_ISIN, reuters="EGBE.CA", name="Egyptian Gulf Bank", close="5.5", volume="1000", value="5500",
                  ccy="US$"),
            _item(isin=RIGHTS_ISIN, reuters="KORA_r1.CA", name="Subscription Rights Of KORRA -1", close="3.1",
                  volume="5000", value="15500"),
            _item(isin=BOND_ISIN, reuters="EGBKRSK01CV", name="Bokra Taskeek The First Issuance V.R", close="98",
                  volume="10", value="980", type_name="Corporate Bonds"),
            _item(isin=FUND_ISIN, reuters="EGX30ETF.CA", name="EGX 30 INDEX ETF", close="30", volume="100", value="3000")]
    _snapshot_capture(root, "20261024T173004495398Z_334", rows[:2], failed=True, day_key="2026-10-24")
    _snapshot_capture(root, "20261025T173005042033Z_358", rows, failed=True)
    _history_capture(root, "20261025T120000000000Z_700", COMI_ISIN,
                     [("2026-10-21", "120", "1000"), ("2026-10-22", "121", "1100"), ("2026-10-23", "122.03", "1200")])
    run = root / "runs" / "20261025T173000Z"
    run.mkdir(parents=True)
    (run / "public-document-sample.stdout.txt").write_text(json.dumps(
        {"finished_at_utc": "2026-10-25T17:31:00+00:00", "reports": [{"title": "r1"}, {"title": "r2"}],
         "egx_headline_count": 3, "errors": [{"source": "egx_disclosures", "error": "HTTP 403 refused the request"}]}),
        encoding="utf-8")
    (run / "run.json").write_text(json.dumps({"steps": [{"step": "public-document-sample", "exit_code": 1}]}),
                                  encoding="utf-8")
    return root


@pytest.fixture(scope="module")
def recovered_build(recovered_collector, synthetic_export):
    return B.build(recovered_collector, mubasher_export=synthetic_export, units_path=None, now=NOW)


@pytest.fixture(scope="module")
def live_build(synthetic_export):
    """LIVE: ONE build against the owner's real collector state (read only) plus the synthetic Mubasher export (a build reads
    hundreds of captures and takes about 30 s, so it is done once for the module)."""
    return B.build(LIVE_COLLECTOR_ROOT, mubasher_export=synthetic_export, units_path=None, now=NOW)


# --------------------------------------------------------------------------- 1. a failure does not hide a success
def test_a_failed_component_does_not_hide_a_component_that_succeeded(recovered_build):
    """The newest snapshot capture was thrown away by the collector, so ``egx_whole_market`` is FAILED — and every other
    component is still reported on its own merits, with its own numbers. One failure is not allowed to become the answer to
    every question."""
    by = {c["component"]: c for c in recovered_build["collection"]}
    assert by["egx_whole_market"]["state"] == "FAILED"
    assert by["egx_whole_market"]["errors"][0]["code"] == "SNAPSHOT_ABORTED"
    assert "Invalid market-watch source identifier" in by["egx_whole_market"]["errors"][0]["text"]
    assert by["egx_whole_market"]["latest_attempt"]["status"] == "failed"
    recovered = by["egx_whole_market"]["recovered"]
    assert recovered["available"] is True and recovered["rows"] > 0
    # The same security appears in several failed captures. "rows" counts the distinct instruments recovered, never the sum
    # across captures (which reported 1224 for a 224-security universe), so it cannot exceed the served universe.
    assert recovered["captures"] >= 2
    assert recovered["rows"] <= len(recovered_build["securities"])
    assert recovered["rows"] == 6                                  # distinct ISINs; the two captures hold 2 + 6 = 8 rows
    # ... while the components that did work still say so
    assert by["egx_price_history"]["state"] == "OK" and by["egx_price_history"]["latest_success"]["rows"] > 0
    assert by["mubasher"]["state"] == "PARTIAL" and by["mubasher"]["latest_success"]["rows"] > 0
    # a source that refused did not remove the documents that arrived
    assert by["egx_documents"]["state"] == "PARTIAL"
    assert by["egx_documents"]["coverage"]["returned"] > 0 and by["egx_documents"]["coverage"]["rejected"] > 0
    assert by["egx_documents"]["errors"][0]["code"] == "SOURCE_REFUSED"


@pytest.mark.live_data
def test_live_a_failed_component_does_not_hide_a_component_that_succeeded(live_build):
    """The original assertions against the owner's real state. A premise that is a fact about today's data (the newest
    attempt FAILED, the document step PARTIAL, price history OK) is asserted in full when it holds; when it does not hold the
    test still runs every other check and then SKIPS with the observed value, so it never passes vacuously."""
    by = {c["component"]: c for c in live_build["collection"]}
    absent = []
    whole = by["egx_whole_market"]
    if whole["latest_attempt"]["status"] == "failed":
        assert whole["state"] == "FAILED"
        assert whole["errors"][0]["code"] == "SNAPSHOT_ABORTED"
        assert whole["latest_attempt"]["error"] and whole["latest_attempt"]["error"] in whole["errors"][0]["text"]
        recovered = whole["recovered"]
        assert recovered["available"] is True and recovered["rows"] > 0
        assert recovered["captures"] >= 2
        dropped_note = next((n for n in (whole.get("notes") or []) if "absent from the newest universe" in n), "")
        dropped_match = re.match(r"^(\d+)\s+securit", dropped_note)
        dropped_count = int(dropped_match.group(1)) if dropped_match else 0
        assert recovered["rows"] <= len(live_build["securities"]) + dropped_count
    else:
        absent.append(f"newest whole-market attempt failed, observed {whole['latest_attempt']['status']}")
    assert by["mubasher"]["state"] == "PARTIAL" and by["mubasher"]["latest_success"]["rows"] > 0
    if by["egx_price_history"]["state"] == "OK":
        assert by["egx_price_history"]["latest_success"]["rows"] > 0
    else:
        absent.append(f"price history OK, observed {by['egx_price_history']['state']}")
    docs = by["egx_documents"]
    if docs["state"] == "PARTIAL":
        assert docs["coverage"]["returned"] > 0 and docs["coverage"]["rejected"] > 0
        assert docs["errors"][0]["code"] == "SOURCE_REFUSED"
    else:
        absent.append(f"document step PARTIAL, observed {docs['state']}")
    if absent:
        pytest.skip("live premise absent: " + "; ".join(absent))


def test_a_failed_mubasher_page_does_not_hide_the_pages_that_parsed(recovered_build):
    """One Mubasher quote page FAILED and one corporate-action page is a template: the component is PARTIAL, the pages that
    parsed still contribute, and each gap is named with its own state and reason."""
    _check_a_failed_mubasher_page_does_not_hide_the_pages_that_parsed(recovered_build)


def _check_a_failed_mubasher_page_does_not_hide_the_pages_that_parsed(build):
    mub = next(c for c in build["collection"] if c["component"] == "mubasher")
    assert mub["coverage"]["advertised"] == 5 and mub["coverage"]["returned"] == 3
    assert mub["coverage"]["rejected_reasons"] == {"FAILED": 1, "TEMPLATE_ONLY": 1}
    codes = {e["code"] for e in mub["errors"]}
    assert codes == {"FAILED", "TEMPLATE_ONLY"}
    assert any("timed out" in e["text"] for e in mub["errors"])
    cards = {c["isin"]: c for c in build["securities"]}
    assert cards[ETEL_ISIN]["financials"]                          # ETEL's statements parsed, its quote did not
    assert cards[COMI_ISIN]["financials"] and cards[COMI_ISIN]["sources"]



# --------------------------------------------------------------------------- 2. missing stays missing
def test_a_missing_traded_value_is_null_and_a_reported_zero_is_zero(tiny_collector):
    """The two cases the schema exists to separate: a value the source did not report is None with kind UNKNOWN, and a value
    the source reported as 0 is 0 with kind ACTUAL_REPORTED. Neither is substituted for the other."""
    doc = B.build(tiny_collector, now=NOW)
    cards = {c["isin"]: c for c in doc["securities"]}
    missing = cards[ETEL_ISIN]["traded_value"]
    assert missing["amount"] is None and missing["kind"] == "UNKNOWN" and missing["source"] is None
    assert "no traded value" in missing["note"]
    assert cards[COMI_ISIN]["traded_value"]["amount"] == 1000 and cards[COMI_ISIN]["traded_value"]["kind"] == "ACTUAL_REPORTED"


def test_a_reported_zero_traded_value_is_not_confused_with_a_missing_one(tmp_path, synthetic_export):
    root = tmp_path / "data"
    rows = [_item(isin=COMI_ISIN, reuters="COMI.CA", name="Zero Turnover", close="10", volume="0", value="0")]
    _snapshot_capture(root, "20261025T173005042033Z_501", rows)
    doc = B.build(root, mubasher_export=synthetic_export, now=NOW)
    tv = doc["securities"][0]["traded_value"]
    assert tv["amount"] == 0 and tv["kind"] == "ACTUAL_REPORTED"
    assert tv["amount"] is not None                              # 0 is evidence; None is the absence of it
    # and the cross-source verdict must not describe a reported 0 as "no traded value": it is a disagreement, not an absence
    warning = next(w for w in doc["securities"][0]["warnings"] if "turnover" in w)
    assert "reported no traded value" not in warning and "differ by 100.00%" in warning, warning


def _check_a_financial_summary_carries_the_currency_the_exchange_row_states(build):
    """The Mubasher side is keyed by issuer TICKER while the exchange rows are keyed by ISIN, so the currency has to be looked
    up in a ticker-keyed map. Passing the ISIN-keyed one left every summary with ``currency: null``, which reads as "the
    source states no currency" when the exchange row plainly says EGP."""
    card = next(c for c in build["securities"] if c["isin"] == COMI_ISIN)
    assert card["currency"] is not None
    assert card["financials"], "the synthetic export should have given this card statements"
    assert {f["currency"] for f in card["financials"]} == {card["currency"]}
    # ... and the unit is still UNRESOLVED: the currency is established by the exchange row, the reporting unit is not
    assert {f["units_basis"] for f in card["financials"]} == {"UNRESOLVED"}
    return card


def test_a_financial_summary_carries_the_currency_the_exchange_row_states(recovered_build):
    card = _check_a_financial_summary_carries_the_currency_the_exchange_row_states(recovered_build)
    assert card["currency"] == "EGP"                               # the fixture's row says L.E


@pytest.mark.live_data
def test_live_a_financial_summary_carries_the_currency_the_exchange_row_states(live_build):
    _check_a_financial_summary_carries_the_currency_the_exchange_row_states(live_build)


def test_latest_snapshot_returns_the_later_of_two_snapshots_built_in_the_same_second(tiny_collector, tmp_path):
    """``write_snapshot`` keeps both snapshots when two builds land in the same second; "latest" must then be the later one,
    not whichever the index happens to list first."""
    home = tmp_path / "market_home"
    first = B.write_snapshot(B.build(tiny_collector, now=NOW), home)
    second = B.write_snapshot(B.build(tiny_collector, now=NOW), home)
    assert first.name != second.name
    assert json.loads((home / "index.json").read_text(encoding="utf-8"))["snapshots"][-1]["file"] == second.name
    assert B.latest_snapshot(home) == second


# --------------------------------------------------------------------------- 3. estimate vs reported
def _check_estimate_and_reported_are_separate(card, close, volume):
    tv = card["traded_value"]
    est = card["derived"]["close_times_volume"]
    assert est["kind"] == "ESTIMATE" and "estimate" in est["note"]
    assert est["amount"] == pytest.approx(close * volume)         # the arithmetic is the source's own two fields
    assert "ESTIMATE" not in json.dumps(tv)                       # the reported field never carries the estimate's label
    return tv, est


def test_close_times_volume_is_an_estimate_and_never_occupies_the_reported_field(recovered_build):
    """``closePrice x volume`` is a derived estimate. It is labelled ESTIMATE, it lives under ``derived``, and the source's own
    traded value stays in ``traded_value`` with kind ACTUAL_REPORTED — the two are never merged or swapped. The fixture's
    COMI row reports a traded value (``COMI_VALUE``) that differs from close x volume, as the real row does."""
    card = next(c for c in recovered_build["securities"] if c["isin"] == COMI_ISIN)
    tv, est = _check_estimate_and_reported_are_separate(card, float(COMI_CLOSE), int(COMI_VOLUME))
    assert tv["kind"] == "ACTUAL_REPORTED" and tv["amount"] == COMI_VALUE and tv["source"] == "EGX_PUBLIC_BETA"
    assert est["amount"] != tv["amount"]                         # they genuinely differ here: not a copy under another name


@pytest.mark.live_data
def test_live_close_times_volume_is_an_estimate_and_never_occupies_the_reported_field(live_build):
    """Every card the owner's real state carries: the estimate is close x volume of the card's own two fields, is labelled
    ESTIMATE, and the reported traded value (when the source gave one) keeps its own kind and source."""
    checked = 0
    for card in live_build["securities"]:
        if "derived" not in card:
            continue
        checked += 1
        tv, _est = _check_estimate_and_reported_are_separate(card, card["latest_quote"]["price"], card["volume"]["value"])
        if tv["amount"] is not None:
            assert tv["kind"] == "ACTUAL_REPORTED" and tv["source"] == "EGX_PUBLIC_BETA", card["isin"]
        else:
            assert tv["kind"] == "UNKNOWN", card["isin"]
    if not checked:
        pytest.skip("live premise absent: a card with a close and a volume, observed none")


def test_the_age_is_the_age_of_the_observation_not_the_provider_label_lag(tmp_path):
    """SENTINEL S-13: ``age_days`` was measured from the session label to the observation's own day, so a quote from a
    five-day-old capture with a same-day label read ``age_days: 0`` while the screen calls that field "Age of the
    observation". The observation's age is now measured against the build day, the provider's label lag is carried
    separately under its own name, and an observation older than the freshness window is STALE."""
    root = tmp_path / "data"
    _snapshot_capture(root, "20261025T173005042033Z_601",
                      [_item(isin=COMI_ISIN, reuters="COMI.CA", name="Bank", close="100", volume="10", value="1000")])
    same_day = B.build(root, now=NOW)["securities"][0]["latest_quote"]
    assert (same_day["age_days"], same_day["session_label_lag_days"]) == (0, 0)
    assert same_day["state"] == "FRESHNESS_UNKNOWN"       # the label is still unverified: this is never FRESH

    later = B.build(root, now=datetime(2026, 10, 30, 12, 0, tzinfo=timezone.utc))
    card = later["securities"][0]
    q = card["latest_quote"]
    assert (q["age_days"], q["session_label_lag_days"]) == (5, 0)    # the observation is five days old; the label is current
    assert q["state"] == "STALE"
    assert any("5 days older than this build" in s for s in card["states"]["stale"])


def test_an_observation_dated_after_the_build_is_a_data_error_not_fresh(tmp_path):
    """A negative age is a clock or date fault, not evidence of freshness: it is carried as a conflict and never FRESH."""
    root = tmp_path / "data"
    row = _item(isin=COMI_ISIN, reuters="COMI.CA", name="Bank", close="100", volume="10", value="1000")
    row["lastTradeDate"] = "2026-10-20T00:00:00"
    _snapshot_capture(root, "20261027T173005042033Z_602", [row], day_key="2026-10-27")
    card = B.build(root, now=NOW)["securities"][0]
    assert card["latest_quote"]["age_days"] == -2
    assert card["latest_quote"]["state"] == "FRESHNESS_UNKNOWN"
    assert any("after this build" in c for c in card["states"]["conflicts"])


def test_a_row_without_a_close_gets_no_estimate_rather_than_a_zero(tmp_path):
    """No estimate is better than a fabricated one: a row that carries no close cannot yield a product, so it contributes no
    card and no ``derived`` block — and the shortfall is reported rather than rounded up to a complete universe."""
    root = tmp_path / "data"
    good = _item(isin=COMI_ISIN, reuters="COMI.CA", name="Complete Row", close="10", volume="5", value="50")
    broken = {k: v for k, v in _item(isin=ETEL_ISIN, reuters="ETEL.CA", name="No Close", close="10", volume="5",
                                     value="50").items() if k not in ("closePrice", "lastPrice")}
    _snapshot_capture(root, "20261025T173005042033Z_502", [good, broken])
    doc = B.build(root, now=NOW)
    assert [c["isin"] for c in doc["securities"]] == [COMI_ISIN]        # the incomplete row is not a security
    assert doc["securities"][0]["derived"]["close_times_volume"]["amount"] == 50   # 10 x 5, the source's own two fields
    comp = next(c for c in doc["collection"] if c["component"] == "egx_whole_market")
    assert comp["coverage"]["advertised"] == 2 and comp["coverage"]["accepted"] == 1
    assert comp["state"] == "PARTIAL"                     # the contract-visible consequence of a partial universe
    # the observation itself carries the flag (the contract's coverage block does not, by design: it is derived from the
    # four counts, so the state above is what a reader sees)
    from egxlab.staging import market_watch as MW
    assert MW.whole_market_observations(root)[0]["coverage"]["partial_universe"] is True


# --------------------------------------------------------------------------- 4. currency is a claim, not a conversion
def _check_a_non_egp_currency_is_a_conflict_and_never_a_conversion(card):
    assert card["currency"] not in (None, "EGP")
    assert any(card["currency"] in c and "no FX rate is applied" in c for c in card["states"]["conflicts"])
    assert any(w.startswith("Currency conflict") and "nothing is converted" in w for w in card["warnings"])
    assert card["traded_value"]["currency"] == card["currency"]  # the amount stays in the currency the source used


def test_a_security_labelled_in_another_currency_carries_a_conflict_and_no_conversion(recovered_build):
    """The exchange labels some rows ``US$``. That is a claim to check: the card says USD, records the conflict, and converts
    nothing."""
    card = next(c for c in recovered_build["securities"] if c["isin"] == USD_ISIN)
    assert card["currency"] == "USD"
    _check_a_non_egp_currency_is_a_conflict_and_never_a_conversion(card)
    egp = next(c for c in recovered_build["securities"] if c["isin"] == COMI_ISIN)
    assert egp["currency"] == "EGP"
    assert not any("Currency conflict" in w for w in egp["warnings"])


@pytest.mark.live_data
def test_live_a_security_labelled_in_another_currency_carries_a_conflict_and_no_conversion(live_build):
    usd = next((c for c in live_build["securities"] if c["isin"] == USD_ISIN), None)
    if usd is not None:
        assert usd["currency"] == "USD"
    seen = 0
    for card in live_build["securities"]:
        if card["currency"] not in (None, "EGP"):
            seen += 1
            _check_a_non_egp_currency_is_a_conflict_and_never_a_conversion(card)
        elif card["currency"] == "EGP":
            assert not any("Currency conflict" in w for w in card["warnings"]), card["isin"]
    if usd is None or not seen:
        pytest.skip(f"live premise absent: a non-EGP security (named card present: {usd is not None}), observed {seen}")


# --------------------------------------------------------------------------- 5. the ratio is evidence, not a multiplier
def test_the_annual_budget_ratio_is_recorded_as_evidence_and_never_applied(recovered_build):
    """``annual budget`` reports the same fiscal year about 1 000 times smaller than the quarterly categories. That is
    either a unit difference or an error, and only a document can say which — so the factor is computed, kept with both
    values, marked consistent, and ``applied: false``. Nothing is multiplied."""
    _check_the_annual_budget_ratio_is_recorded_as_evidence_and_never_applied(recovered_build)


def _check_the_annual_budget_ratio_is_recorded_as_evidence_and_never_applied(build):
    card = next(c for c in build["securities"] if c["isin"] == COMI_ISIN)
    q4 = next(f for f in card["financials"] if f["period_label_source"] == "Fourth Quarter" and f["fiscal_year"] == 2024)
    ev = q4["units_evidence"]
    assert ev["compared_period"] == "annual budget" and ev["fiscal_year"] == 2024
    assert ev["record"] == "Total Assets"
    assert (ev["quarterly_value"], ev["annual_value"], ev["ratio"]) == (1000.0, 1.0, 1000.0)
    assert ev["consistent"] is True and ev["applied"] is False
    assert "not applied" in ev["note"]
    # the stored values are the source's own: the quarterly figure was not divided by the ratio
    stored = {r["label"]: r["value"] for r in q4["records"]}
    assert stored["Total Assets"] == 1000.0 and stored["Net Income or Loss"] == 40.0
    annual = next(f for f in card["financials"] if f["period_kind"] == "ANNUAL" and f["fiscal_year"] == 2024)
    assert {r["label"]: r["value"] for r in annual["records"]} == {"Total Assets": 1.0, "Net Income or Loss": 0.04}
    # with no unit determination on file the unit is UNRESOLVED and says so; the ratio is evidence, not a determination
    assert q4["units_basis"] == "UNRESOLVED" and q4["units"] == "UNKNOWN"
    assert any("reporting unit is not established" in c for c in card["states"]["conflicts"])


def test_period_kind_comes_from_the_source_label_when_no_determination_exists(recovered_build):
    _check_period_kind_comes_from_the_source_label_when_no_determination_exists(recovered_build)


def _check_period_kind_comes_from_the_source_label_when_no_determination_exists(build):
    card = next(c for c in build["securities"] if c["isin"] == COMI_ISIN)
    kinds = {(f["period_label_source"], f["period_kind"], f["period_kind_basis"]) for f in card["financials"]}
    assert ("Fourth Quarter", "INTERIM_Q4", "SOURCE_LABEL") in kinds
    assert ("annual budget", "ANNUAL", "SOURCE_LABEL") in kinds


def test_a_determination_separates_document_units_from_inferred_ones_and_marks_the_duplicate(
        tiny_collector, synthetic_export, tmp_path):
    """The recorded determination is a lookup, not a rule: a document-established block says so, an inferred block says how
    it was inferred and is not promoted to CHECKED, and a block that reproduces the annual figures is never presented as a
    distinct quarter. The stored values stay the source's own — nothing is multiplied."""
    units = {"determinations": [
        {"issuer": "COMI", "period_label_source": "annual budget", "period_kind": "ANNUAL_FULL_YEAR",
         "units": "EGP_THOUSAND", "units_basis": "DOCUMENT", "scope": "CONSOLIDATED", "scope_basis": "DOCUMENT",
         "notes": "the reporting unit and the period are confirmed against a readable official document"},
        {"issuer": "COMI", "period_label_source": "Fourth Quarter", "period_kind": "THREE_MONTH_Q4",
         "units": "EGP", "units_basis": "INFERRED_FROM_CROSS_CATEGORY_RATIO", "scope": "UNKNOWN",
         "scope_basis": "UNRESOLVED", "ratio_evidence": {"ratio": 1000.0}},
        {"issuer": "COMI", "period_label_source": "Second Quarter", "period_kind": "NOT_A_DISTINCT_PERIOD",
         "units": "EGP_THOUSAND", "units_basis": "INFERRED_FROM_CROSS_CATEGORY_RATIO", "scope": "UNKNOWN",
         "scope_basis": "UNRESOLVED"},
    ]}
    path = tmp_path / "units.json"
    path.write_text(json.dumps(units), encoding="utf-8")
    build = B.build(tiny_collector, mubasher_export=synthetic_export, units_path=path, now=NOW)
    card = next(c for c in build["securities"] if c["isin"] == COMI_ISIN)
    annual = next(f for f in card["financials"] if f["period_label_source"] == "annual budget")
    q4 = next(f for f in card["financials"] if f["period_label_source"] == "Fourth Quarter")
    q2 = next(f for f in card["financials"] if f["period_label_source"] == "Second Quarter")

    assert (annual["units"], annual["units_basis"], annual["state"]) == ("EGP_THOUSAND", "DOCUMENT", "CHECKED")
    assert (q4["units"], q4["units_basis"], q4["state"]) == ("EGP", "INFERRED_FROM_CROSS_CATEGORY_RATIO", "PROVISIONAL")
    assert "cross-category ratio of 1000" in q4["state_reason"]
    assert (q2["period_kind"], q2["period_label_source"]) == ("NOT_A_DISTINCT_PERIOD", "Second Quarter")
    assert any("not a distinct period" in w and "must not be read as an interim statement" in w
               for w in card["warnings"])
    # the values are still the source's own: no x1000, no division by the ratio
    assert {r["value"] for r in annual["records"] if r["label"] == "Total Assets"} == {1.0}
    assert {r["value"] for r in q4["records"] if r["label"] == "Total Assets"} == {1000.0}


# --------------------------------------------------------------------------- 6. TEMPLATE_ONLY
def test_a_template_only_page_produces_no_corporate_actions_and_a_reported_gap(recovered_build):
    """The Mubasher corporate-action table returns an unexpanded template. That is an empty result, not a successful one: no
    action records are invented, and the gap is on the card with its state and its reason."""
    _check_a_template_only_page_produces_no_corporate_actions_and_a_reported_gap(recovered_build)


def _check_a_template_only_page_produces_no_corporate_actions_and_a_reported_gap(build):
    card = next(c for c in build["securities"] if c["isin"] == COMI_ISIN)
    assert card["corporate_actions"] == []
    failed = [s for s in card["states"]["failed"] if s.startswith("corporate_actions:")]
    assert len(failed) == 1 and "TEMPLATE_ONLY" in failed[0] and "unexpanded row template" in failed[0]


# --------------------------------------------------------------------------- snapshot shape and honesty
def _check_the_document_states_its_own_schema_and_its_inputs(build, root):
    assert build["schema"] == SCHEMA and build["builder"] == BUILDER
    assert build["built_at_utc"] == NOW.isoformat()
    assert build["inputs"]["collector_root"] == str(root)
    assert build["inputs"]["mubasher_export_sha256"] == hashlib.sha256(
        Path(build["inputs"]["mubasher_export"]).read_bytes()).hexdigest()
    assert "_bars" in build                                        # bars travel separately, not inside the document


def test_the_document_states_its_own_schema_and_its_inputs(recovered_build, recovered_collector):
    _check_the_document_states_its_own_schema_and_its_inputs(recovered_build, recovered_collector)


@pytest.mark.live_data
def test_live_the_document_states_its_own_schema_and_its_inputs(live_build):
    _check_the_document_states_its_own_schema_and_its_inputs(live_build, LIVE_COLLECTOR_ROOT)


def test_every_card_carries_its_admission_status_separately_from_its_display_labels(recovered_build):
    """A display label describes the evidence for a value. It never replaces the research admission status, and no card in
    this snapshot is admitted."""
    _check_every_card_carries_its_admission_status_separately_from_its_display_labels(recovered_build)


def _check_every_card_carries_its_admission_status_separately_from_its_display_labels(build):
    for card in build["securities"]:
        assert card["admission"]["research_admission"] == "NOT_ADMITTED"
        assert card["admission"]["reason"]
        assert set(card["display_labels"]) <= {"Observed", "Checked", "Needs review"}


def _check_a_rights_card_is_flagged_as_not_comparable(card):
    assert card["instrument_type"] == "RIGHTS"
    assert any("subscription-rights instrument" in w for w in card["warnings"])


def _check_counts_reconcile(build):
    assert build["counts"]["equities"] + build["counts"]["non_equity_instruments"] == build["counts"]["securities"]


def test_the_rights_instrument_is_listed_but_flagged_as_not_comparable(recovered_build):
    card = next(c for c in recovered_build["securities"] if c["isin"] == RIGHTS_ISIN)
    _check_a_rights_card_is_flagged_as_not_comparable(card)
    _check_counts_reconcile(recovered_build)
    assert recovered_build["counts"]["equities"] == 3 and recovered_build["counts"]["non_equity_instruments"] == 3


@pytest.mark.live_data
def test_live_a_rights_instrument_is_listed_but_flagged_as_not_comparable(live_build):
    named = [c for c in live_build["securities"] if c["isin"] == RIGHTS_ISIN]
    for card in live_build["securities"]:
        if card["instrument_type"] == "RIGHTS":
            _check_a_rights_card_is_flagged_as_not_comparable(card)
    _check_counts_reconcile(live_build)
    if not named:
        pytest.skip(f"live premise absent: the rights card {RIGHTS_ISIN}, observed none")


def _check_every_card_says_how_its_instrument_type_was_decided(build):
    """The instrument type is a claim about the security, so the card records where it came from. A plain share whose row says
    nothing must be marked as the fallback (``DEFAULT_EQUITY``), not as something the source stated — otherwise 219 defaults
    read as 219 source classifications."""
    bases = {}
    for card in build["securities"]:
        bases[card["instrument_type"]] = card["instrument_type_basis"]
        assert card["instrument_type_basis"] in ("SOURCE_NAME", "SOURCE_TYPE_FIELD", "DEFAULT_EQUITY")
        assert (card["instrument_type"] == "EQUITY") == (card["instrument_type_basis"] == "DEFAULT_EQUITY"), card["isin"]
    return bases


def test_every_card_says_how_its_instrument_type_was_decided(recovered_build):
    bases = _check_every_card_says_how_its_instrument_type_was_decided(recovered_build)
    assert bases["EQUITY"] == "DEFAULT_EQUITY" and bases["BOND"] == "SOURCE_TYPE_FIELD"
    assert bases["RIGHTS"] == "SOURCE_NAME" and bases["FUND"] == "SOURCE_NAME"


@pytest.mark.live_data
def test_live_every_card_says_how_its_instrument_type_was_decided(live_build):
    bases = _check_every_card_says_how_its_instrument_type_was_decided(live_build)
    missing = []
    for kind, basis in (("EQUITY", "DEFAULT_EQUITY"), ("BOND", "SOURCE_TYPE_FIELD"), ("RIGHTS", "SOURCE_NAME"),
                        ("FUND", "SOURCE_NAME")):
        if kind in bases:
            assert bases[kind] == basis
        else:
            missing.append(kind)
    if missing:
        pytest.skip(f"live premise absent: instrument kinds {missing}, observed {sorted(bases)}")


# --------------------------------------------------------------------------- live checks (read only, --live-data)
# The same rules as above, asserted on a build of the owner's real collector state (``live_build``).
@pytest.mark.live_data
def test_live_a_failed_mubasher_page_does_not_hide_the_pages_that_parsed(live_build):
    _check_a_failed_mubasher_page_does_not_hide_the_pages_that_parsed(live_build)


@pytest.mark.live_data
def test_live_the_annual_budget_ratio_is_recorded_as_evidence_and_never_applied(live_build):
    _check_the_annual_budget_ratio_is_recorded_as_evidence_and_never_applied(live_build)


@pytest.mark.live_data
def test_live_period_kind_comes_from_the_source_label_when_no_determination_exists(live_build):
    _check_period_kind_comes_from_the_source_label_when_no_determination_exists(live_build)


@pytest.mark.live_data
def test_live_a_template_only_page_produces_no_corporate_actions_and_a_reported_gap(live_build):
    _check_a_template_only_page_produces_no_corporate_actions_and_a_reported_gap(live_build)


@pytest.mark.live_data
def test_live_every_card_carries_its_admission_status_separately_from_its_display_labels(live_build):
    _check_every_card_carries_its_admission_status_separately_from_its_display_labels(live_build)


# --------------------------------------------------------------------------- unattended operation: a bad record is a gap
def test_an_unreadable_newest_capture_record_is_named_and_the_rest_of_the_build_reports(tmp_path):
    """SENTINEL S-4: one unparseable ``provenance.json`` used to kill the whole build. Now it is a named gap on the
    whole-market component, the latest attempt is reported as ``unreadable`` (not as a success and not as a source
    failure), and the older readable universe is still assembled with its own, older, session date."""
    root = tmp_path / "data"
    rows = [_item(isin=COMI_ISIN, reuters="COMI.CA", name="Commercial International Bank", close="100", volume="10",
                  value="1000")]
    _snapshot_capture(root, "20261024T173004495398Z_001", rows, day_key="2026-10-24")
    bad = root / "captures" / "20261025T173005042033Z_999"
    bad.mkdir(parents=True)
    (bad / "provenance.json").write_text('{"kind": "snapshot", "requ', encoding="utf-8")

    doc = B.build(root, now=NOW)
    whole = next(c for c in doc["collection"] if c["component"] == "egx_whole_market")

    assert whole["state"] == "PARTIAL"                            # unknown, not FAILED: no source failure is established
    assert whole["latest_attempt"]["status"] == "unreadable" and whole["latest_attempt"]["capture"].endswith("_999")
    assert [e["code"] for e in whole["errors"]] == ["PROVENANCE_UNREADABLE"]
    assert "20261025T173005042033Z_999" in whole["errors"][0]["text"]
    assert doc["counts"]["securities"] == 1                       # the older capture is still readable and still used ...
    card = doc["securities"][0]
    assert card["latest_quote"]["capture"] == "20261024T173004495398Z_001"   # ... and the card names which capture it came from
    assert doc["outcome"]["state"] == "PARTIAL"                    # the degraded build is not called OK


def test_an_unreadable_older_capture_record_is_reported_without_degrading_the_current_universe(tmp_path):
    """A corrupt record from a long-past attempt must not keep every later build in error. It is named in the notes; the
    newest readable capture still decides the component's state on its own evidence."""
    root = tmp_path / "data"
    bad = root / "captures" / "20261020T173004495398Z_900"
    bad.mkdir(parents=True)
    (bad / "provenance.json").write_text("{}", encoding="utf-8")   # readable, but not a snapshot: it is skipped
    rows = [_item(isin=COMI_ISIN, reuters="COMI.CA", name="Commercial International Bank", close="100", volume="10",
                  value="1000")]
    _snapshot_capture(root, "20261025T173005042033Z_500", rows)
    # a genuinely unreadable record from the past, before the newest readable capture in name order
    broken = root / "captures" / "20261021T173004495398Z_901"
    broken.mkdir(parents=True)
    (broken / "provenance.json").write_text("{not json", encoding="utf-8")

    doc = B.build(root, now=NOW)
    whole = next(c for c in doc["collection"] if c["component"] == "egx_whole_market")
    assert whole["state"] == "OK" and whole["errors"] == []
    assert any("20261021T173004495398Z_901" in n for n in whole["notes"])
    assert doc["outcome"]["state"] in ("OK", "PARTIAL")            # other components may still be unavailable


def test_a_successful_capture_with_no_rows_is_not_reported_as_a_latest_success(tmp_path):
    """S-18's whole-market half: a run that succeeded but delivered no universe has no ``latest_success``, and its own day
    does not become the freshness reference. The component is PARTIAL with coverage that says nothing was returned."""
    root = tmp_path / "data"
    _snapshot_capture(root, "20261025T173005042033Z_600", [], day_key=DAY)
    doc = B.build(root, now=NOW)
    whole = next(c for c in doc["collection"] if c["component"] == "egx_whole_market")
    assert whole["state"] == "PARTIAL"
    assert whole["latest_success"] is None and whole["latest_attempt"]["status"] == "succeeded"
    assert whole["freshness_days"] is None
    assert whole["coverage"]["returned"] == 0 and whole["coverage"]["partial_universe"] is True
    assert doc["counts"]["securities"] == 0 and doc["outcome"]["publishable"] is False


def test_a_mubasher_capture_that_parsed_no_page_has_no_latest_success(tmp_path):
    """S-18: a capture that loads but yields no usable page is FAILED, its attempt names the reason, and ``latest_success``
    is None — a client that shows "last success" must not show one where no page was ever read."""
    body = b"<html><body>not a parsed page</body></html>"
    sha = hashlib.sha256(body).hexdigest()
    folder = tmp_path / "mub"
    (folder / "raw").mkdir(parents=True)
    (folder / "raw" / f"{sha}.html").write_bytes(body)
    export = folder / "capture.json"
    export.write_text(json.dumps({
        "schema": "aqr.mubasher.capture/1", "captured_at_utc": "2026-10-25T18:45:17+00:00",
        "adapter": "egx_service.adapters.mubasher/1.0.0", "source": {"name": "Mubasher", "admission": "RESEARCH_ONLY"},
        "pages": [{"kind": "quote", "issuer": "COMI", "url": "https://example.test/COMI/quote",
                   "fetched_at_utc": "2026-10-25T18:45:00+00:00", "raw_sha256": sha,
                   "raw_file": f"raw/{sha}.html", "http_status": 200, "parse_state": "FAILED",
                   "reason": "the quote request timed out"}]}), encoding="utf-8")
    root = tmp_path / "data"
    _snapshot_capture(root, "20261025T173005042033Z_601",
                      [_item(isin=COMI_ISIN, reuters="COMI.CA", name="Commercial International Bank", close="100",
                             volume="10", value="1000")])
    doc = B.build(root, mubasher_export=export, now=NOW)
    mub = next(c for c in doc["collection"] if c["component"] == "mubasher")
    assert mub["state"] == "FAILED" and mub["latest_success"] is None
    assert mub["latest_attempt"]["status"] == "no page parsed"
    assert "timed out" in (mub["latest_attempt"]["error"] or "")


def test_a_malformed_document_run_record_is_reported_instead_of_crashing_the_build(tmp_path):
    """SENTINEL S-11: a non-ISO ``finished_at_utc`` reached ``date`` subtraction, and a string headline count reached
    ``int()``. The component must report what it could not read, not abort the build."""
    run = tmp_path / "runs" / "20261025T173000Z"
    run.mkdir(parents=True)
    (run / "public-document-sample.stdout.txt").write_text(json.dumps(
        {"finished_at_utc": "not-a-date", "reports": "not-a-list", "egx_headline_count": "many",
         "errors": {"source": "not-a-list"}}), encoding="utf-8")
    (run / "run.json").write_text("{not json", encoding="utf-8")

    c = B._document_component(tmp_path)
    assert c["component"] == "egx_documents" and c["state"] == "UNAVAILABLE"
    assert c["freshness_days"] is None and c["latest_attempt"]["exit_code"] is None
    assert c["coverage"]["returned"] == 0


def test_an_unparseable_document_run_record_is_named_rather_than_silently_skipped(tmp_path):
    """The record exists but cannot be read: the component must say so, so 'nothing collected' is not mistaken for
    'the run produced nothing'."""
    run = tmp_path / "runs" / "20261026T173000Z"
    run.mkdir(parents=True)
    (run / "public-document-sample.stdout.txt").write_text('{"reports": [{"source": "EGX"}], "finished_at_utc": "yest',
                                                           encoding="utf-8")

    c = B._document_component(tmp_path)
    assert c["state"] == "UNAVAILABLE" and c["latest_success"] is None
    assert any("record cannot be read" in n for n in c["notes"])


# --------------------------------------------------------------------------- append-only storage
def test_write_snapshot_appends_and_latest_snapshot_follows_the_recorded_build_time(tiny_collector, tmp_path):
    """Snapshots are evidence: a second build is written beside the first, the index keeps both, and "latest" is chosen by the
    recorded build time — not by file modification time."""
    home = tmp_path / "market_home"
    first = B.write_snapshot(B.build(tiny_collector, now=NOW), home)
    second = B.write_snapshot(B.build(tiny_collector, now=datetime(2026, 10, 26, 9, 0, tzinfo=timezone.utc)), home)
    assert first.is_file() and second.is_file() and first != second
    entries = json.loads((home / "index.json").read_text(encoding="utf-8"))["snapshots"]
    assert [e["file"] for e in entries] == [first.name, second.name]
    assert B.latest_snapshot(home) == second
    assert json.loads(first.read_text(encoding="utf-8"))["built_at_utc"] == NOW.isoformat()   # the first is untouched


def test_write_snapshot_keeps_both_snapshots_built_in_the_same_second(tiny_collector, tmp_path):
    home = tmp_path / "market_home"
    a = B.write_snapshot(B.build(tiny_collector, now=NOW), home)
    b = B.write_snapshot(B.build(tiny_collector, now=NOW), home)
    assert a != b and a.is_file() and b.is_file()
    assert len(json.loads((home / "index.json").read_text(encoding="utf-8"))["snapshots"]) == 2


def test_write_snapshot_puts_price_series_beside_the_document_not_inside_it(tiny_collector, tmp_path):
    home = tmp_path / "market_home"
    doc = B.build(tiny_collector, now=NOW)
    path = B.write_snapshot(doc, home)
    written = json.loads(path.read_text(encoding="utf-8"))
    assert "_bars" not in written                                # the document stays small enough to serve whole
    assert written["counts"]["securities"] == 2
    assert B.latest_snapshot(home) == path


def test_latest_snapshot_is_none_for_an_empty_home(tmp_path):
    assert B.latest_snapshot(tmp_path / "nowhere") is None
    (tmp_path / "empty").mkdir()
    assert B.latest_snapshot(tmp_path / "empty") is None


def test_a_broken_mubasher_export_is_reported_not_raised(tiny_collector, tmp_path):
    """An unreadable capture must not take the build down: the Mubasher component is UNAVAILABLE with the reason, and the
    exchange data is still assembled."""
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"schema": "not-the-schema", "pages": []}), encoding="utf-8")
    doc = B.build(tiny_collector, mubasher_export=bad, now=NOW)
    mub = next(c for c in doc["collection"] if c["component"] == "mubasher")
    assert mub["state"] == "UNAVAILABLE" and mub["errors"][0]["code"] == "NO_CAPTURE"
    assert "not aqr.mubasher.capture/1" in mub["errors"][0]["text"]
    assert doc["counts"]["securities"] == 2


def test_the_collector_state_is_never_written_by_a_build(tiny_collector):
    before = {p: (p.stat().st_size, p.stat().st_mtime_ns) for p in tiny_collector.rglob("*") if p.is_file()}
    B.build(tiny_collector, now=NOW)
    after = {p: (p.stat().st_size, p.stat().st_mtime_ns) for p in tiny_collector.rglob("*") if p.is_file()}
    assert before == after


def test_interrupted_latest_whole_market_snapshot_marks_component_failed_while_serving_last_good_rows(tmp_path):
    """If the newest snapshot attempt wrote ``interruption.json`` (no ``provenance.json`` and 0 rows), ``egx_whole_market``
    must report ``FAILED`` / ``SNAPSHOT_ABORTED`` for that attempt instead of reporting the prior day's capture as ``OK``."""
    root = tmp_path / "collector"
    good_rows = [_item(isin=COMI_ISIN, reuters="COMI.CA", name="CIB", close=COMI_CLOSE,
                       volume=COMI_VOLUME, value=str(COMI_VALUE))]
    _snapshot_capture(root, "20261113T173006355472Z_711", good_rows, failed=False, day_key="2026-11-13")
    intr = root / "captures" / "20261114T173006392499Z_735"
    intr.mkdir(parents=True)
    (intr / "interruption.json").write_text(
        json.dumps(
            {
                "attempt_id": 735,
                "task_id": 4323,
                "capture": str(intr),
                "started_at_utc": "2026-11-14T17:30:06.392499+00:00",
                "finished_at_utc": "2026-11-14T17:30:19.429357+00:00",
                "error": "Previous collector interrupted",
                "requests": [
                    {
                        "id": 847,
                        "source": "egx",
                        "source_url": "https://beta.egx.com.eg/api/bff/egx/market-watch?Page=1&PageSize=50&SortBy=name&SortDescending=false",
                        "started_at_utc": "2026-11-14T17:30:06.397089+00:00",
                        "cairo_day": "2026-11-14",
                        "error": "URLError: <urlopen error [Errno 11001] getaddrinfo failed>",
                        "raw_sha256": None,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    snap = B.build(root, now=datetime(2026, 11, 14, 18, 0, tzinfo=timezone.utc))
    whole = next(c for c in snap["collection"] if c["component"] == "egx_whole_market")
    assert whole["state"] == "FAILED"
    assert whole["latest_attempt"]["capture"] == "20261114T173006392499Z_735"
    assert whole["latest_attempt"]["session_date"] == "2026-11-14"
    assert whole["latest_attempt"]["status"] == "failed"
    assert "getaddrinfo failed" in (whole["latest_attempt"]["error"] or "")
    assert whole["latest_success"]["capture"] == "20261113T173006355472Z_711"
    assert whole["errors"][0]["code"] == "SNAPSHOT_ABORTED"
    assert "getaddrinfo failed" in whole["errors"][0]["text"]
    assert len(snap["securities"]) == 1
    assert snap["securities"][0]["isin"] == COMI_ISIN
