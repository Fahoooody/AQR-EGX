from __future__ import annotations

import csv
from datetime import datetime, timezone
import hashlib
import json
import sqlite3
from pathlib import Path

from egxlab.api.market_view import MarketService
from egxlab.api.service import ReadService
from egxlab.config import load_settings
from egxlab.market import build as B

NOW = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)


def _raw(root: Path, payload: bytes) -> str:
    sha = hashlib.sha256(payload).hexdigest()
    p = root / "raw" / sha[:2] / f"{sha}.bin"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(payload)
    return sha


def _setup_collector(root: Path) -> None:
    snap_dir = root / "captures" / "20261128T173004Z_1"
    snap_dir.mkdir(parents=True)
    rows = [
        {
            "isin": "EGS60121C018",
            "reuters": "COMI.CA",
            "name": "CIB",
            "nameA": "التجاري الدولي",
            "currShort": "L.E",
            "typeName": "Ordinary Shares",
            "lastTradeDate": "2026-11-28T00:00:00",
            "writeTime": "202611281430",
            "lastPrice": "50.0",
            "closePrice": "50.0",
            "openPrice": "49.5",
            "prevClose": "49.5",
            "high": "50.5",
            "low": "49.0",
            "volume": "10000",
            "value": "500000",
            "trades": "42",
        }
    ]
    sha = _raw(root, json.dumps({"totalCount": 1, "data": {"data": rows}}).encode("utf-8"))
    (snap_dir / "provenance.json").write_text(
        json.dumps(
            {
                "source": "egx",
                "kind": "snapshot",
                "day_key": "2026-11-28",
                "origin": "network",
                "requests": [{
                    "call_id": 1,
                    "url": "https://example.test/market-watch?Page=1&PageSize=50",
                    "method": "GET",
                    "fetched_at_utc": "2026-11-28T17:30:04+00:00",
                    "http_status": 200,
                    "raw_sha256": sha,
                }],
                "finished_at_utc": "2026-11-28T17:30:04+00:00",
                "parser_quality_status": "PARSED_RESEARCH_ONLY",
            }
        ),
        encoding="utf-8",
    )
    (snap_dir / "quality.json").write_text(
        json.dumps({"status": "PARSED_RESEARCH_ONLY", "row_count": 1}),
        encoding="utf-8",
    )
    cols = [
        "isin", "reuters", "name", "currShort", "lastTradeDate", "writeTime", "lastPrice", "closePrice",
        "openPrice", "prevClose", "high", "low", "volume", "value", "trades", "raw_sha256",
        "fetched_at_utc", "source_url", "instrument_kind", "raw_verified",
    ]
    with (snap_dir / "rows.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerow({**rows[0], "raw_sha256": sha, "fetched_at_utc": "2026-11-28T17:30:04+00:00",
                    "source_url": "https://example.test/mw", "instrument_kind": "EQUITY", "raw_verified": "True"})

    # Official EGX history
    egx_hist = root / "captures" / "20261128T173010Z_egx"
    egx_hist.mkdir(parents=True)
    (egx_hist / "provenance.json").write_text(
        json.dumps({"source": "egx", "kind": "history", "isin": "EGS60121C018", "symbol": "COMI.CA", "parser_quality_status": "PARSED_RESEARCH_ONLY"}),
        encoding="utf-8",
    )
    (egx_hist / "quality.json").write_text(
        json.dumps({"status": "PARSED_RESEARCH_ONLY", "raw_price_basis": "UNKNOWN", "errors": []}),
        encoding="utf-8",
    )
    with (egx_hist / "rows.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["isin", "symbol", "date", "close", "volume", "record_status"])
        w.writeheader()
        w.writerow({"isin": "EGS60121C018", "symbol": "COMI.CA", "date": "2026-11-26", "close": "50.0", "volume": "10000", "record_status": "PARSED_RESEARCH_ONLY"})

    # Quarantined Yahoo history (instrument_type_mismatch -> MUTUALFUND)
    yh_hist = root / "captures" / "20261128T173020Z_yh"
    yh_hist.mkdir(parents=True)
    (yh_hist / "provenance.json").write_text(
        json.dumps({"source": "yahoo", "kind": "history", "isin": "EGS60121C018", "symbol": "COMI.CA", "parser_quality_status": "QUARANTINED"}),
        encoding="utf-8",
    )
    (yh_hist / "quality.json").write_text(
        json.dumps({"status": "QUARANTINED", "raw_price_basis": "UNKNOWN", "errors": ["instrument_type_mismatch"]}),
        encoding="utf-8",
    )
    with (yh_hist / "rows.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["isin", "symbol", "date", "close", "volume", "record_status"])
        w.writeheader()
        w.writerow({"isin": "EGS60121C018", "symbol": "COMI.CA", "date": "2026-11-26", "close": "50.0", "volume": "10000", "record_status": "QUARANTINED"})


def _setup_disclosures(disc_home: Path) -> None:
    disc_home.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(disc_home / "disclosure_recovery.sqlite") as conn:
        conn.execute(
            "CREATE TABLE recovery_attempt (day TEXT, attempted_at TEXT, state TEXT, reason TEXT, item_count INTEGER, fingerprint TEXT)"
        )
        conn.execute(
            "CREATE TABLE recovery_sighting (code INTEGER, captured_at TEXT, content_sha256 TEXT, "
            "heading_en TEXT, heading_ar TEXT, source_published_raw TEXT, page_sha256 TEXT)"
        )
        conn.execute(
            "INSERT INTO recovery_attempt VALUES ('2026-10-29', '2026-11-29T08:25:29+00:00', 'COMPLETE', 'ok', 220, 'fp1')"
        )
        conn.execute(
            "INSERT INTO recovery_sighting VALUES (101, '2026-11-29T08:25:25+00:00', 'sha1', 'Earnings', 'أرباح', '2026-10-29T08:45:58', 'pg1')"
        )
        conn.commit()


def test_build_with_disclosure_ledger_and_retired_legacy_components_is_clean(tmp_path):
    col = tmp_path / "collector"
    disc = tmp_path / "disc"
    mkt = tmp_path / "market"
    _setup_collector(col)
    _setup_disclosures(disc)

    doc = B.build(col, disclosure_home=disc, retired_components=("yahoo_price_history", "mubasher"), now=NOW)
    out = doc["outcome"]
    assert out["state"] == "OK"
    assert out["exit_code"] == 0
    assert out["reasons"] == []
    assert out["retired_components"] == ["mubasher", "yahoo_price_history"]
    # Honest underlying states stay recorded in component_states / collection
    assert out["component_states"]["yahoo_price_history"] == "BLOCKED"
    assert out["component_states"]["mubasher"] == "UNAVAILABLE"
    assert out["component_states"]["egx_documents"] == "OK"

    by_comp = {c["component"]: c for c in doc["collection"]}
    assert by_comp["egx_documents"]["latest_success"]["rows"] == 1
    assert "Retired from official snapshot outcome" in by_comp["yahoo_price_history"]["notes"][-1]
    assert "Retired from official snapshot outcome" in by_comp["mubasher"]["notes"][-1]

    B.write_snapshot(doc, mkt)
    st = load_settings(None, home=tmp_path / "real_home", mode="real")
    ms = MarketService(ReadService(st), mkt)
    status = ms.status().data
    assert status.data_status is not None
    assert status.data_status.state == "RECENT"
    assert any("build verdict is OK" in r for r in status.data_status.reasons)
    assert not any("BLOCKED" in r or "PARTIAL" in r or "FAILED" in r for r in status.data_status.reasons)
    assert status.data_status.calendar_verified is False


def test_default_build_without_retire_or_disclosure_keeps_legacy_behavior(tmp_path):
    col = tmp_path / "collector"
    _setup_collector(col)
    doc = B.build(col, now=NOW)
    assert doc["outcome"]["state"] == "PARTIAL"
    assert any("yahoo_price_history is BLOCKED" in r for r in doc["outcome"]["reasons"])
