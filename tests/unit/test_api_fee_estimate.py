"""T-063: GET /api/v1/engine-settings/fee-estimate. The site shows the engine's figures unaltered (worked examples E1, E3,
E10 in outputs/tasks/T-063/research/WORKED_EXAMPLES.md), keeps the home and research-catalogue lanes apart, and never
mixes FIXTURE rules into a real home."""
from __future__ import annotations

from dataclasses import replace
from datetime import date

import pytest

from egxlab import contracts as C
from egxlab.config import load_settings
from egxlab.db.store import Store

pytest.importorskip("starlette")
pytest.importorskip("httpx")
from starlette.testclient import TestClient  # noqa: E402

from egxlab.api.app import create_app  # noqa: E402

PORT = 8801
ORIGIN = f"http://127.0.0.1:{PORT}"
URL = "/api/v1/engine-settings/fee-estimate"
EVIDENCE = "https://example.invalid/tariff sha256:" + "c" * 64 + " retrieved 2026-11-10T00:00:00Z evidence:t063"
BRK = "market=EGX;broker=thndr;plan=standard;component=brokerage"


def client(tmp_path, mode="demo", rules=(), **overrides):
    st = replace(load_settings(None, home=tmp_path, mode=mode), **overrides)
    if rules:
        with Store.open(st.db_path) as s:
            for r in rules:
                s.put(r)
    return TestClient(create_app(st, port=PORT, token="tok"), base_url=ORIGIN), st


def rule(rid, rt, scope, value, eff, origin=C.Origin.REAL, verified=True):
    return C.MarketRuleVersion(rule_id=rid, rule_type=rt, scope=scope, value=value, effective_from=eff, origin=origin,
                               verification=C.Verification.VERIFIED if verified else C.Verification.UNVERIFIED,
                               primary_source=EVIDENCE if verified else None)


REAL_RULES = [rule("thndr-std", C.RuleType.COMMISSION, BRK, {"level": "order", "rate": "0.001", "fixed": "2"},
                   date(2026, 8, 18)),
              rule("egx-fee", C.RuleType.EXCHANGE_FEE, "market=EGX;instrument=equity;component=EGX",
                   {"rate": "0.0001", "max": "5000"}, date(2023, 9, 25)),
              rule("stamp", C.RuleType.TAX, "market=EGX;instrument=equity", {"rate": "0.0005"}, date(2026, 7, 29)),
              rule("fx-mcdr", C.RuleType.EXCHANGE_FEE, "market=EGX;instrument=equity;component=MCDR",
                   {"level": "order", "rate": "0.0001"}, date(2026, 1, 1), origin=C.Origin.FIXTURE, verified=False)]


def comps(body):
    return {c["component"]: c for c in body["data"]["components"]}


def test_real_home_itemizes_verified_terms_and_keeps_missing_ones_unpriced(tmp_path):
    c, _ = client(tmp_path, mode="real", rules=REAL_RULES)
    r = c.get(URL, params={"broker": "thndr", "plan": "standard", "trade_date": "2026-11-10", "fills": "500@10.00"})
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    cs = comps(r.json())
    assert cs["COMMISSION:brokerage"]["status"] == "VERIFIED" and cs["COMMISSION:brokerage"]["amount"] == "7.00"  # E1
    assert cs["EXCHANGE_FEE:EGX"]["amount"] == "0.50" and cs["TAX"]["amount"] == "2.50"
    # the FIXTURE MCDR row never reaches a real home's estimate: MCDR is MISSING, with no amount
    assert cs["EXCHANGE_FEE:MCDR"]["status"] == "MISSING" and cs["EXCHANGE_FEE:MCDR"]["amount"] is None
    assert all(v["origin"] != "FIXTURE" for x in cs.values() for v in x["versions"])
    assert d["usable_total"] == "10.00" and d["complete"] is False and d["what_if_low"] is None
    assert set(d["unresolved"]) == {"EXCHANGE_FEE:MCDR", "EXCHANGE_FEE:FRA", "EXCHANGE_FEE:IPF"}
    assert {"broker": "thndr", "plan": "standard"} in d["options"]
    assert cs["COMMISSION:brokerage"]["versions"][0]["identity"].startswith("thndr-std@")


def test_partial_fills_show_per_fill_attribution(tmp_path):
    c, _ = client(tmp_path, mode="real", rules=REAL_RULES)
    r = c.get(URL, params={"broker": "thndr", "plan": "standard", "trade_date": "2026-11-10",
                           "fills": "100@10.00,150@10.05,250@9.98"})
    cs = comps(r.json())
    assert cs["COMMISSION:brokerage"]["versions"][0]["per_execution"] == ["3.00", "1.51", "2.49"]   # E3
    assert cs["EXCHANGE_FEE:EGX"]["status"] == "MISSING"        # fee level undeclared for a 3-fill order: never zero


def test_demo_home_labels_fixture_rules(tmp_path):
    c, _ = client(tmp_path, mode="demo", rules=REAL_RULES)
    cs = comps(c.get(URL, params={"broker": "thndr", "plan": "standard", "trade_date": "2026-11-10",
                                  "fills": "500@10.00"}).json())
    assert cs["EXCHANGE_FEE:MCDR"]["status"] == "FIXTURE"
    assert cs["COMMISSION:brokerage"]["status"] == "MISSING"    # REAL rows are not part of a demo home's rule set


def test_catalogue_lane_never_counts_unverified_rows(tmp_path):
    c, _ = client(tmp_path, mode="real")
    r = c.get(URL, params={"source": "catalogue", "broker": "thndr", "plan": "standard", "trade_date": "2026-11-10",
                           "fills": "500@10.00"})
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert d["source"] == "catalogue" and d["usable_total"] == "0.00" and d["complete"] is False
    assert all(x["status"] in ("UNVERIFIED", "CONFLICT", "MISSING") for x in d["components"])
    trader = c.get(URL, params={"source": "catalogue", "broker": "thndr", "plan": "trader", "trade_date": "2026-11-10",
                                "fills": "500@10.00"}).json()
    assert comps(trader)["COMMISSION:brokerage"]["status"] == "CONFLICT"


def test_configured_broker_and_plan_are_the_defaults(tmp_path):
    c, _ = client(tmp_path, mode="real", rules=REAL_RULES, broker="thndr", broker_plan="standard")
    d = c.get(URL, params={"trade_date": "2026-11-10", "fills": "500@10.00"}).json()["data"]
    assert (d["broker"], d["plan"], d["configured_broker"], d["configured_plan"]) == ("thndr", "standard", "thndr", "standard")


@pytest.mark.parametrize("params", [{"fills": "500@10.00"}, {"trade_date": "2026-13-01", "fills": "500@10.00"},
                                    {"trade_date": "2026-11-10", "fills": "abc"}, {"trade_date": "2026-11-10", "fills": "0@10"},
                                    {"trade_date": "2026-11-10", "fills": "500@10", "side": "SHORT"},
                                    {"trade_date": "2026-11-10", "fills": "500@10", "source": "web"},
                                    {"trade_date": "2026-11-10", "fills": "1E30@10"},
                                    {"trade_date": "2026-11-10", "fills": "500@1E9"},
                                    {"trade_date": "2026-11-10", "fills": "500@10.0000001"}])
def test_bad_requests_are_400(tmp_path, params):
    c, _ = client(tmp_path)
    assert c.get(URL, params=params).status_code == 400
