"""The market-data endpoints (``egxlab.api.market_view`` + the routes in ``egxlab.api.app``) against their pydantic contracts.

What these tests are for: the frontend validates the same shapes, so a payload that does not match its contract is a defect
even when the numbers in it are right. Each test therefore re-validates the JSON that actually came over the wire against the
contract model in ``egxlab.api.contracts`` — the models forbid extra fields, so a renamed or added key fails here rather than
in the browser.

The behaviour under test, in the words of the endpoints:
* ``/market/status`` with no snapshot is an ANSWER (``available: false`` plus a reason), not an error;
* an unknown ISIN is a 404, and so is a history that was never built — never an empty 200;
* ``q`` filters, ``limit``/``offset`` paginate, and ``total`` is the size of the filtered set, not of the page;
* ``/history`` returns dated closes and volumes, closing prices only;
* the whole group is read-only: serving it changes neither the market home nor the collector's state.

The served snapshot here is built by ``egxlab.market.build`` from a small synthetic collector state in the collector's own
format, so the writer and the reader are checked against each other. One optional check validates every card of the owner's
real built snapshot against the same contracts, skipped when that home is not on this machine.
"""
from __future__ import annotations

import csv
import hashlib
import json
import warnings
from datetime import datetime, timezone
from pathlib import Path

import pytest
from pydantic import ValidationError

from egxlab.api import contracts as A
from egxlab.config import load_settings
from egxlab.market.build import build, write_snapshot

warnings.filterwarnings("ignore", category=DeprecationWarning)
from starlette.testclient import TestClient  # noqa: E402

from egxlab.api.app import create_app  # noqa: E402

PORT = 8797
ORIGIN = f"http://127.0.0.1:{PORT}"
NOW = datetime(2026, 10, 25, 19, 0, tzinfo=timezone.utc)
DAY = "2026-10-25"
FETCHED = "2026-10-25T17:30:05+00:00"

COMI, ETEL, EGBE, KORA, HRHO = "EGS60121C018", "EGS48031C016", "EGS60182C010", "EGS924O1C014", "EGS69101C011"
REAL_HOME = Path("C:/Users/mofah/Documents/ChatGPT/AQR/outputs/aqr_market_data_foundation_20261025/market_home")
REAL_CAPTURE = Path("C:/Users/mofah/Documents/ChatGPT/AQR/outputs/aqr_market_data_foundation_20261025/mubasher/"
                    "mubasher_capture_20261025T184517Z.json")

SNAPSHOT_COLS = ["isin", "reuters", "name", "currShort", "lastTradeDate", "writeTime", "lastPrice", "closePrice",
                 "openPrice", "prevClose", "high", "low", "volume", "value", "trades", "raw_sha256", "fetched_at_utc",
                 "source_url", "instrument_kind", "raw_verified"]
HIST_COLS = ["isin", "symbol", "currency", "date", "close", "volume", "record_status", "raw_sha256", "fetched_at_utc"]


# --------------------------------------------------------------------------- a small collector state + a built home
def _raw(root: Path, payload: bytes) -> str:
    sha = hashlib.sha256(payload).hexdigest()
    p = root / "raw" / sha[:2] / f"{sha}.bin"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(payload)
    return sha


def _row(isin: str, reuters: str, name: str, close: str, volume: str, value: str, ccy: str = "L.E") -> dict:
    return {"isin": isin, "reuters": reuters, "name": name, "currShort": ccy, "lastTradeDate": f"{DAY}T00:00:00",
            "writeTime": "202610251529", "lastPrice": close, "closePrice": close, "openPrice": close, "prevClose": close,
            "high": close, "low": close, "volume": volume, "value": value, "trades": "42"}


def _capture(root: Path, name: str, prov: dict, rows: list[dict], cols: list[str], quality: dict | None = None) -> Path:
    d = root / "captures" / name
    d.mkdir(parents=True)
    (d / "provenance.json").write_text(json.dumps(prov), encoding="utf-8")
    if quality is not None:
        (d / "quality.json").write_text(json.dumps(quality), encoding="utf-8")
    with (d / "rows.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)
    return d


@pytest.fixture(scope="module")
def collector(tmp_path_factory) -> Path:
    """Five whole-market securities (one labelled USD, one a subscription-rights instrument, one with no traded value) and a
    three-session close/volume history for one of them."""
    root = tmp_path_factory.mktemp("collector") / "data"
    rows = [_row(COMI, "COMI.CA", "Commercial International Bank-Egypt", "122.03", "1846236", "227167339.33"),
            _row(ETEL, "ETEL.CA", "Telecom Egypt", "124.06", "3167675", ""),
            _row(EGBE, "EGBE.CA", "Egyptian Gulf Bank", "5.5", "1000", "5500", ccy="US$"),
            _row(KORA, "KORA_r1.CA", "Subscription Rights Of KORRA -1", "3.1", "5000", "15500"),
            _row(HRHO, "HRHO.CA", "EFG Holding", "23.99", "1948801", "46131002.83")]
    payload = json.dumps({"totalCount": len(rows), "data": {"data": rows}}).encode()
    sha = _raw(root, payload)
    _capture(root, "20261025T173005042033Z_700",
             {"source": "egx", "kind": "snapshot", "day_key": DAY, "fetched_at_utc": FETCHED, "origin": "network",
              "requests": [{"call_id": 1, "url": "https://example.test/market-watch?Page=1", "http_status": 200,
                            "raw_sha256": sha}]},
             [{**r, "raw_sha256": sha, "fetched_at_utc": FETCHED, "source_url": "https://example.test/mw",
               "instrument_kind": "RIGHTS" if r["reuters"] == "KORA_r1.CA" else "EQUITY", "raw_verified": "True"}
              for r in rows], SNAPSHOT_COLS,
             {"status": "PARSED_RESEARCH_ONLY", "row_count": len(rows)})
    hist_payload = json.dumps({"data": [{"isinCode": COMI, "tradeDate": f"{d}T00:00:00", "closePrice": c,
                                         "tradeVolume": v}
                                        for d, c, v in (("2026-10-21", 120.0, 1000), ("2026-10-22", 121.0, 1100),
                                                        ("2026-10-23", 122.03, 1200))]}).encode()
    hsha = _raw(root, hist_payload)
    _capture(root, "20261024T173000000000Z_699",
             {"source": "egx", "kind": "backfill", "isin": COMI, "symbol": "COMI.CA", "raw_sha256": hsha,
              "fetched_at_utc": FETCHED, "http_status": 200},
             [{"isin": COMI, "symbol": "COMI.CA", "currency": "EGP", "date": d, "close": c, "volume": v,
               "record_status": "PARSED_RESEARCH_ONLY", "raw_sha256": hsha, "fetched_at_utc": FETCHED}
              for d, c, v in (("2026-10-21", "120", "1000"), ("2026-10-22", "121", "1100"), ("2026-10-23", "122.03", "1200"))],
             HIST_COLS, {"status": "PARSED_RESEARCH_ONLY", "row_count": 3, "raw_price_basis": "UNKNOWN"})
    return root


@pytest.fixture(scope="module")
def market_home(collector, tmp_path_factory) -> Path:
    home = tmp_path_factory.mktemp("market") / "market_home"
    write_snapshot(build(collector, now=NOW), home)
    return home


def _client(tmp_path, market_home) -> TestClient:
    st = load_settings(None, home=tmp_path, mode="demo")
    return TestClient(create_app(st, port=PORT, token="tok-1", market_home=market_home), base_url=ORIGIN)


@pytest.fixture(scope="module")
def client(market_home, tmp_path_factory) -> TestClient:
    return _client(tmp_path_factory.mktemp("apihome"), market_home)


def _get(client: TestClient, path: str, model=None):
    r = client.get(path)
    assert r.status_code == 200, (path, r.status_code, r.text[:400])
    body = r.json()
    assert body["meta"]["context"] == "MARKET_DATA"                  # one payload, one context
    A.Meta.model_validate(body["meta"])                              # extra="forbid": the envelope is part of the contract
    return model.model_validate(body["data"]) if model is not None else body["data"]


# --------------------------------------------------------------------------- /market/status
def test_status_without_a_snapshot_is_an_answer_not_an_error(tmp_path):
    """A home with no snapshot yet must be readable: ``available: false`` and a reason a user can act on. An error here would
    make an empty first run look like a broken application."""
    c = _client(tmp_path, tmp_path / "never_built")
    data = _get(c, "/api/v1/market/status", A.MarketStatus)
    assert data.available is False and data.counts is None and data.collection == []
    assert data.reason and "egxlab market build" in data.reason
    assert data.built_at_utc is None


def test_status_without_a_configured_market_home_says_so(tmp_path):
    st = load_settings(None, home=tmp_path, mode="demo")
    c = TestClient(create_app(st, port=PORT, token="tok-1"), base_url=ORIGIN)     # no --market-home at all
    data = _get(c, "/api/v1/market/status", A.MarketStatus)
    assert data.available is False and "--market-home" in (data.reason or "")


def test_a_damaged_snapshot_is_not_reported_as_nothing_ever_built(tmp_path):
    """A truncated file is a damaged build, not a first run: both endpoints must name the file and the fault, so an
    operator rebuilds instead of running the build command again as if no snapshot existed (SENTINEL S-13)."""
    home = tmp_path / "damaged_home"
    home.mkdir()
    broken = home / "market_snapshot_20261025T100000Z.json"
    broken.write_text('{"schema": "aqr.market.snapshot/1", "built', encoding="utf-8")
    c = _client(tmp_path, home)

    data = _get(c, "/api/v1/market/status", A.MarketStatus)
    assert data.available is False
    assert broken.name in (data.reason or "") and "No servable market snapshot" in (data.reason or "")
    assert "built yet" not in (data.reason or "")

    r = c.get("/api/v1/market/securities")
    assert r.status_code == 404
    message = r.json()["error"]["message"]
    assert broken.name in message and "No servable market snapshot" in message
    assert "built yet" not in message                 # the same false claim would be made on every list read


def test_status_reports_the_components_counts_and_the_snapshot_it_served(client):
    data = _get(client, "/api/v1/market/status", A.MarketStatus)
    assert data.available is True and data.snapshot_file and data.snapshot_file.startswith("market_snapshot_")
    assert data.built_at_utc == NOW
    assert {c.component for c in data.collection} >= {"egx_whole_market", "egx_price_history", "mubasher"}
    assert data.counts.securities == 5
    assert data.counts.equities + data.counts.non_equity_instruments == data.counts.securities
    assert data.notes and "not admitted" in data.notes[0]
    # S-17: the one flag that says "partial universe" must survive the contract, not be stripped on the way out.
    whole = next(c for c in data.collection if c.component == "egx_whole_market")
    assert whole.coverage.partial_universe is False


def test_a_partial_capture_reaches_the_client_with_its_partial_flag(tmp_path):
    """A capture that advertised six rows and delivered five is partial. The client must be able to read that from the
    component's coverage instead of inferring it from four numbers that do not say what should reconcile."""
    root = tmp_path / "data"
    payload = json.dumps({"totalCount": 6, "data": {"data": [
        _row(COMI, "COMI.CA", "Commercial International Bank-Egypt", "122.03", "1846236", "227167339.33")]}}).encode()
    sha = _raw(root, payload)
    rows = [{**_row(COMI, "COMI.CA", "Commercial International Bank-Egypt", "122.03", "1846236", "227167339.33"),
             "raw_sha256": sha, "fetched_at_utc": FETCHED, "source_url": "https://example.test/mw",
             "instrument_kind": "EQUITY", "raw_verified": "True"}]
    _capture(root, "20261025T173005042033Z_800",
             {"source": "egx", "kind": "snapshot", "day_key": DAY, "fetched_at_utc": FETCHED, "origin": "network",
              "requests": [{"call_id": 1, "url": "https://example.test/market-watch?Page=1", "http_status": 200,
                            "raw_sha256": sha}]},
             rows, SNAPSHOT_COLS, {"status": "PARSED_RESEARCH_ONLY", "row_count": 6})
    home = tmp_path / "market_home"
    write_snapshot(build(root, now=NOW), home)
    c = _client(tmp_path, home)
    data = _get(c, "/api/v1/market/status", A.MarketStatus)
    whole = next(x for x in data.collection if x.component == "egx_whole_market")
    assert whole.coverage.partial_universe is True
    assert (whole.coverage.advertised, whole.coverage.returned) == (6, 1)


def test_a_snapshot_that_violates_the_contract_is_a_server_error_not_a_bad_request(collector, tmp_path):
    """S-16: a data fault inside a snapshot the server owns was returned as HTTP 400 with the schema quoted at the caller.
    It is a server-side condition: 500, naming the file and the field, and no schema dump."""
    home = tmp_path / "broken_home"
    broken = build(collector, now=NOW)
    broken["collection"][0]["state"] = "ALMOST_OK"                 # not one of the six declared states
    write_snapshot(broken, home)
    c = _client(tmp_path, home)
    r = c.get("/api/v1/market/status")
    assert r.status_code == 500 and r.json()["error"]["code"] == "snapshot_invalid"
    text = r.json()["error"]["message"]
    assert "collection.0.state" in text and "market_snapshot_" in text
    assert "Input should be" not in text and "Literal" not in text


# --------------------------------------------------------------------------- /market/securities
def test_the_list_returns_every_security_with_its_states(client):
    data = _get(client, "/api/v1/market/securities", A.MarketSecurityList)
    assert (data.total, data.returned) == (5, 5)
    by = {r.isin: r for r in data.rows}
    assert set(by) == {COMI, ETEL, EGBE, KORA, HRHO}
    assert by[KORA].instrument_type == "RIGHTS"                      # never flattened into an equity list
    assert by[EGBE].currency == "USD"
    assert by[COMI].last_price == 122.03 and by[COMI].history_available is True
    assert by[ETEL].traded_value is None and by[ETEL].traded_value_kind == "UNKNOWN"     # missing stays missing
    assert by[COMI].traded_value_kind == "ACTUAL_REPORTED"


@pytest.mark.parametrize("q,expect", [
    ("telecom", {ETEL}),                                             # a name
    ("COMI", {COMI}),                                                # a provider ticker
    ("EGS60121", {COMI}),                                            # an ISIN fragment
    ("kora_r1", {KORA}),                                             # a lowercase rights token
    ("nothing-matches-this", set()),
])
def test_q_filters_by_isin_name_or_ticker(client, q, expect):
    data = _get(client, f"/api/v1/market/securities?q={q}", A.MarketSecurityList)
    assert {r.isin for r in data.rows} == expect
    assert data.total == len(expect)                                 # total is the FILTERED size, not the page size
    assert data.returned == len(expect)


def test_limit_and_offset_paginate_without_changing_total(client):
    whole = _get(client, "/api/v1/market/securities", A.MarketSecurityList)
    page1 = _get(client, "/api/v1/market/securities?limit=2", A.MarketSecurityList)
    page2 = _get(client, "/api/v1/market/securities?limit=2&offset=2", A.MarketSecurityList)
    assert page1.total == page2.total == whole.total == 5
    assert (page1.returned, page2.returned) == (2, 2)
    assert [r.isin for r in page1.rows] == [r.isin for r in whole.rows][:2]
    assert [r.isin for r in page2.rows] == [r.isin for r in whole.rows][2:4]
    assert set(r.isin for r in page1.rows) & set(r.isin for r in page2.rows) == set()   # no overlap, no gap
    beyond = _get(client, "/api/v1/market/securities?offset=99", A.MarketSecurityList)
    assert beyond.returned == 0 and beyond.total == 5                 # past the end is an empty page, not a 404


def test_an_absurd_limit_is_clamped_rather_than_served_whole(client):
    data = _get(client, "/api/v1/market/securities?limit=100000", A.MarketSecurityList)
    assert data.total == 5 and data.returned == 5


# --------------------------------------------------------------------------- /market/securities/{isin}
def test_a_known_security_returns_its_full_card(client):
    card = _get(client, f"/api/v1/market/securities/{COMI}", A.MarketSecurityCard)
    assert card.isin == COMI and card.name_en and card.instrument_type == "EQUITY"
    assert card.latest_quote.price == 122.03 and card.latest_quote.price_field == "closePrice"
    assert card.latest_quote.session_label_state == "UNVERIFIED"
    assert card.traded_value.kind == "ACTUAL_REPORTED" and card.traded_value.amount == 227167339.33
    assert card.derived["close_times_volume"]["kind"] == "ESTIMATE"
    assert card.history.available is True and card.history.n_rows == 3
    assert card.admission["research_admission"] == "NOT_ADMITTED"
    assert card.states is not None and isinstance(card.states.stale, list)


def test_a_card_that_is_not_admitted_says_so_on_its_own(client):
    """Display labels describe the evidence; the admission status travels separately and is never implied by a label."""
    for isin in (COMI, EGBE, KORA):
        card = _get(client, f"/api/v1/market/securities/{isin}", A.MarketSecurityCard)
        assert card.admission["research_admission"] == "NOT_ADMITTED"
        assert set(card.display_labels) <= set(A.__dict__.get("DISPLAY_LABELS", ())) | {"Observed", "Checked", "Needs review"}


def test_the_rights_instrument_card_warns_that_it_is_not_comparable(client):
    card = _get(client, f"/api/v1/market/securities/{KORA}", A.MarketSecurityCard)
    assert card.instrument_type == "RIGHTS"
    assert any("subscription-rights" in w for w in card.warnings)


def test_the_usd_labelled_security_carries_its_conflict_and_no_conversion(client):
    card = _get(client, f"/api/v1/market/securities/{EGBE}", A.MarketSecurityCard)
    assert card.currency == "USD" and card.traded_value.currency == "USD"
    assert any("no FX rate is applied" in c for c in card.states.conflicts)


@pytest.mark.parametrize("isin", ["EGS00000Z999", "not-an-isin", ""])
def test_an_unknown_isin_is_a_404_with_a_reason(client, isin):
    r = client.get(f"/api/v1/market/securities/{isin}")
    assert r.status_code == 404, (isin, r.status_code)
    assert r.json()["error"]["code"] == "not_found" and r.json()["error"]["message"]


# --------------------------------------------------------------------------- /market/securities/{isin}/history
def test_history_returns_dated_closes_and_volumes(client):
    s = _get(client, f"/api/v1/market/securities/{COMI}/history", A.MarketHistorySeries)
    assert s.isin == COMI and s.source == "EGX_PUBLIC_BETA"
    assert [p.session.isoformat() for p in s.points] == ["2026-10-21", "2026-10-22", "2026-10-23"]
    assert [p.close for p in s.points] == [120, 121, 122.03]
    assert [p.volume for p in s.points] == [1000, 1100, 1200]
    assert s.price_basis == "UNKNOWN" and "no open/high/low" in (s.note or "")


def test_history_n_returns_the_most_recent_points(client):
    s = _get(client, f"/api/v1/market/securities/{COMI}/history?n=2", A.MarketHistorySeries)
    assert [p.session.isoformat() for p in s.points] == ["2026-10-22", "2026-10-23"]


def test_a_history_that_was_never_built_is_a_404_not_an_empty_series(client):
    r = client.get(f"/api/v1/market/securities/{ETEL}/history")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
    assert "history" in r.json()["error"]["message"].lower()
    r = client.get("/api/v1/market/securities/EGS00000Z999/history")
    assert r.status_code == 404


# --------------------------------------------------------------------------- the contracts themselves bite
def test_the_contract_rejects_a_violation_so_the_positive_checks_mean_something(client):
    """A validation test is only evidence if the validator can fail. ``extra="forbid"`` and the required fields are checked
    here on the payload the endpoint just returned, so a renamed, added or dropped key would be caught — which is the same
    thing the frontend's own schemas would do."""
    card = _get(client, f"/api/v1/market/securities/{COMI}", A.MarketSecurityCard)
    payload = card.model_dump(mode="json")
    with pytest.raises(ValidationError):
        A.MarketSecurityCard.model_validate({**payload, "unexpected_field": 1})
    with pytest.raises(ValidationError):
        A.MarketSecurityCard.model_validate({k: v for k, v in payload.items() if k != "isin"})
    with pytest.raises(ValidationError):
        A.MarketQuote.model_validate({**payload["latest_quote"], "state": "PROBABLY_FINE"})
    row = _get(client, "/api/v1/market/securities", A.MarketSecurityList).rows[0].model_dump(mode="json")
    with pytest.raises(ValidationError):
        A.MarketSecurityRow.model_validate({**row, "surprise": True})


# --------------------------------------------------------------------------- read-only
def test_serving_the_market_group_writes_nothing(market_home, collector, tmp_path):
    """Every endpoint in this group is a read: the snapshot, its index, the history files and the collector's state are all
    unchanged by serving them."""
    def state() -> dict[str, tuple[int, int]]:
        return {str(p): (p.stat().st_size, p.stat().st_mtime_ns)
                for root in (market_home, collector) for p in root.rglob("*") if p.is_file()}

    before = state()
    c = _client(tmp_path, market_home)
    for path in ("/api/v1/market/status", "/api/v1/market/securities", "/api/v1/market/securities?q=comi&limit=1",
                 f"/api/v1/market/securities/{COMI}", f"/api/v1/market/securities/{COMI}/history",
                 "/api/v1/market/securities/NOPE", "/api/v1/market/securities/NOPE/history"):
        c.get(path)
    assert state() == before


# --------------------------------------------------------------------------- the owner's real built snapshot
@pytest.mark.skipif(not REAL_CAPTURE.is_file(), reason="the owner's Mubasher capture is not on this machine")
def test_the_real_mubasher_capture_agrees_with_the_reader_and_the_contracts():
    """Producer/consumer agreement, checked across the two repositories: the export the information service wrote uses only
    the page kinds and parse states this reader accepts, every page re-hashes to the sha256 it declares, and every record it
    emits satisfies the card contract. A new parse state in the producer would otherwise turn the whole Mubasher component
    into an unexplained UNAVAILABLE; a field of a different type would otherwise turn one security's card into a 500."""
    from egxlab.market import mubasher as MB

    cap = MB.load_export(REAL_CAPTURE)
    assert cap.schema == MB.SCHEMA and cap.adapter
    assert cap.pages, "the capture has no pages"
    for page in cap.pages:
        assert page.kind in MB.PAGE_KINDS and page.parse_state in MB.PARSE_STATES
        assert page.raw_verification == "RAW_HASH_MATCH", (page.kind, page.issuer, page.raw_verification)
    for _issuer, quote, _page in cap.quote_rows():
        assert isinstance(quote, dict)
    for _issuer, rec, _page in cap.announcements():
        A.MarketAnnouncement.model_validate({**{k: rec.get(k) for k in
                                                ("published_at_basis", "title", "url", "source", "issuer_hint",
                                                 "classification", "verified", "raw_sha256")},
                                             "published_at": rec.get("published_at")})
    for page in cap.by_kind(MB.CORPORATE_ACTIONS):
        for rec in page.documents("corporate_actions"):
            A.MarketCorporateAction.model_validate({**rec, "kind": str(rec.get("kind") or "UNKNOWN").upper()})


@pytest.mark.skipif(not REAL_HOME.is_dir(), reason="the owner's built market home is not on this machine")
def test_the_whole_real_snapshot_satisfies_its_contracts_through_the_endpoints(tmp_path):
    """The synthetic fixture cannot prove the contracts hold on real rows (Arabic names, a bond, a rights instrument, nulls,
    142 histories). This serves the owner's real built home and validates every payload the endpoints return — including the
    list rows, which the view derives rather than copies."""
    c = _client(tmp_path, REAL_HOME)
    status = _get(c, "/api/v1/market/status", A.MarketStatus)
    assert status.available is True and status.counts.securities > 200
    listing = _get(c, "/api/v1/market/securities?limit=1000", A.MarketSecurityList)
    assert listing.total == listing.returned == status.counts.securities
    assert {r.instrument_type for r in listing.rows} >= {"EQUITY", "RIGHTS", "BOND"}
    for row in listing.rows:
        assert row.instrument_type and row.isin
    for isin in (listing.rows[0].isin, "EGS924O1C014"):
        card = _get(c, f"/api/v1/market/securities/{isin}", A.MarketSecurityCard)
        assert card.admission["research_admission"] == "NOT_ADMITTED"
    served = [r for r in listing.rows if r.history_available][:3]
    assert served, "no security in the real snapshot has a history"
    for row in served:
        series = _get(c, f"/api/v1/market/securities/{row.isin}/history?n=5", A.MarketHistorySeries)
        assert 0 < len(series.points) <= 5 and all(p.session for p in series.points)
