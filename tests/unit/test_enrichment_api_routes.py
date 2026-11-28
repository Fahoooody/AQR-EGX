from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import json
import sqlite3

from starlette.testclient import TestClient

from egxlab.api.app import create_app
from egxlab.config import Settings
from egxlab.staging.egypt_macro import MacroLedger, MacroObservation


def test_enrichment_api_routes_degrade_to_unavailable_on_empty_home(tmp_path):
    settings = Settings(home=tmp_path / "home")
    app = create_app(settings, port=8802, token="test-tok")
    client = TestClient(app, base_url="http://127.0.0.1:8802")

    for path in ("/api/v1/research/macro", "/api/v1/research/disclosures", "/api/v1/research/reconciliation"):
        resp = client.get(path)
        assert resp.status_code == 200
        body = resp.json()
        assert body["data"]["status"] == "UNAVAILABLE"
        assert body["data"]["admission"] == "RESEARCH_ONLY"


def test_enrichment_api_routes_serve_populated_readonly_data(tmp_path):
    settings = Settings(home=tmp_path / "home")
    macro_dir = tmp_path / "macro"
    disc_dir = tmp_path / "disc"
    enrich_dir = tmp_path / "enrich"
    macro_dir.mkdir()
    disc_dir.mkdir()
    enrich_dir.mkdir()

    now = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)
    ledger = MacroLedger(macro_dir / "egypt_macro.sqlite")
    ledger.record_fetch(
        source="WORLD_BANK_V2",
        source_url="https://api.worldbank.org/x",
        recorded_at=now,
        http_status=200,
        raw_sha256="a" * 64,
        byte_count=5,
        observations=[
            MacroObservation(
                source="WORLD_BANK_V2",
                source_tier="OFFICIAL_MULTILATERAL_API",
                indicator="FR.INR.LEND",
                indicator_name="Lending interest rate (%)",
                country_or_pair="EGY",
                source_period="2024",
                value=Decimal("24.29"),
                unit="%",
                recorded_at_utc=now.isoformat(),
                available_at_utc=None,
                raw_sha256="a" * 64,
                source_url="https://api.worldbank.org/x",
            )
        ],
    )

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
            (298645, now.isoformat(), "c" * 64, "COMI Reports Financial Results", "نتائج أعمال", "2026-11-26T11:52:19", "d" * 64),
        )

    (enrich_dir / "reconciliation_summary.json").write_text(
        json.dumps({"status": "OK", "snapshot_file": "snap.json", "stocks_compared": 1, "totals_by_status": {"MATCH": 2}, "stocks": [{"symbol": "COMI.CA"}]}),
        encoding="utf-8",
    )

    app = create_app(
        settings,
        port=8802,
        token="test-tok",
        macro_home=macro_dir,
        disclosure_home=disc_dir,
        enrichment_home=enrich_dir,
    )
    client = TestClient(app, base_url="http://127.0.0.1:8802")

    r_macro = client.get("/api/v1/research/macro")
    assert r_macro.status_code == 200
    assert r_macro.json()["data"]["observation_count"] == 1
    assert r_macro.json()["data"]["latest_by_indicator"][0]["indicator"] == "FR.INR.LEND"
    assert r_macro.json()["data"]["production_eligible"] is False

    r_disc = client.get("/api/v1/research/disclosures?tag=FINANCIAL_RESULTS")
    assert r_disc.status_code == 200
    assert r_disc.json()["data"]["total_sightings"] == 1
    assert r_disc.json()["data"]["samples"][0]["admits_financial_figures"] is False

    r_rec = client.get("/api/v1/research/reconciliation")
    assert r_rec.status_code == 200
    assert r_rec.json()["data"]["stocks_compared"] == 1
    assert r_rec.json()["data"]["infers_exchange_closure"] is False
