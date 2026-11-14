"""Integrated end-to-end flows for data-source outages, quotas/bot checks, and stale updates (T-086).

Exercises real file-based artifacts and production code paths (collector run records,
content-addressed raw pages, ``market.build``, ``staging.collection.import_collection``,
``pipeline.run_daily``, ``STATUS.source_outage_and_staleness_summary``, and Starlette read API)
inside isolated ``tmp_path`` homes with zero network calls and zero mocked adapters.
"""
from __future__ import annotations

import csv
import hashlib
import json
import warnings
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

from egxlab import contracts as C
from egxlab import pipeline as P
from egxlab.api import service as SV
from egxlab.api import status as STATUS
from egxlab.config import load_settings
from egxlab.db.store import Store
from egxlab.identity import master
from egxlab.market import build as B
from egxlab.marketdata import Bar, put_bars
from egxlab.ops import entry
from egxlab.staging import collection as CL
from tests.conftest import fixture_obs

warnings.filterwarnings("ignore", category=DeprecationWarning)
from starlette.testclient import TestClient  # noqa: E402

from egxlab.api.app import create_app  # noqa: E402

CAIRO = ZoneInfo("Africa/Cairo")
PORT = 8798
ORIGIN = f"http://127.0.0.1:{PORT}"

COMI_ISIN = "EGS60121C018"
ETEL_ISIN = "EGS48031C016"
HIST_COLS = [
    "isin", "symbol", "currency", "date", "source_timestamp", "open", "high", "low", "close",
    "adj_close", "volume", "price_basis", "adjusted_price_basis", "record_status", "quality_flags",
    "admission", "source_record_index", "source_isin", "source_name", "timestamp_semantics",
    "source", "capture_id", "attempt_id", "source_url", "raw_sha256", "fetched_at_utc",
]


def _db_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_raw(root: Path, payload: bytes) -> str:
    sha = hashlib.sha256(payload).hexdigest()
    p = CL.raw_path(root, sha)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(payload)
    return sha


def _egx_pvp_payload(isin: str, bars: list[tuple[str, str]]) -> bytes:
    return json.dumps({
        "data": [
            {
                "isinCode": isin,
                "name": "Commercial International Bank",
                "tradeDate": f"{d}T00:00:00",
                "closePrice": float(c),
                "tradeVolume": 1000,
            }
            for d, c in bars
        ],
        "success": True,
        "totalCount": len(bars),
    }).encode("utf-8")


def _yahoo_chart_payload(bars: list[tuple[str, str]], currency: str = "USD") -> bytes:
    def _ts(d: str) -> int:
        return int(datetime.combine(date.fromisoformat(d), datetime.min.time().replace(hour=10), CAIRO).timestamp())

    px = [float(c) for _, c in bars]
    return json.dumps({
        "chart": {
            "result": [{
                "meta": {"currency": currency, "instrumentType": "MUTUALFUND"},
                "timestamp": [_ts(d) for d, _ in bars],
                "indicators": {
                    "quote": [{"open": px, "high": px, "low": px, "close": px, "volume": [500] * len(bars)}],
                    "adjclose": [{"adjclose": px}],
                },
                "events": {"splits": {}},
            }],
            "error": None,
        }
    }).encode("utf-8")


def _write_history_capture(
    root: Path,
    name: str,
    *,
    source: str,
    isin: str,
    symbol: str,
    bars: list[tuple[str, str]],
    fetched_at: str,
    clean: bool,
    currency: str = "EGP",
) -> None:
    payload = _egx_pvp_payload(isin, bars) if source == "egx" else _yahoo_chart_payload(bars, currency="USD")
    sha = _write_raw(root, payload)
    status = "PARSED_RESEARCH_ONLY" if clean else "QUARANTINED"
    quality = (
        {"status": status, "flags": ["close_volume_only"] if source == "egx" else [], "row_count": len(bars)}
        if clean
        else {"status": "QUARANTINED_INSTRUMENT_MISMATCH", "errors": ["instrument_type_mismatch"]}
    )
    cap = root / "captures" / name
    cap.mkdir(parents=True, exist_ok=True)
    (cap / "provenance.json").write_text(
        json.dumps({
            "source": source,
            "kind": "backfill",
            "isin": isin,
            "symbol": symbol,
            "raw_sha256": sha,
            "fetched_at_utc": fetched_at,
            "url": f"https://example.test/{source}/{symbol}",
            "http_status": 200,
            "mapping_sha256": "m1",
        }),
        encoding="utf-8",
    )
    (cap / "quality.json").write_text(json.dumps(quality), encoding="utf-8")
    (cap / "events.json").write_text("[]", encoding="utf-8")
    with (cap / "rows.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=HIST_COLS)
        w.writeheader()
        for idx, (d, c) in enumerate(bars):
            row = {
                "isin": isin,
                "symbol": symbol,
                "currency": currency,
                "date": d,
                "close": c,
                "volume": "1000" if source == "egx" else "500",
                "record_status": status,
                "quality_flags": "[]",
                "source_record_index": idx,
                "source_isin": isin,
                "raw_sha256": sha,
                "fetched_at_utc": fetched_at,
            }
            if source == "yahoo":
                row.update({"open": c, "high": c, "low": c, "adj_close": c})
            w.writerow(row)


def _write_whole_market_capture(root: Path, name: str, *, fetched_at: str, write_time: str, trade_date: str) -> None:
    snap_row = {
        "isin": COMI_ISIN,
        "reuters": "COMI.CA",
        "name": "Commercial International Bank",
        "currShort": "L.E",
        "lastTradeDate": f"{trade_date}T00:00:00",
        "writeTime": write_time,
        "lastPrice": 90.0,
        "closePrice": 90.0,
        "openPrice": 89.0,
        "prevClose": 88.0,
        "high": 91.0,
        "low": 88.5,
        "volume": 1000,
        "value": 90000,
        "trades": 12,
    }
    page = {"totalCount": 1, "data": {"data": [snap_row]}}
    sha = _write_raw(root, json.dumps(page).encode("utf-8"))
    cap = root / "captures" / name
    cap.mkdir(parents=True, exist_ok=True)
    (cap / "provenance.json").write_text(
        json.dumps({
            "source": "egx",
            "kind": "snapshot",
            "day_key": trade_date,
            "fetched_at_utc": fetched_at,
            "requests": [{
                "raw_sha256": sha,
                "http_status": 200,
                "url": "https://example.test/market-watch",
                "fetched_at_utc": fetched_at,
            }],
        }),
        encoding="utf-8",
    )
    (cap / "quality.json").write_text(
        json.dumps({"status": "PARSED_RESEARCH_ONLY", "row_count": 1}),
        encoding="utf-8",
    )
    snap_cols = [
        "isin", "reuters", "name", "currShort", "lastTradeDate", "writeTime", "lastPrice", "closePrice",
        "openPrice", "prevClose", "high", "low", "volume", "value", "trades",
        "source_last_trade_date", "source_write_time", "raw_sha256", "fetched_at_utc", "source_url",
    ]
    with (cap / "rows.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=snap_cols)
        w.writeheader()
        w.writerow({
            **snap_row,
            "source_last_trade_date": snap_row["lastTradeDate"],
            "source_write_time": write_time,
            "raw_sha256": sha,
            "fetched_at_utc": fetched_at,
            "source_url": "https://example.test/market-watch",
        })


def _write_mubasher_export(folder: Path, *, captured_at: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    raw_bytes = b"<html><body>COMI quote</body></html>"
    (folder / "comi.html").write_bytes(raw_bytes)
    sha = hashlib.sha256(raw_bytes).hexdigest()
    path = folder / "export.json"
    path.write_text(
        json.dumps({
            "schema": "aqr.mubasher.capture/1",
            "captured_at_utc": captured_at,
            "adapter": "synthetic-test",
            "pages": [{
                "kind": "quote",
                "issuer": "COMI",
                "url": "https://example.test/mubasher/comi",
                "fetched_at_utc": captured_at,
                "raw_file": "comi.html",
                "raw_sha256": sha,
                "http_status": 200,
                "parse_state": "PARSED",
                "quote": {"last": 90.0, "currency_label": "EGP"},
            }],
        }),
        encoding="utf-8",
    )
    return path


def _seed_real_home(
    home: Path,
    *,
    comi_bars: list[date],
    etel_bars: list[date] | None = None,
    hold_unpriced_etel: bool = False,
) -> tuple[object, list[date]]:
    st = load_settings(None, home=home, mode="real")
    obs = fixture_obs("obs_real_test", origin=C.Origin.REAL, source_id="egx:test")
    first_d = min([comi_bars[0], *(etel_bars or [])])
    v_comi = C.SecurityVersion(
        security_id="sec_comi",
        valid_from=first_d,
        ticker="COMI",
        isin=COMI_ISIN,
        name_en="Commercial International Bank",
        status=C.ListingStatus.LISTED,
        origin=C.Origin.REAL,
        observation_id=obs.observation_id,
    )
    v_etel = C.SecurityVersion(
        security_id="sec_etel",
        valid_from=first_d,
        ticker="ETEL",
        isin=ETEL_ISIN,
        name_en="Telecom Egypt",
        status=C.ListingStatus.LISTED,
        origin=C.Origin.REAL,
        observation_id=obs.observation_id,
    )
    avail_comi = datetime.combine(comi_bars[-1], datetime.min.time().replace(hour=15), CAIRO)
    with Store.open(st.db_path) as s:
        master.add_version(s, v_comi)
        master.add_version(s, v_etel)
        put_bars(
            s,
            [
                Bar(
                    "sec_comi",
                    d,
                    Decimal("90"),
                    Decimal("91"),
                    Decimal("89"),
                    Decimal(str(90 + i)),
                    Decimal("1000"),
                )
                for i, d in enumerate(comi_bars)
            ],
            obs,
            available_at=avail_comi,
        )
        if etel_bars:
            avail_etel = datetime.combine(etel_bars[-1], datetime.min.time().replace(hour=15), CAIRO)
            put_bars(
                s,
                [
                    Bar(
                        "sec_etel",
                        d,
                        Decimal("35"),
                        Decimal("36"),
                        Decimal("34"),
                        Decimal(str(35 + i)),
                        Decimal("800"),
                    )
                    for i, d in enumerate(etel_bars)
                ],
                obs,
                available_at=avail_etel,
            )
        entry.record_cash(
            s,
            account_id=st.account_id,
            kind="DEPOSIT",
            on=first_d,
            amount=Decimal("50000"),
            submission_id="sub_cash_1",
            origin=C.Origin.MANUAL,
            mode="real",
        )
        if hold_unpriced_etel:
            entry.record_fill(
                s,
                account_id=st.account_id,
                side="BUY",
                security_id="sec_etel",
                trade_date=comi_bars[-1],
                quantity=Decimal("100"),
                price=Decimal("35"),
                fees=Decimal("2"),
                settlement_date=comi_bars[-1] + timedelta(days=2),
                submission_id="sub_buy_etel",
                origin=C.Origin.MANUAL,
                mode="real",
            )
    return st, comi_bars


def test_integrated_primary_collector_outage_blocks_publication_and_surfaces_everywhere(tmp_path):
    """Primary EGX whole-market capture failure + failed collector step produces OUTAGE (exit 5), never hides failure."""
    collector = tmp_path / "collector"
    rdir = collector / "runs" / "20261112T100000Z"
    rdir.mkdir(parents=True)
    stderr_file = rdir / "egx-market-watch.stderr.txt"
    stderr_file.write_text("ConnectionError: HTTP 503 upstream EGX gateway unavailable", encoding="utf-8")
    (rdir / "run.json").write_text(
        json.dumps({
            "finished_at_utc": "2026-11-12T10:02:00+00:00",
            "steps": [{"step": "egx-market-watch", "exit_code": 5, "timed_out": False, "stderr": str(stderr_file)}],
        }),
        encoding="utf-8",
    )
    cap = collector / "captures" / "20261112T100001Z_snap_fail"
    cap.mkdir(parents=True)
    (cap / "provenance.json").write_text(
        json.dumps({
            "source": "egx",
            "kind": "snapshot",
            "error": "Invalid market-watch source identifier",
            "fetched_at_utc": "2026-11-12T10:00:05+00:00",
        }),
        encoding="utf-8",
    )

    now = datetime(2026, 11, 12, 12, 0, tzinfo=timezone.utc)
    doc = B.build(collector, now=now)
    assert doc["outcome"]["state"] == "FAILED"
    assert doc["outcome"]["exit_code"] == 5
    assert doc["outcome"]["publishable"] is False
    egx_whole = next(c for c in doc["collection"] if c["component"] == "egx_whole_market")
    assert egx_whole["state"] == "FAILED"
    assert any(e.get("code") == "SNAPSHOT_ABORTED" for e in egx_whole["errors"])

    home = tmp_path / "home_missing_db"
    home.mkdir()
    market_home = tmp_path / "market_home"
    market_home.mkdir()
    st = load_settings(None, home=home, mode="real")
    svc = SV.ReadService(st)
    summary = STATUS.source_outage_and_staleness_summary(
        svc, collector_root=collector, market_home=market_home, now=now
    )
    assert summary["overall_state"] == "OUTAGE"
    assert summary["calendar_verified"] is False
    assert summary["calendar_verification"] == "UNVERIFIED"
    outage_names = {x["source"] for x in summary["outage_sources"]}
    assert "egx_whole_market" in outage_names
    assert "collector:egx-market-watch" in outage_names
    assert not st.db_path.exists()


def test_integrated_optional_quota_bot_check_and_quarantine_preserve_partial_snapshot_and_staging(tmp_path):
    """Optional HTTP 429 quota, SOURCE_BOT_CHECK, and INSTRUMENT_TYPE_MISMATCH stay PARTIAL (exit 2) and surface in API/staging."""
    now = datetime(2026, 11, 12, 12, 0, tzinfo=timezone.utc)
    fetched = "2026-11-12T10:00:00+00:00"
    sessions = [("2026-11-10", "88.0"), ("2026-11-11", "89.0"), ("2026-11-12", "90.0")]

    collector = tmp_path / "collector"
    rdir = collector / "runs" / "20261112T100000Z"
    rdir.mkdir(parents=True)
    doc_err = rdir / "public-document-sample.stderr.txt"
    doc_err.write_text("HTTP 429 Too Many Requests: upstream quota exceeded", encoding="utf-8")
    (rdir / "run.json").write_text(
        json.dumps({
            "finished_at_utc": "2026-11-12T10:01:00+00:00",
            "steps": [
                {"step": "egx-market-watch", "exit_code": 0, "timed_out": False},
                {"step": "public-document-sample", "exit_code": 1, "timed_out": False, "stderr": str(doc_err)},
            ],
        }),
        encoding="utf-8",
    )
    (rdir / "public-document-sample.stdout.txt").write_text(
        json.dumps({
            "finished_at_utc": "2026-11-12T10:00:50+00:00",
            "reports": [],
            "egx_headline_count": 0,
            "errors": [{"source": "cib", "error": "HTTP 403 / bot check / captcha"}],
        }),
        encoding="utf-8",
    )
    _write_whole_market_capture(
        collector, "20261112T100001Z_snap", fetched_at=fetched, write_time="202611121430", trade_date="2026-11-12"
    )
    _write_history_capture(
        collector, "20261112T100002Z_egx", source="egx", isin=COMI_ISIN, symbol="COMI.CA", bars=sessions, fetched_at=fetched, clean=True
    )
    _write_history_capture(
        collector, "20261112T100003Z_yahoo", source="yahoo", isin=COMI_ISIN, symbol="COMI.CA", bars=sessions, fetched_at=fetched, clean=False
    )
    mub_path = _write_mubasher_export(tmp_path / "mubasher", captured_at=fetched)

    doc = B.build(collector, mubasher_export=mub_path, now=now)
    assert doc["outcome"]["state"] == "PARTIAL"
    assert doc["outcome"]["exit_code"] == 2
    assert doc["outcome"]["publishable"] is True
    assert doc["outcome"]["component_states"]["egx_whole_market"] == "OK"
    assert doc["outcome"]["component_states"]["egx_price_history"] == "OK"
    assert doc["outcome"]["component_states"]["mubasher"] == "OK"
    assert doc["outcome"]["component_states"]["yahoo_price_history"] == "BLOCKED"
    assert doc["outcome"]["component_states"]["egx_documents"] == "BLOCKED"

    market_home = tmp_path / "market_home"
    B.write_snapshot(doc, market_home)

    # Real staging import in an isolated staging home
    staging_home = tmp_path / "staging_home"
    staging_st = load_settings(None, home=staging_home, mode="real")
    with Store.open(staging_st.db_path) as sg_store:
        imp = CL.import_collection(sg_store, collector)
        assert imp["series_inserted"] >= 2

    real_home = tmp_path / "real_home"
    st, _ = _seed_real_home(
        real_home,
        comi_bars=[date(2026, 11, 10), date(2026, 11, 11), date(2026, 11, 12)],
        etel_bars=[date(2026, 11, 10), date(2026, 11, 11), date(2026, 11, 12)],
    )
    before_hash = _db_hash(st.db_path)

    client = TestClient(
        create_app(st, port=PORT, token="tok-t086", collector_root=collector, staging_home=staging_home, market_home=market_home),
        base_url=ORIGIN,
    )
    m_resp = client.get("/api/v1/market/status")
    assert m_resp.status_code == 200, m_resp.text
    m_data = m_resp.json()["data"]
    assert m_data["data_status"]["state"] == "PARTIAL"
    assert any("INSTRUMENT_TYPE_MISMATCH" in r or "quarantined" in r for r in m_data["data_status"]["reasons"])
    assert any("SOURCE_BOT_CHECK" in r or "bot check" in r for r in m_data["data_status"]["reasons"])

    s_resp = client.get("/api/v1/staging/summary")
    assert s_resp.status_code == 200, s_resp.text
    assert s_resp.json()["data"]["series"] >= 2

    svc = SV.ReadService(st)
    summary = STATUS.source_outage_and_staleness_summary(
        svc, collector_root=collector, market_home=market_home, staging_home=staging_home, now=now
    )
    assert summary["overall_state"] == "PARTIAL"
    assert summary["outage_sources"] == []
    blocked_names = {x["source"] for x in summary["quota_or_bot_blocked"]}
    assert {"yahoo_price_history", "egx_documents", "collector:public-document-sample"} <= blocked_names
    assert summary["staging_summary"] is not None
    assert summary["staging_summary"]["series"] >= 2
    assert summary["calendar_verified"] is False

    # Read-only guarantee: writer lock still opens and DB file is unchanged
    with Store.open(st.db_path):
        pass
    assert _db_hash(st.db_path) == before_hash


def test_integrated_wall_clock_staleness_and_daily_report_stage_and_valuation_impacts(tmp_path):
    """Wall-clock stale snapshots/bars plus real pipeline PROPOSAL_WITHHELD and STAGE_FAILED propagate cleanly end-to-end."""
    today = datetime.now(CAIRO).date()
    issued_now = datetime.now(timezone.utc).astimezone(CAIRO) + timedelta(minutes=1)

    # Part A: Wall-clock stale snapshot + aged bars (ETEL lagging COMI -> Freshness STALE; COMI aged -> MARKET_DATA_STALE)
    comi_aged = [d for d in (today - timedelta(days=i) for i in range(18, 9, -1)) if d.weekday() not in (4, 5)]
    etel_aged = [d for d in (today - timedelta(days=i) for i in range(28, 19, -1)) if d.weekday() not in (4, 5)]
    home_a = tmp_path / "home_stale"
    st_a, _ = _seed_real_home(home_a, comi_bars=comi_aged, etel_bars=etel_aged)
    with Store.open(st_a.db_path) as s:
        res_a = P.run_daily(s, st_a, as_of=None, issued_at=issued_now, knowledge="recorded")
    assert any("MARKET_DATA_STALE" in f for f in res_a.report.body["coverage"]["flags"])

    collector_a = tmp_path / "collector_a"
    fetched_old = "2026-10-29T10:00:00+00:00"
    _write_whole_market_capture(
        collector_a, "20261029T100001Z_snap", fetched_at=fetched_old, write_time="202610291430", trade_date="2026-10-29"
    )
    _write_history_capture(
        collector_a,
        "20261029T100002Z_egx",
        source="egx",
        isin=COMI_ISIN,
        symbol="COMI.CA",
        bars=[("2026-10-28", "88.0"), ("2026-10-29", "90.0")],
        fetched_at=fetched_old,
        clean=True,
    )
    mub_old = _write_mubasher_export(tmp_path / "mub_a", captured_at=fetched_old)
    built_old = datetime(2026, 10, 29, 12, 0, tzinfo=timezone.utc)
    doc_old = B.build(collector_a, mubasher_export=mub_old, now=built_old)
    market_a = tmp_path / "market_a"
    B.write_snapshot(doc_old, market_a)

    before_a = _db_hash(st_a.db_path)
    client_a = TestClient(create_app(st_a, port=PORT, token="tok-a", market_home=market_a), base_url=ORIGIN)
    fresh_resp = client_a.get("/api/v1/system/freshness")
    assert fresh_resp.status_code == 200, fresh_resp.text
    assert any(row["status"] == "STALE" for row in fresh_resp.json()["data"]["rows"])

    later_now = datetime.now(timezone.utc) + timedelta(days=B.FRESH_DAYS + 2)
    sum_a = STATUS.source_outage_and_staleness_summary(
        SV.ReadService(st_a), collector_root=collector_a, market_home=market_a, now=later_now
    )
    assert sum_a["overall_state"] == "STALE"
    stale_layers = {x["layer"] for x in sum_a["stale_sources"]}
    assert {"market", "database", "report"} <= stale_layers
    assert sum_a["report_impact"]["stale_flagged"] is True
    assert _db_hash(st_a.db_path) == before_a

    # Part B1: Unpriced held security -> PROPOSAL_WITHHELD, holdings_value is None (never 0), status PARTIAL
    b1_dates = [d for d in (today - timedelta(days=i) for i in range(210, -1, -1)) if d.weekday() not in (4, 5)][-125:]
    recent_bars = b1_dates[-5:]
    st_b1 = load_settings(None, home=tmp_path / "home_unpriced", mode="demo")
    obs_b1 = fixture_obs("obs_demo_unpriced", origin=C.Origin.DEMO, source_id="demo:unpriced")
    avail_b1 = datetime.combine(b1_dates[-1], datetime.min.time().replace(hour=15), CAIRO)
    with Store.open(st_b1.db_path) as s:
        master.add_version(
            s,
            C.SecurityVersion(
                security_id="DEMO-FXA",
                valid_from=b1_dates[0],
                ticker="FXA",
                isin="ZZDEMO000001",
                name_en="Fixture Alpha Bank",
                status=C.ListingStatus.LISTED,
                origin=C.Origin.DEMO,
                observation_id=obs_b1.observation_id,
            ),
        )
        master.add_version(
            s,
            C.SecurityVersion(
                security_id="DEMO-FXB",
                valid_from=b1_dates[0],
                ticker="FXB",
                isin="ZZDEMO000002",
                name_en="Fixture Beta Cement",
                status=C.ListingStatus.LISTED,
                origin=C.Origin.DEMO,
                observation_id=obs_b1.observation_id,
            ),
        )
        for sid, base_px in (("DEMO-FXA", Decimal("50.00")), ("DEMO-FXB", Decimal("25.00"))):
            put_bars(
                s,
                [
                    Bar(
                        sid,
                        d,
                        base_px + Decimal(i) * Decimal("0.10"),
                        base_px + Decimal(i) * Decimal("0.10") + Decimal("0.50"),
                        base_px + Decimal(i) * Decimal("0.10") - Decimal("0.50"),
                        base_px + Decimal(i) * Decimal("0.10"),
                        Decimal("100000"),
                        (base_px + Decimal(i) * Decimal("0.10")) * Decimal("100000"),
                        200,
                    )
                    for i, d in enumerate(b1_dates)
                ],
                obs_b1,
                available_at=avail_b1,
            )
        for rid, rt, val, scope in (
            ("rule_b1_settle", C.RuleType.SETTLEMENT_LAG_SESSIONS, {"sessions": 2}, "EGX"),
            ("rule_b1_comm", C.RuleType.COMMISSION, {"rate": "0.0015", "min": "5"}, "EGX"),
            ("rule_b1_exch", C.RuleType.EXCHANGE_FEE, {"rate": "0.0002"}, "EGX"),
            ("rule_b1_tax", C.RuleType.TAX, {"buy_rate": "0", "sell_rate": "0.0005"}, "EGX"),
            ("rule_b1_tick", C.RuleType.TICK_SIZE, {"bands": [["1000000000", "0.01"]]}, "EGX"),
            ("rule_b1_lot", C.RuleType.LOT_SIZE, {"lot": 1}, "EGX"),
            ("rule_b1_part", C.RuleType.MAX_PARTICIPATION, {"cap": "0.10"}, "sim"),
            (
                "rule_b1_cal",
                C.RuleType.TRADING_CALENDAR,
                {"weekend": ["FRI", "SAT"], "holidays": [], "first": b1_dates[0].isoformat(), "last": b1_dates[-1].isoformat()},
                "EGX",
            ),
        ):
            s.put(C.MarketRuleVersion(rule_id=rid, rule_type=rt, scope=scope, value=val, effective_from=b1_dates[0], origin=C.Origin.FIXTURE))
        entry.record_cash(
            s,
            account_id=st_b1.account_id,
            kind="DEPOSIT",
            on=b1_dates[0],
            amount=Decimal("100000"),
            submission_id="cash-b1",
            origin=C.Origin.DEMO,
            mode="demo",
        )
        P.register_demo_strategy(s, approved_at=datetime.combine(b1_dates[0], datetime.min.time(), CAIRO))
        entry.record_fill(
            s,
            account_id=st_b1.account_id,
            side="BUY",
            security_id="DEMO-NOPX",
            trade_date=b1_dates[0],
            quantity=Decimal("100"),
            price=Decimal("10.00"),
            fees=Decimal("2.00"),
            settlement_date=b1_dates[1],
            submission_id="fill-nopx",
            origin=C.Origin.DEMO,
            mode="demo",
        )
        res_b1 = P.run_daily(s, st_b1, as_of=b1_dates[-1], issued_at=issued_now, knowledge="recorded")
    assert res_b1.status == "PARTIAL"
    assert res_b1.report.body["book"]["holdings_value"] is None
    assert res_b1.report.body["book"]["valuation_unavailable"] == ["DEMO-NOPX"]
    assert any("PROPOSAL_WITHHELD" in f for f in res_b1.report.body["coverage"]["flags"])

    before_b1 = _db_hash(st_b1.db_path)
    sum_b1 = STATUS.source_outage_and_staleness_summary(SV.ReadService(st_b1))
    assert sum_b1["overall_state"] == "PARTIAL"
    assert sum_b1["report_impact"]["proposal_withheld"] is True
    assert sum_b1["report_impact"]["holdings_value"] is None
    assert sum_b1["report_impact"]["valuation_unavailable"] == ["DEMO-NOPX"]
    assert _db_hash(st_b1.db_path) == before_b1

    # Part B2: Authentic STAGE_FAILED:staging -> /api/v1/system & summary expose stage_errors & OUTAGE cleanly
    home_b2 = tmp_path / "home_stage_err"
    st_b2, _ = _seed_real_home(home_b2, comi_bars=recent_bars, etel_bars=recent_bars)
    with Store.open(st_b2.db_path) as s:
        s.conn.execute("DROP TABLE staged_series")
        s.conn.commit()
        res_b2 = P.run_daily(s, st_b2, as_of=recent_bars[-1], issued_at=issued_now, knowledge="recorded")
    assert res_b2.status == "PARTIAL"
    assert "STAGE_FAILED:staging" in res_b2.report.body["coverage"]["flags"]
    assert res_b2.report.body["coverage"]["stage_errors"]

    before_b2 = _db_hash(st_b2.db_path)
    client_b2 = TestClient(create_app(st_b2, port=PORT, token="tok-b2"), base_url=ORIGIN)
    sys_resp = client_b2.get(f"/api/v1/system?report={res_b2.report.report_id}")
    assert sys_resp.status_code == 200, sys_resp.text
    sys_payload = sys_resp.json()["data"]
    runs = sys_payload["runs"]
    assert runs and runs[0]["status"] == "PARTIAL"
    assert runs[0]["stage_errors"] >= 1
    assert runs[0]["flags"] >= 1
    assert "stage(s) failed" in runs[0]["status_text"]
    assert any(n.get("raw") == "STAGE_FAILED:staging" for n in sys_payload["notes"])

    sum_b2 = STATUS.source_outage_and_staleness_summary(SV.ReadService(st_b2))
    assert sum_b2["overall_state"] == "OUTAGE"
    assert any(x["layer"] == "report" and "stage" in x["source"] for x in sum_b2["outage_sources"])
    assert sum_b2["report_impact"]["stage_errors"]
    assert _db_hash(st_b2.db_path) == before_b2
