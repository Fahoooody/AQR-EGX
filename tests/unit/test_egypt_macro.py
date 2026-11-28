from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import json
import sqlite3

import pytest

from egxlab.staging.egypt_macro import (
    CBE_MIRROR_URL,
    MacroFetchError,
    MacroLedger,
    collect_egypt_macro,
    parse_cbe_fx_response,
    parse_imf_response,
    parse_world_bank_response,
)


def test_parse_world_bank_response_decimal_and_null_available_at():
    raw = json.dumps(
        [
            {"page": 1, "pages": 1, "total": 2},
            [
                {
                    "indicator": {"id": "FP.CPI.TOTL.ZG", "value": "Inflation, consumer prices (annual %)"},
                    "country": {"id": "EG", "value": "Egypt, Arab Rep."},
                    "countryiso3code": "EGY",
                    "date": "2024",
                    "value": 28.25,
                    "unit": "",
                },
                {
                    "indicator": {"id": "FP.CPI.TOTL.ZG", "value": "Inflation, consumer prices (annual %)"},
                    "country": {"id": "EG", "value": "Egypt, Arab Rep."},
                    "countryiso3code": "EGY",
                    "date": "2025",
                    "value": None,
                },
            ],
        ]
    ).encode("utf-8")
    now = datetime(2026, 11, 28, 13, 0, tzinfo=timezone.utc)
    obs = parse_world_bank_response(raw, indicator="FP.CPI.TOTL.ZG", retrieved_at=now, source_url="https://api.worldbank.org/test")
    assert len(obs) == 1
    assert obs[0].value == Decimal("28.25")
    assert obs[0].source_period == "2024"
    assert obs[0].available_at_utc is None
    assert obs[0].admission == "RESEARCH_ONLY"
    assert obs[0].production_eligible is False


def test_parse_imf_and_cbe_fx_hand_calculated_mid_and_unverified_mirror_tier():
    imf_raw = json.dumps({"values": {"PCPIPCH": {"EGY": {"2024": 33.3, "2025": 21.1}}}}).encode("utf-8")
    cbe_raw = json.dumps(
        {
            "date": "2026-11-28",
            "rates": {
                "USD": {"buy": "49.50", "sell": "49.60"},
                "EUR": {"buy": "52.10", "sell": "52.30"},
                "XYZ": {"buy": "1.00", "sell": "2.00"},
            },
        }
    ).encode("utf-8")
    now = datetime(2026, 11, 28, 13, 0, tzinfo=timezone.utc)
    imf_obs = parse_imf_response(imf_raw, indicator="PCPIPCH", retrieved_at=now, source_url="https://imf.test")
    assert [o.value for o in imf_obs] == [Decimal("33.3"), Decimal("21.1")]

    cbe_obs = parse_cbe_fx_response(cbe_raw, retrieved_at=now, source_url=CBE_MIRROR_URL, currencies=("USD", "EUR"))
    by_ind = {o.indicator: o for o in cbe_obs}
    assert by_ind["EGP_USD_MID"].value == Decimal("49.55")
    assert by_ind["EGP_EUR_MID"].value == Decimal("52.20")
    assert by_ind["EGP_USD_MID"].source_tier == "PUBLIC_MIRROR_OF_CBE_UNVERIFIED_PRIMARY"
    assert "EGP_XYZ_BUY" not in by_ind


def test_macro_ledger_is_append_only_and_collect_handles_partial_errors(tmp_path):
    wb_ok = json.dumps([{"page": 1}, [{"indicator": {"id": "FP.CPI.TOTL.ZG", "value": "CPI"}, "countryiso3code": "EGY", "date": "2024", "value": 28.25}]]).encode()
    imf_ok = json.dumps({"values": {"PCPIPCH": {"EGY": {"2024": 33.3}}}}).encode()

    def fake_fetch(url: str) -> tuple[int, bytes]:
        if "worldbank" in url:
            return 200, wb_ok
        if "imf" in url:
            return 200, imf_ok
        raise OSError("network offline")

    summary = collect_egypt_macro(
        tmp_path,
        fetcher=fake_fetch,
        wb_indicators=("FP.CPI.TOTL.ZG",),
        imf_indicators=("PCPIPCH",),
        include_cbe_mirror=True,
        include_open_er_api=False,
    )
    assert summary["total_parsed"] == 2
    assert summary["total_inserted"] == 2
    assert any(f["source"] == "CBE_FX_MIRROR" and f["status"] == "ERROR" for f in summary["fetches"])

    # Repeat identical payload -> deduped on (source, indicator, country_or_pair, source_period, raw_sha256)
    summary2 = collect_egypt_macro(
        tmp_path,
        fetcher=fake_fetch,
        wb_indicators=("FP.CPI.TOTL.ZG",),
        imf_indicators=("PCPIPCH",),
        include_cbe_mirror=False,
        include_open_er_api=False,
    )
    assert summary2["total_inserted"] == 0
    with sqlite3.connect(tmp_path / "egypt_macro.sqlite") as conn:
        assert conn.execute("SELECT count(*) FROM macro_observations").fetchone()[0] == 2
        assert conn.execute("SELECT count(*) FROM macro_fetches").fetchone()[0] == 5

    with pytest.raises(MacroFetchError):
        parse_world_bank_response(b"{bad", indicator="X", retrieved_at=datetime.now(timezone.utc), source_url="u")
    with pytest.raises(MacroFetchError):
        parse_cbe_fx_response(
            json.dumps({"error": "moved", "code": "data_moved_to_free_account"}).encode(),
            retrieved_at=datetime.now(timezone.utc),
        )
    # Naive datetime rejected
    with pytest.raises(ValueError):
        parse_world_bank_response(b"[]", indicator="X", retrieved_at=datetime(2026, 11, 28), source_url="u")
    # Null IMF series returns empty cleanly instead of AttributeError
    null_imf = json.dumps({"values": {"PCPIPCH": None}}).encode()
    assert parse_imf_response(null_imf, indicator="PCPIPCH", retrieved_at=datetime.now(timezone.utc), source_url="u") == []
    # Missing CBE date yields UNKNOWN (never retrieved_at date), and non-positive FX raises
    no_date_cbe = json.dumps({"rates": {"USD": {"buy": None, "bid": "49.10", "sell": "49.30"}}}).encode()
    obs_nd = parse_cbe_fx_response(no_date_cbe, retrieved_at=datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc), currencies=("USD",))
    assert all(o.source_period == "UNKNOWN" for o in obs_nd)
    assert any(o.indicator == "EGP_USD_BUY" and o.value == Decimal("49.10") for o in obs_nd)
    with pytest.raises(MacroFetchError):
        parse_cbe_fx_response(
            json.dumps({"date": "2026-11-28", "rates": {"USD": {"buy": "0", "sell": "49.0"}}}).encode(),
            retrieved_at=datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc),
            currencies=("USD",),
        )
    # Invalid indicator code rejected before URL formatting
    with pytest.raises(ValueError):
        collect_egypt_macro(tmp_path, wb_indicators=("BAD/INDICATOR",), imf_indicators=(), include_cbe_mirror=False)
