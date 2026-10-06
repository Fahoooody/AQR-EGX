"""Real-mode mechanics through the documented CSV route.

The REAL-origin rows here are built inside a temporary directory to exercise the code path. They are
not market data and are never stored in the repository.
"""
from __future__ import annotations

import json
import math
from datetime import date, timedelta
from pathlib import Path

import pytest

from egxlab import pipeline
from egxlab.config import load_settings
from egxlab.db.store import Store
from egxlab.ingest.csv_import import import_csv

pytestmark = pytest.mark.invariant


def _write(path: Path, header: str, rows: list[str], dataset: str) -> Path:
    path.write_text(header + "\n" + "\n".join(rows) + "\n", encoding="utf-8")
    (path.parent / (path.name + ".provenance.json")).write_text(json.dumps({
        "dataset": dataset, "origin": "REAL", "source_id": "csv:owner", "source_identity": "test-constructed file (mechanics test)",
        "source_url": None, "retrieved_at": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(), "published_at_policy": "unknown",
        "retention_basis": "test", "default_currency": "EGP", "date_format": None, "notes": "not market data"}), encoding="utf-8")
    return path


def _sessions(n: int, end: date | None = None) -> list[date]:
    """n Sun–Thu sessions ending at ``end`` (default: today in Cairo, so the data is fresh for the daily lane)."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    d, out = end or datetime.now(ZoneInfo("Africa/Cairo")).date(), []
    while len(out) < n:
        if d.weekday() not in (4, 5):          # Fri/Sat closed in this test calendar
            out.append(d)
        d -= timedelta(days=1)
    return sorted(out)


def test_real_mode_csv_route_and_verified_rule_gate(tmp_path):
    # RuleBook fee profile: costs come only from VERIFIED REAL rules (the owner's flat profile is tested below)
    st = load_settings(home=tmp_path / "home", mode="real", cost_profile="rulebook")
    s = Store.open(st.db_path)
    cal = _sessions(140)
    sec = _write(tmp_path / "securities.csv", "security_id,valid_from,valid_to,ticker,isin,name_en,name_ar,issuer_id,sector,currency,status,aliases",
                 ["T1,2026-01-01,,TSTA,,Test Alpha,اختبار ألفا,I1,Banks,EGP,LISTED,", "T2,2026-01-01,,TSTB,,Test Beta,اختبار بيتا,I2,Food,EGP,LISTED,"],
                 "securities")
    rows = []
    for i, d in enumerate(cal):
        for sid, base in (("TSTA", 20.0), ("TSTB", 8.0)):
            c = round(base * math.exp(0.02 * math.sin(i / 7) + 0.0005 * i), 2)
            rows.append(f"{sid},{d.isoformat()},{c},{c},{c},{c},100000,{round(c * 100000, 2)},50,EGP,EGP,")
    px = _write(tmp_path / "prices.csv", "security_ref,date,open,high,low,close,volume,value_traded,trades,currency,unit,published_at", rows, "prices")
    for p in (sec, px):
        rep = import_csv(s, p)
        assert not rep.quarantine_ids, rep
    r = pipeline.run_daily(s, st)
    body = r.report.body
    assert body["mode"] == "real" and len(body["cards"]) == 2
    assert any(f.startswith("COST_RULES_UNKNOWN") for f in body["coverage"]["flags"])
    assert all(c["net_opportunity"] is None for c in body["cards"])           # unknown costs block net claims
    assert all(c["action"] != "BUY" for c in body["cards"])

    # UNVERIFIED rules are stored but still unusable; VERIFIED needs a primary source
    hdr = "rule_id,rule_type,scope,value_json,effective_from,effective_to,adopted_at,published_at,verification,primary_source,notes"
    # (scopes carry no broker: the daily lane has no broker/plan in its context, so a broker-scoped rule blocks)
    rule_rows = ['r_comm,COMMISSION,EGX,"{""rate"": ""0.001""}",2026-01-01,,,,UNVERIFIED,,',
                 'r_fee,EXCHANGE_FEE,EGX,"{""rate"": ""0""}",2026-01-01,,,,VERIFIED,,']        # VERIFIED w/o source -> quarantined
    rep = import_csv(s, _write(tmp_path / "rules.csv", hdr, rule_rows, "market_rules"))
    assert rep.counts.get("quarantined") == 1
    r2 = pipeline.run_daily(s, st, force_new_run=True)
    assert any(f.startswith("COST_RULES_UNKNOWN") for f in r2.report.body["coverage"]["flags"])
    # VERIFIED needs primary evidence (sha256 of an archived page); a bare document name is quarantined
    rep = import_csv(s, _write(tmp_path / "rules1b.csv", hdr, ['r_comm1b,COMMISSION,EGX,"{""rate"": ""0.001""}",2026-01-01,,,,VERIFIED,broker tariff doc #T-1,'],
                               "market_rules"))
    assert rep.counts.get("quarantined") == 1
    ev = " sha256:" + "ab" * 32 + " retrieved 2026-01-02T00:00:00+00:00 evidence:"
    ok_rows = [f'r_comm2,COMMISSION,EGX,"{{""rate"": ""0.001""}}",2026-01-01,,,,VERIFIED,https://test.invalid/tariff{ev}e1,',
               f'r_fee2,EXCHANGE_FEE,EGX,"{{""rate"": ""0""}}",2026-01-01,,,,VERIFIED,https://test.invalid/notice1{ev}e2,',
               f'r_tax2,TAX,EGX,"{{""buy_rate"": ""0"", ""sell_rate"": ""0""}}",2026-01-01,,,,VERIFIED,https://test.invalid/notice2{ev}e3,']
    import_csv(s, _write(tmp_path / "rules2.csv", hdr, ok_rows, "market_rules"))
    r3 = pipeline.run_daily(s, st, force_new_run=True)
    assert not any(f.startswith("COST_RULES_UNKNOWN") for f in r3.report.body["coverage"]["flags"])
    assert all(c["forecasts"] for c in r3.report.body["cards"])                 # fresh data -> forecasts exist
    # no approved strategy and nothing held: no trade size, so no net estimate (never a generic round trip)
    assert all(c["net_opportunity"] is None and c["modeled_round_trip"] is None for c in r3.report.body["cards"])
    assert pipeline.verify_report(s, r3.report.report_id, r3.paths["json"]) == []
    # the owner's flat profile (default) prices fees without any rule; tick/lot/settlement rules stay required
    r4 = pipeline.run_daily(s, load_settings(home=tmp_path / "home", mode="real"), force_new_run=True)
    assert r4.report.body["cost_model"]["profile_id"] == "owner-flat-egp2"
    assert not any(f.startswith("COST_RULES_UNKNOWN") for f in r4.report.body["coverage"]["flags"])
    s.close()


def test_old_quote_is_stale_against_decision_date_in_real_mode(tmp_path):
    """A single two-year-old quote must be flagged stale and abstained, never presented as fresh."""
    st = load_settings(home=tmp_path / "home", mode="real")
    s = Store.open(st.db_path)
    import_csv(s, _write(tmp_path / "securities.csv", "security_id,valid_from,valid_to,ticker,isin,name_en,name_ar,issuer_id,sector,currency,status,aliases",
                         ["T1,2000-01-01,,TSTA,,Test Alpha,,,Banks,EGP,LISTED,"], "securities"))
    import_csv(s, _write(tmp_path / "prices.csv", "security_ref,date,open,high,low,close,volume,value_traded,trades,currency,unit,published_at",
                         ["TSTA,2024-07-23,,,,81.20,,,,EGP,EGP,"], "prices"))
    r = pipeline.run_daily(s, st)
    body = r.report.body
    assert any(f.startswith("MARKET_DATA_STALE") for f in body["coverage"]["flags"])
    card = body["cards"][0]
    assert card["stale"] and card["action"] == "ABSTAIN" and not card["forecasts"]
    assert any("calendar_days" in f for f in card["coverage_flags"])
    s.close()
