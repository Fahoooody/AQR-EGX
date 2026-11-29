from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import hashlib
import json
import sqlite3
from urllib.parse import unquote

import pytest
from starlette.testclient import TestClient

from egxlab.api.app import create_app
from egxlab.api.market_view import MarketService
from egxlab.api.service import ReadService
from egxlab.config import Settings, load_settings
from egxlab.db.store import Store
from egxlab.research.pit_replay import ReplayDisclosureEvent, ReplayMarketEvent, run_pit_replay


def test_store_open_readonly_uri_handles_special_chars_and_sets_busy_timeout(tmp_path):
    db_dir = tmp_path / "dir#with%special chars"
    db_dir.mkdir(parents=True)
    db_path = db_dir / "ledger#1.sqlite"
    with Store.open(db_path) as writer:
        indexes = {r[1] for r in writer.conn.execute("PRAGMA index_list(docs)").fetchall()}
        assert "ix_docs_kind_origin" in indexes

    with Store.open_readonly(db_path) as ro:
        assert ro.conn.execute("PRAGMA query_only").fetchone()[0] == 1
        assert ro.conn.execute("PRAGMA busy_timeout").fetchone()[0] == 5000
        assert unquote(db_path.name) in str(ro.path)


def test_market_service_thread_safety_under_concurrent_status_and_require(tmp_path):
    mkt = tmp_path / "market"
    mkt.mkdir()
    snap = {
        "schema": "aqr.market.snapshot/1",
        "built_at_utc": "2026-11-29T10:00:00+00:00",
        "published_at_utc": "2026-11-29T10:01:00+00:00",
        "outcome": {"state": "PARTIAL", "publishable": True, "exit_code": 2, "reasons": []},
        "collection": [],
        "securities": [{"isin": "EGS60121C018", "symbol": "COMI.CA"}],
    }
    (mkt / "market_snapshot_20261129T100000Z.json").write_text(json.dumps(snap), encoding="utf-8")
    st = load_settings(None, mode="real", home=tmp_path / "home")
    ms = MarketService(ReadService(st), mkt)

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(lambda _: ms.status().data.snapshot_file, range(18)))
    assert results == ["market_snapshot_20261129T100000Z.json"] * 18


def test_pit_replay_rejects_nonfinite_and_reports_native_engine_mode():
    cairo = timezone(timedelta(hours=2))
    now = datetime(2026, 11, 29, 10, 0, tzinfo=cairo)
    with pytest.raises(ValueError):
        ReplayMarketEvent(
            event_id="m1",
            symbol="COMI",
            session="2026-11-29",
            event_timestamp=now,
            known_from=now,
            close_price=float("inf"),
        )
    with pytest.raises(ValueError):
        ReplayDisclosureEvent(
            event_id="d1",
            symbol="COMI",
            fiscal_period="2026Q3",
            metric_name="net_income",
            metric_value=float("nan"),
            currency="EGP",
            reporting_basis="CONSOLIDATED",
            event_timestamp=now,
            known_from=now,
        )

    ok_ev = ReplayMarketEvent(
        event_id="m_ok",
        symbol="COMI",
        session="2026-11-29",
        event_timestamp=now,
        known_from=now,
        close_price=80.0,
    )
    rep = run_pit_replay([ok_ev], [now])
    assert rep.engine_mode == "native_monotonic_pit_engine"


def test_write_maps_value_error_to_400_and_enrichment_uses_tag_cache(tmp_path, monkeypatch):
    disc_dir = tmp_path / "disc"
    disc_dir.mkdir()
    with sqlite3.connect(disc_dir / "disclosure_recovery.sqlite") as conn:
        conn.execute(
            """CREATE TABLE recovery_sighting (
                code INTEGER NOT NULL, captured_at TEXT NOT NULL, content_sha256 TEXT NOT NULL,
                heading_en TEXT NOT NULL, heading_ar TEXT NOT NULL, source_published_raw TEXT NOT NULL,
                page_sha256 TEXT NOT NULL, PRIMARY KEY (code, captured_at)
            )"""
        )
        conn.execute(
            "INSERT INTO recovery_sighting VALUES (?, ?, ?, ?, ?, ?, ?)",
            (299001, "2026-11-29T08:00:00Z", "c" * 64, "COMI Cash Dividend", "توزيع", "2026-11-29T08:00:00", "d" * 64),
        )

    app = create_app(
        Settings(home=tmp_path / "home", mode="real"),
        port=8805,
        token="tok-audit",
        disclosure_home=disc_dir,
    )
    client = TestClient(app, base_url="http://127.0.0.1:8805")
    r1 = client.get("/api/v1/research/disclosures")
    r2 = client.get("/api/v1/research/disclosures?tag=DIVIDEND")
    assert r1.status_code == 200 and r2.status_code == 200
    assert r2.json()["data"]["samples"][0]["code"] == 299001

    from egxlab.api.quant_view import Conflict

    monkeypatch.setattr(
        "egxlab.api.layouts.put",
        lambda *_a, **_kw: (_ for _ in ()).throw(ValueError("bad layout value")),
    )
    bad_val = client.put(
        "/api/v1/layouts/main",
        headers={"origin": "http://127.0.0.1:8805", "x-egx-session": "tok-audit"},
        json={"layout": {}},
    )
    assert bad_val.status_code == 400
    assert bad_val.json()["error"]["code"] == "bad_request"

    monkeypatch.setattr(
        "egxlab.api.layouts.put",
        lambda *_a, **_kw: (_ for _ in ()).throw(Conflict("stale layout conflict")),
    )
    bad_conflict = client.put(
        "/api/v1/layouts/main",
        headers={"origin": "http://127.0.0.1:8805", "x-egx-session": "tok-audit"},
        json={"layout": {}},
    )
    assert bad_conflict.status_code == 409
    assert bad_conflict.json()["error"]["code"] == "conflict"
