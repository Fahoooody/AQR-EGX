from __future__ import annotations

from decimal import Decimal

from egxlab import contracts as C
from egxlab.db.store import Store
from egxlab.identity import master as M
from egxlab.ingest.coverage import coverage_report
from egxlab.ingest.demo import DEMO_HOLIDAYS, build_demo, sec_id
from egxlab.marketdata import bars_asof, sessions


def dump(store):
    q = lambda sql: [tuple(r) for r in store.conn.execute(sql)]  # noqa: E731
    return {
        "bars": q("SELECT security_id,session,open,high,low,close,volume,value_traded,trades,origin,available_at,version FROM price_bars ORDER BY 1,2,12"),
        "versions": q("SELECT security_id,valid_from,valid_to,ticker,status,payload FROM security_versions ORDER BY 1,2"),
        "aliases": q("SELECT * FROM security_aliases ORDER BY 1,3,4"),
        "docs": q("SELECT kind,id,payload_hash FROM docs ORDER BY 1,2"),
        "obs": q("SELECT observation_id,content_hash,payload FROM observations"),
    }


def test_demo_build_is_deterministic(tmp_path):
    with Store.open(tmp_path / "a.sqlite") as a, Store.open(tmp_path / "b.sqlite") as b, Store.open(tmp_path / "c.sqlite") as c:
        sa, sb, sc = build_demo(a, seed=7), build_demo(b, seed=7), build_demo(c, seed=8)
        assert sa.digest == sb.digest != sc.digest
        assert dump(a) == dump(b)
        assert dump(a)["bars"] != dump(c)["bars"]
        assert build_demo(a, seed=7).digest == sa.digest         # rebuilding into the same store is idempotent
        assert len(dump(a)["bars"]) == len(dump(b)["bars"])


def test_demo_shape(store):
    s = build_demo(store)
    assert s.sessions == 420 and len(s.security_ids) == 8
    # everything labelled; rules FIXTURE with the required caveat
    origins = {r[0] for r in store.conn.execute("SELECT DISTINCT origin FROM price_bars UNION SELECT origin FROM security_versions")}
    assert origins == {"DEMO"}
    rules = store.query(C.MarketRuleVersion)
    assert {r.origin for r in rules} == {C.Origin.FIXTURE} and all("demo assumption, not verified EGX rule" in r.notes for r in rules)
    by = {r.rule_type: r for r in rules}
    assert by[C.RuleType.SETTLEMENT_LAG_SESSIONS].value == {"sessions": 2}
    assert by[C.RuleType.COMMISSION].value == {"rate": "0.0015", "min": "5"}
    assert by[C.RuleType.TICK_SIZE].value["bands"][0][1] == "0.01" and by[C.RuleType.LOT_SIZE].value == {"lot": 1}
    assert by[C.RuleType.MAX_PARTICIPATION].value == {"fraction": "0.10"}
    # calendar: Sun-Thu only, holidays skipped
    cal = sessions(store)
    assert len(cal) == 420 and all(d.weekday() not in (4, 5) for d in cal) and not set(cal) & set(DEMO_HOLIDAYS)
    # names are fake, bilingual
    v = M.versions_for(store, sec_id("FXA"))[0]
    assert v.name_en == "Fixture Alpha Bank" and v.name_ar == "بنك ألفا التجريبي"


def test_demo_corporate_events_in_prices(store):
    s = build_demo(store)
    df = bars_asof(store, None)
    px = df.pivot(index="session", columns="security_id", values="close")
    from datetime import date
    split = date.fromisoformat(s.events["split"])
    i = list(px.index).index(split)
    ratio = px[sec_id("FXE")].iloc[i] / px[sec_id("FXE")].iloc[i - 1]
    assert 0.40 < ratio < 0.62                                   # raw price roughly halves at the ex-date
    sp = store.get(C.CorporateAction, "ca_demo_FXE_split")
    assert sp.share_factor == Decimal(2) and sp.ex_date == split
    dv = store.get(C.CorporateAction, "ca_demo_FXF_div")
    assert dv.cash_per_share == Decimal("0.50") and dv.ex_date == date.fromisoformat(s.events["dividend_ex"])
    assert store.get(C.CorporateAction, "ca_demo_FXD_delist") and store.get(C.CorporateAction, "ca_demo_FXC_rename")
    # delisted name has no bars after delisting; suspension = exactly 5 missing sessions
    assert px[sec_id("FXD")].dropna().index.max() < date.fromisoformat(s.events["delist"])
    cov = {c.security_id: c for c in coverage_report(store, s.first_session, s.last_session)}
    assert cov[sec_id("FXD")].pct == 100.0                       # post-delisting sessions are not "missing"
    assert [g.n_sessions for g in cov[sec_id("FXG")].gaps] == [5] and cov[sec_id("FXG")].n_bars == 415
    assert cov[sec_id("FXH")].zero_volume_days > 100             # illiquid
    assert cov[sec_id("FXA")].pct == 100.0 and cov[sec_id("FXA")].last_bar == s.last_session


def test_demo_bars_are_valid(store):
    from egxlab.marketdata import Bar, validate_bar
    build_demo(store)
    for r in store.conn.execute("SELECT security_id,session,open,high,low,close,volume FROM price_bars"):
        b = Bar(r[0], __import__("datetime").date.fromisoformat(r[1]), *(Decimal(x) for x in r[2:]))
        assert not validate_bar(b)
