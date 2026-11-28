from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import json
import sqlite3

from starlette.testclient import TestClient

from egxlab.api.app import create_app
from egxlab.api.service import config_identity
from egxlab.config import Settings
from egxlab.staging.egypt_macro import MacroLedger, MacroObservation


def test_enrichment_api_routes_degrade_to_unavailable_on_empty_home(tmp_path):
    settings = Settings(home=tmp_path / "home", mode="real")
    app = create_app(settings, port=8802, token="test-tok")
    client = TestClient(app, base_url="http://127.0.0.1:8802")

    for path in ("/api/v1/research/macro", "/api/v1/research/disclosures", "/api/v1/research/reconciliation"):
        resp = client.get(path)
        assert resp.status_code == 200
        body = resp.json()
        assert body["data"]["status"] == "UNAVAILABLE"
        assert body["data"]["admission"] == "RESEARCH_ONLY"


def test_enrichment_api_routes_serve_populated_readonly_data_and_isolate_demo(tmp_path):
    settings = Settings(home=tmp_path / "home", mode="real")
    macro_dir = tmp_path / "macro"
    disc_dir = tmp_path / "disc"
    enrich_dir = tmp_path / "enrich"
    macro_dir.mkdir()
    disc_dir.mkdir()
    enrich_dir.mkdir()

    now = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)
    ledger = MacroLedger(macro_dir / "egypt_macro.sqlite")
    # Insert 2024 BEFORE 1960 (World Bank descending order) to verify latest source_period wins, not max(id).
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
            ),
            MacroObservation(
                source="WORLD_BANK_V2",
                source_tier="OFFICIAL_MULTILATERAL_API",
                indicator="FR.INR.LEND",
                indicator_name="Lending interest rate (%)",
                country_or_pair="EGY",
                source_period="1960",
                value=Decimal("8.00"),
                unit="%",
                recorded_at_utc=now.isoformat(),
                available_at_utc=None,
                raw_sha256="a" * 64,
                source_url="https://api.worldbank.org/x",
            ),
        ],
    )
    # Record Sat before Mon for OPEN_ER_API_V6: lexical "Sat" > "Mon" must not freeze on Sat.
    t_mon = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
    ledger.record_fetch(
        source="OPEN_ER_API_V6",
        source_url="https://open.er-api.com/v6/latest/USD",
        recorded_at=now,
        http_status=200,
        raw_sha256="e" * 64,
        byte_count=5,
        observations=[
            MacroObservation(
                source="OPEN_ER_API_V6",
                source_tier="PUBLIC_FX_AGGREGATOR_UNVERIFIED_PRIMARY",
                indicator="EGP_USD_MID",
                indicator_name="EGP per USD mid rate (open.er-api.com)",
                country_or_pair="USD/EGP",
                source_period="Sat, 28 Nov 2026 00:02:31 +0000",
                value=Decimal("54.820000"),
                unit="EGP",
                recorded_at_utc=now.isoformat(),
                available_at_utc=None,
                raw_sha256="e" * 64,
                source_url="https://open.er-api.com/v6/latest/USD",
            )
        ],
    )
    ledger.record_fetch(
        source="OPEN_ER_API_V6",
        source_url="https://open.er-api.com/v6/latest/USD",
        recorded_at=t_mon,
        http_status=200,
        raw_sha256="f" * 64,
        byte_count=5,
        observations=[
            MacroObservation(
                source="OPEN_ER_API_V6",
                source_tier="PUBLIC_FX_AGGREGATOR_UNVERIFIED_PRIMARY",
                indicator="EGP_USD_MID",
                indicator_name="EGP per USD mid rate (open.er-api.com)",
                country_or_pair="USD/EGP",
                source_period="Mon, 30 Nov 2026 00:02:31 +0000",
                value=Decimal("55.100000"),
                unit="EGP",
                recorded_at_utc=t_mon.isoformat(),
                available_at_utc=None,
                raw_sha256="f" * 64,
                source_url="https://open.er-api.com/v6/latest/USD",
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
        # Insert 205 rows so an older FINANCIAL_RESULTS item sits past index 200.
        for idx in range(205):
            conn.execute(
                "INSERT INTO recovery_sighting VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    100000 + idx,
                    now.isoformat(),
                    "c" * 64,
                    "Board Routine Notice" if idx < 204 else "COMI Reports Financial Results",
                    "خبر",
                    f"2026-11-{(idx % 28) + 1:02d}T11:52:19",
                    "d" * 64,
                ),
            )
        conn.execute(
            "INSERT INTO recovery_sighting VALUES (?, ?, ?, ?, ?, ?, ?)",
            (298645, now.isoformat(), "c" * 64, "ETEL Cash Dividend Distribution", "توزيع كوبون", "2020-01-01T10:00:00", "d" * 64),
        )

    (enrich_dir / "reconciliation_summary.json").write_text(
        json.dumps({"status": "OK", "snapshot_file": "snap.json", "stocks_compared": 1, "totals_by_status": {"MATCH": 2}, "stocks": [{"symbol": "COMI.CA"}]}),
        encoding="utf-8",
    )

    assert config_identity(settings, None, None, None, None) == config_identity(settings, None, None, None, None, None, None, None)
    assert config_identity(settings, None, None, None, None) != config_identity(
        settings, None, None, None, None, macro_home=macro_dir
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
    assert r_macro.json()["data"]["observation_count"] == 4
    by_ind = {row["indicator"]: row for row in r_macro.json()["data"]["latest_by_indicator"]}
    assert by_ind["FR.INR.LEND"]["source_period"] == "2024"
    assert by_ind["FR.INR.LEND"]["value_decimal"] == "24.29"
    assert by_ind["EGP_USD_MID"]["source_period"] == "Mon, 30 Nov 2026 00:02:31 +0000"
    assert by_ind["EGP_USD_MID"]["value_decimal"] == "55.100000"
    assert r_macro.json()["data"]["production_eligible"] is False

    # Oldest sighting (2020-01-01) beyond row 200 is still found by ?tag=DIVIDEND.
    r_disc = client.get("/api/v1/research/disclosures?tag=DIVIDEND")
    assert r_disc.status_code == 200
    assert r_disc.json()["data"]["total_sightings"] == 206
    assert r_disc.json()["data"]["samples"][0]["code"] == 298645
    assert r_disc.json()["data"]["samples"][0]["admits_financial_figures"] is False

    # Strict integer validation on ?limit=
    assert client.get("/api/v1/research/disclosures?limit=0").status_code == 400
    assert client.get("/api/v1/research/disclosures?limit=all").status_code == 400

    r_rec = client.get("/api/v1/research/reconciliation")
    assert r_rec.status_code == 200
    assert r_rec.json()["data"]["stocks_compared"] == 1
    assert r_rec.json()["data"]["infers_exchange_closure"] is False

    # Non-dict JSON and invalid totals_by_status values return clean status=INVALID instead of 400/500
    (enrich_dir / "reconciliation_summary.json").write_text("[]", encoding="utf-8")
    r_invalid = client.get("/api/v1/research/reconciliation")
    assert r_invalid.status_code == 200
    assert r_invalid.json()["data"]["status"] == "INVALID"
    (enrich_dir / "reconciliation_summary.json").write_text(
        json.dumps({"status": "OK", "totals_by_status": {"MATCH": None}}), encoding="utf-8"
    )
    r_invalid_tot = client.get("/api/v1/research/reconciliation")
    assert r_invalid_tot.status_code == 200
    assert r_invalid_tot.json()["data"]["status"] == "INVALID"

    # Demo mode must never expose real enrichment directories
    demo_app = create_app(
        Settings(home=tmp_path / "demo_home", mode="demo"),
        port=8802,
        token="test-tok",
        macro_home=macro_dir,
        disclosure_home=disc_dir,
        enrichment_home=enrich_dir,
    )
    demo_client = TestClient(demo_app, base_url="http://127.0.0.1:8802")
    for path in ("/api/v1/research/macro", "/api/v1/research/disclosures", "/api/v1/research/reconciliation"):
        resp = demo_client.get(path)
        assert resp.status_code == 200
        assert resp.json()["data"]["status"] == "UNAVAILABLE"
