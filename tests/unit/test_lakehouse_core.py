"""Lakehouse core (T-143 Phase 1): synthetic data only."""
import os
from datetime import date, datetime, timezone
from decimal import Decimal

import pandas as pd
import pytest

from egxlab.config import ROOT
from egxlab.lakehouse import store
from egxlab.lakehouse.sources.actions import reconcile_actions
from egxlab.lakehouse import (ConsensusRule, Lakehouse, actions_asof, bars_asof, consensus, macro_asof,
                              return_views, total_returns)

UTC = timezone.utc
T0 = datetime(2026, 1, 1, tzinfo=UTC)
RULE = ConsensusRule()


def bar(src="S1", day=date(2026, 3, 1), close="10", av=datetime(2026, 3, 1, 16, tzinfo=UTC), isin="EGX1",
        o=None, h=None, l=None, vol=100):
    c = Decimal(close)
    return {"source_id": src, "isin": isin, "ticker": "T", "trade_date": day, "open": o or c, "high": h or c,
            "low": l or c, "close": c, "volume": vol, "value": None, "currency": "EGP", "price_basis": "RAW", "source_flags": None, "available_at": av, "observed_at": None}


def put(lake, table, rows, src="S1", rec=T0):
    return lake.append(table, pd.DataFrame(rows), source_id=src, source_path="p", source_sha256="x", recorded_at=rec)


@pytest.fixture
def lake(tmp_path):
    return Lakehouse.create(tmp_path / "lake")


def test_append_idempotent_and_never_rewritten(lake):
    r1 = put(lake, "bars_raw", [bar()])
    f = lake.home / "batches" / "bars_raw" / f"{r1.batch_id}.parquet"
    m = os.stat(f).st_mtime_ns
    r2 = put(lake, "bars_raw", [bar()], rec=datetime(2026, 2, 2, tzinfo=UTC))
    assert (r1.batch_id, r1.created, r2.created) == (r2.batch_id, True, False)
    assert os.stat(f).st_mtime_ns == m and len(list(f.parent.glob("*.parquet"))) == 1
    r3 = put(lake, "bars_raw", [bar(close="11")])
    assert r3.batch_id != r1.batch_id and len(list(f.parent.glob("*.parquet"))) == 2
    assert not list(lake.home.rglob("*.tmp"))  # temp files are replaced, never left behind
    assert (lake.home / "manifests" / f"{r1.batch_id}.json").exists()


def test_refusals(lake, tmp_path):
    with pytest.raises(ValueError, match="columns"):
        put(lake, "bars_raw", [{**bar(), "extra": 1}])
    with pytest.raises(ValueError, match="columns"):
        put(lake, "bars_raw", [{k: v for k, v in bar().items() if k != "close"}])
    with pytest.raises(ValueError, match="timezone"):
        put(lake, "bars_raw", [bar(av=datetime(2026, 3, 1, 16))])
    with pytest.raises(ValueError, match="timezone"):
        put(lake, "bars_raw", [bar()], rec=datetime(2026, 1, 1))
    for bad in (ROOT / "x", tmp_path / store._PROTECTED_PART / "x", store._PROTECTED[1] / "lake"):
        with pytest.raises(ValueError):
            Lakehouse.create(bad)


def test_determinism_under_shuffle(tmp_path):
    rows = [bar(day=date(2026, 3, d), close=str(10 + d)) for d in range(1, 6)]
    a = put(Lakehouse.create(tmp_path / "a"), "bars_raw", rows)
    lb = Lakehouse.create(tmp_path / "b")
    b = put(lb, "bars_raw", rows[::-1])
    assert a.batch_id == b.batch_id and a.batch_sha256 != ""
    con = Lakehouse(tmp_path / "a").connect()
    con2 = lb.connect()
    q = "SELECT row_sha256 FROM bars_raw ORDER BY row_sha256"
    assert con.execute(q).fetchall() == con2.execute(q).fetchall()


def test_bars_asof_hides_future_revision(lake):
    put(lake, "bars_raw", [bar(close="10", av=datetime(2026, 3, 1, 16, tzinfo=UTC))])
    put(lake, "bars_raw", [bar(close="12", av=datetime(2026, 3, 5, tzinfo=UTC))], rec=datetime(2026, 3, 5, tzinfo=UTC))
    con = lake.connect()
    assert bars_asof(con, datetime(2026, 2, 1, tzinfo=UTC)).empty
    assert bars_asof(con, datetime(2026, 3, 4, tzinfo=UTC))["close"].iloc[0] == Decimal("10")
    assert bars_asof(con, datetime(2026, 3, 5, tzinfo=UTC))["close"].iloc[0] == Decimal("12")
    with pytest.raises(ValueError):
        bars_asof(con, datetime(2026, 3, 5))
    assert macro_asof(con, T0).empty and actions_asof(con, T0).empty  # empty typed views, no batches yet


def cons(*bars):
    return consensus(pd.DataFrame(list(bars)), RULE).iloc[0]


def test_consensus_tiers():
    a = cons(bar("S1", close="10"), bar("S2", close="10.01"), bar("S3", close="10.02"))
    assert (a.tier, a.agreeing_sources, a.close) == ("A", "S1,S2,S3", 10.01)
    b = cons(bar("S1", close="10"), bar("S2", close="10.01"), bar("S3", close="12"))
    assert (b.tier, b.agreeing_sources, b.outlier_sources, b["flags"]) == ("B", "S1,S2", "S3", "OUTLIER:S3")
    c = cons(bar("S1"))
    assert (c.tier, c.close) == ("C", 10.0)
    d = cons(bar("S1", close="10"), bar("S2", close="12"))
    assert d.tier == "D" and pd.isna(d.close) and "NO_CONSENSUS" in d["flags"]
    x = cons(bar("S1", o=Decimal("10"), h=Decimal("9"), l=Decimal("8")))
    assert x.tier == "X" and pd.isna(x.close) and x["flags"] == "OHLC_INVALID:S1"
    cx = cons(bar("S1"), bar("S2", close="0.5", l=Decimal("1"), h=Decimal("1"), o=Decimal("1")))  # close below low
    assert cx.tier == "C" and cx["flags"] == "OHLC_INVALID:S2"


def test_consensus_tolerance_boundary():
    edge = ConsensusRule(rel_tol=0.25)  # closes 3 and 5: deviation from median 4 is exactly 0.25
    on = consensus(pd.DataFrame([bar("S1", close="3"), bar("S2", close="5")]), edge).iloc[0]
    off = consensus(pd.DataFrame([bar("S1", close="3"), bar("S2", close="5.000001")]), edge).iloc[0]
    assert (on.tier, off.tier) == ("B", "D")


def test_tiers_vectorized_covers_all_cases():
    from egxlab.lakehouse.build import _tiers

    rows = [
        # Single-source valid CLOSE_ONLY
        bar("EGX_OFFICIAL", date(2026, 3, 1), close="10", isin="E1") | {"open": None, "high": None, "low": None},
        # Single-source invalid + open outside range
        bar("S1", date(2026, 3, 2), close="10", isin="E1", o=Decimal("15"), h=Decimal("11"), l=Decimal("9")),
        bar("S1", date(2026, 3, 3), close="0", isin="E1"),
        # 2-source fast-path agree vs disagree with authority
        bar("EGX_OFFICIAL", date(2026, 3, 4), close="10", isin="E1"),
        bar("S2", date(2026, 3, 4), close="10.02", isin="E1"),
        bar("EGX_OFFICIAL", date(2026, 3, 5), close="10", isin="E1"),
        bar("S2", date(2026, 3, 5), close="14", isin="E1"),
        # 3-source Tier A vs 4-source ambiguous agreement
        bar("S1", date(2026, 3, 6), close="20", isin="E2"),
        bar("S2", date(2026, 3, 6), close="20.02", isin="E2"),
        bar("S3", date(2026, 3, 6), close="20.04", isin="E2"),
        bar("S1", date(2026, 3, 7), close="10", isin="E2"),
        bar("S2", date(2026, 3, 7), close="10", isin="E2"),
        bar("S3", date(2026, 3, 7), close="20", isin="E2"),
        bar("S4", date(2026, 3, 7), close="20", isin="E2"),
    ]
    out = _tiers(pd.DataFrame(rows), RULE).set_index(["isin", "trade_date"])
    assert (out.loc[("E1", date(2026, 3, 1)), "tier"], out.loc[("E1", date(2026, 3, 1)), "flags"]) == ("C", "CLOSE_ONLY")
    assert "OPEN_OUTSIDE_RANGE:S1" in out.loc[("E1", date(2026, 3, 2)), "flags"]
    assert out.loc[("E1", date(2026, 3, 3)), "tier"] == "X"
    assert (out.loc[("E1", date(2026, 3, 4)), "tier"], out.loc[("E1", date(2026, 3, 4)), "agreeing_sources"]) == ("B", "EGX_OFFICIAL,S2")
    assert "AUTHORITY_OVER_DISAGREEMENT" in out.loc[("E1", date(2026, 3, 5)), "flags"]
    assert out.loc[("E2", date(2026, 3, 6)), "tier"] == "A"
    assert "AMBIGUOUS_AGREEMENT" in out.loc[("E2", date(2026, 3, 7)), "flags"]


def cdf(closes, tiers=None, start=date(2026, 3, 1), flags=None):
    return pd.DataFrame([{"isin": "EGX1", "trade_date": date(2026, 3, start.day + i), "close": c,
                          "tier": (tiers or "A" * len(closes))[i], "flags": (flags or [""] * len(closes))[i]}
                         for i, c in enumerate(closes)])


def rec(rows):
    """total_returns takes reconciled actions."""
    return reconcile_actions(pd.DataFrame(rows, columns=["source_id", "isin", "ex_date", "kind", "split_factor", "cash_amount", "currency"]))


NOACT = rec([])


def act(kind, d, split=None, cash=None, src="S1"):
    return {"source_id": src, "isin": "EGX1", "ex_date": d, "kind": kind,
            "split_factor": None if split is None else Decimal(split), "cash_amount": None if cash is None else Decimal(cash), "currency": "EGP"}


def test_returns():
    r = total_returns(cdf([10.0, 11.0]), NOACT)
    assert len(r) == 1 and r["ret"].iloc[0] == pytest.approx(0.1) and r["gap_days"].iloc[0] == 1
    assert total_returns(cdf([10.0]), NOACT).empty  # first bar has no return
    split = rec([act("SPLIT", date(2026, 3, 2), split="2")])
    assert total_returns(cdf([10.0, 5.0]), split)["ret"].iloc[0] == pytest.approx(0.0)
    div = rec([act("DIVIDEND", date(2026, 3, 2), cash="0.5")])
    assert total_returns(cdf([10.0, 10.0]), div)["ret"].iloc[0] == pytest.approx(0.05)
    dup = rec([act("DIVIDEND", date(2026, 3, 2), cash="0.5"), act("DIVIDEND", date(2026, 3, 2), cash="0.5", src="S2")])
    assert total_returns(cdf([10.0, 10.0]), dup)["ret"].iloc[0] == pytest.approx(0.05)  # not double counted
    sp = total_returns(cdf([10.0, 99.0, 12.0], tiers="ADA"), NOACT)
    assert len(sp) == 1 and sp["ret"].iloc[0] == pytest.approx(0.2) and sp["flags"].iloc[0] == "SPANS_EXCLUDED_BAR"
    assert sp["gap_days"].iloc[0] == 2


def macro(series, pairs, av=T0):
    return [{"source_id": "M", "series_id": series, "period_date": d, "value": Decimal(v), "unit": "u",
             "available_at": av} for d, v in pairs]


KW = dict(tbill_series="TB", cpi_series="CPI", fx_series="FX")


def test_numeraires():
    r = total_returns(cdf([100.0, 110.0]), NOACT)  # session 2026-03-02, prev 2026-03-01 (Ramadan close 13:30 Cairo = 11:30 UTC), gap 1, ret 0.1
    after_prev_close = datetime(2026, 3, 1, 13, tzinfo=UTC)
    m = pd.DataFrame(
        macro("TB", [(date(2026, 2, 1), "0.365")])
        + macro("TB", [(date(2026, 3, 1), "0.9")], av=after_prev_close)  # published after prev close: ignored
        + macro("CPI", [(date(2026, 2, 1), "100"), (date(2026, 3, 1), "101")])
        + macro("FX", [(date(2026, 3, 1), "50"), (date(2026, 3, 2), "55")]))
    v = return_views(r, m, **KW).iloc[0]
    assert v.ret_nominal == pytest.approx(0.1)
    assert v.rf == pytest.approx(0.365 / 365) and v.ret_excess == pytest.approx(0.1 - 0.001)
    # CPI(d) = 100 * 1.01 ** ((d - Feb 15) / 28), hand-computed ratio over one day
    assert v.ret_real == pytest.approx(1.1 * 1.01 ** (-1 / 28) - 1)
    assert v.ret_usd == pytest.approx(1.1 * 50 / 55 - 1) and v["flags"] == ""
    n = return_views(r, m.iloc[0:0], **KW).iloc[0]
    assert pd.isna(n.rf) and pd.isna(n.ret_excess) and pd.isna(n.ret_real) and pd.isna(n.ret_usd)
    assert n["flags"] == "NO_RF,NO_CPI,NO_FX"
    only_late = pd.DataFrame(macro("TB", [(date(2026, 3, 2), "0.3")], av=after_prev_close))
    assert pd.isna(return_views(r, only_late, **KW).iloc[0].rf)
    # 12:00 UTC is after Ramadan 11:30 UTC close, so it must NOT leak as prior-close rf
    post_ramadan = pd.DataFrame(macro("TB", [(date(2026, 3, 1), "0.9")], av=datetime(2026, 3, 1, 12, tzinfo=UTC)))
    assert pd.isna(return_views(r, post_ramadan, **KW).iloc[0].rf)
    later = pd.DataFrame(macro("TB", [(date(2026, 2, 1), "0.365"), (date(2026, 3, 1), "0.9")],
                               av=datetime(2026, 3, 1, 11, tzinfo=UTC)))  # published before Ramadan 11:30 UTC close: latest period wins
    assert return_views(r, later, **KW).iloc[0].rf == pytest.approx(0.9 / 365)
    r64 = r.assign(prev_date=pd.to_datetime(r["prev_date"]), trade_date=pd.to_datetime(r["trade_date"]))  # datetime64 dates
    assert return_views(r64, later, **KW).iloc[0].rf == pytest.approx(0.9 / 365)


def test_close_only_official_bars_take_part_in_consensus():
    # The official EGX feed reports close and volume only: those bars must agree with a full-OHLC vendor, not be X.
    from egxlab.lakehouse.consensus import ConsensusRule, consensus
    t = pd.Timestamp("2026-11-30")
    rows = pd.DataFrame([
        {"source_id": "EGX_OFFICIAL", "isin": "EG1", "trade_date": t, "open": None, "high": None, "low": None, "close": 10.0, "volume": 100},
        {"source_id": "YAHOO_CHART", "isin": "EG1", "trade_date": t, "open": 9.8, "high": 10.2, "low": 9.7, "close": 10.02, "volume": 90},
        {"source_id": "EODHD", "isin": "EG1", "trade_date": t, "open": 11.0, "high": 10.2, "low": 9.7, "close": 10.01, "volume": 95},
        {"source_id": "EGX_OFFICIAL", "isin": "EG2", "trade_date": t, "open": None, "high": None, "low": None, "close": 5.0, "volume": 1},
        {"source_id": "YAHOO_CHART", "isin": "EG3", "trade_date": t, "open": 5.0, "high": 5.1, "low": 4.9, "close": 6.0, "volume": 1},
    ])
    out = consensus(rows, ConsensusRule()).set_index("isin")
    assert out.loc["EG1", "tier"] == "A" and abs(out.loc["EG1", "close"] - 10.01) < 1e-9
    assert "OPEN_OUTSIDE_RANGE:EODHD" in out.loc["EG1", "flags"]
    assert out.loc["EG2", "tier"] == "C" and "CLOSE_ONLY" in out.loc["EG2", "flags"]
    assert out.loc["EG3", "tier"] == "X"  # close outside the source's own high/low


def test_numeraire_cpi_no_extrapolation_and_stale_fx():
    r = total_returns(cdf([100.0, 110.0]), NOACT)  # prev 2026-03-01, trade 2026-03-02
    edge = pd.DataFrame(macro("CPI", [(date(2026, 3, 1), "100"), (date(2026, 4, 1), "101")]))  # first point Mar 15
    assert pd.isna(return_views(r, edge, **KW).iloc[0].ret_real)  # dates before the first point
    assert "NO_CPI" in return_views(r, edge, **KW).iloc[0]["flags"]
    past = pd.DataFrame(macro("CPI", [(date(2026, 1, 1), "100"), (date(2026, 2, 1), "101")]))  # last point Feb 15
    assert pd.isna(return_views(r, past, **KW).iloc[0].ret_real)
    fresh = pd.DataFrame(macro("FX", [(date(2026, 2, 22), "50"), (date(2026, 3, 2), "55")]))  # prev FX 7 days old: ok
    assert return_views(r, fresh, **KW).iloc[0].ret_usd == pytest.approx(1.1 * 50 / 55 - 1)
    stale = pd.DataFrame(macro("FX", [(date(2026, 2, 21), "50"), (date(2026, 3, 2), "55")]))  # 8 days old: stale
    s = return_views(r, stale, **KW).iloc[0]
    assert pd.isna(s.ret_usd) and "NO_FX" in s["flags"]


def test_rf_stale_is_flagged_then_withheld():
    r = total_returns(cdf([100.0, 110.0]), NOACT)  # prev 2026-03-01
    fresh = pd.DataFrame(macro("TB", [(date(2025, 12, 1), "0.365")]))  # 90 days old (a lagged monthly figure): normal
    assert "RF_STALE" not in return_views(r, fresh, **KW).iloc[0]["flags"]
    stale = pd.DataFrame(macro("TB", [(date(2025, 11, 1), "0.365")]))  # 120 days: kept, flagged (RF_STALE_DAYS 92)
    v = return_views(r, stale, **KW).iloc[0]
    assert v.rf == pytest.approx(0.001) and "RF_STALE" in v["flags"]
    edge = pd.DataFrame(macro("TB", [(date(2025, 9, 1), "0.365")]))  # 181 days: still carried (RF_MAX_AGE_DAYS 184)
    assert return_views(r, edge, **KW).iloc[0].rf == pytest.approx(0.001)
    gone = pd.DataFrame(macro("TB", [(date(2025, 8, 1), "0.365")]))  # 212 days: withheld
    g = return_views(r, gone, **KW).iloc[0]
    assert pd.isna(g.rf) and "NO_RF" in g["flags"] and "RF_STALE" not in g["flags"]


def test_official_bar_wins_a_disagreement_and_vendors_alone_stay_d():
    from egxlab.lakehouse.consensus import ConsensusRule, consensus
    t = pd.Timestamp("2026-06-01")
    rows = pd.DataFrame([
        {"source_id": "EGX_OFFICIAL", "isin": "EG1", "trade_date": t, "open": None, "high": None, "low": None, "close": 746.9, "volume": 1},
        {"source_id": "YAHOO_CHART", "isin": "EG1", "trade_date": t, "open": 71.05, "high": 71.05, "low": 71.05, "close": 71.05, "volume": 0},
        {"source_id": "EODHD", "isin": "EG2", "trade_date": t, "open": 10, "high": 10, "low": 10, "close": 10, "volume": 1},
        {"source_id": "YAHOO_CHART", "isin": "EG2", "trade_date": t, "open": 15, "high": 15, "low": 15, "close": 15, "volume": 1},
    ])
    out = consensus(rows, ConsensusRule()).set_index("isin")
    assert out.loc["EG1", "tier"] == "C" and out.loc["EG1", "close"] == pytest.approx(746.9)
    assert "AUTHORITY_OVER_DISAGREEMENT" in out.loc["EG1", "flags"] and "OUTLIER:YAHOO_CHART" in out.loc["EG1", "flags"]
    assert out.loc["EG2", "tier"] == "D" and pd.isna(out.loc["EG2", "close"])


def test_excluded_batch_is_withdrawn_from_reads_but_kept_on_disk(lake):
    good = put(lake, "bars_raw", [bar(close="10")])
    bad = put(lake, "bars_raw", [bar(close="99", day=date(2026, 3, 2))])
    lake.exclude_batch(bad.batch_id, reason="wrong extraction", by="test", excluded_at=T0)
    lake.exclude_batch(bad.batch_id, reason="again", by="test", excluded_at=T0)  # idempotent
    rows = lake.connect().execute("select close from bars_raw").df()
    assert rows["close"].astype(float).tolist() == [10.0]
    assert (lake.home / "batches" / "bars_raw" / f"{bad.batch_id}.parquet").exists()
    assert list(lake.excluded_batches()) == [bad.batch_id] and good.batch_id != bad.batch_id
    with pytest.raises(ValueError):
        lake.exclude_batch("nope", reason="x", by="t", excluded_at=T0)


def test_tie_between_disjoint_agreeing_pairs_is_ambiguous_not_arbitrary():  # F6
    two = pd.DataFrame([bar("S1", close="10"), bar("S2", close="10.01"), bar("S3", close="20"), bar("S4", close="20.01")])
    t = consensus(two, RULE).iloc[0]
    assert t.tier == "D" and pd.isna(t.close) and "AMBIGUOUS_AGREEMENT" in t["flags"] and t.rule_version == "consensus/3"
    two.loc[0, "source_id"] = "EGX_OFFICIAL"  # the official-wins rule applies as for any D
    w = consensus(two, RULE).iloc[0]
    assert w.tier == "C" and w.close == 10 and "AUTHORITY_OVER_DISAGREEMENT" in w["flags"] and "AMBIGUOUS_AGREEMENT" in w["flags"]
    clear = cons(bar("S1", close="10"), bar("S2", close="10.01"), bar("S3", close="20"), bar("S4", close="20.5"))
    assert clear.tier == "B" and clear.agreeing_sources == "S1,S2"  # one tightest set: unchanged


def test_returns_carry_bar_flags_of_both_bars():  # F7
    r = total_returns(cdf([10.0, 10.0, 10.0], flags=["CLOSE_ONLY", "AUTHORITY_OVER_DISAGREEMENT", "OUTLIER:S2"]), NOACT)
    assert r["bar_flags_prev"].tolist() == ["CLOSE_ONLY", "AUTHORITY_OVER_DISAGREEMENT"]
    assert r["bar_flags_t"].tolist() == ["AUTHORITY_OVER_DISAGREEMENT", "OUTLIER:S2"]


def test_actions_in_one_gap_apply_in_date_order():  # F8
    # prev close 10 on Mar 1, next bar Mar 4 (gap): split 2:1 on Mar 2, then 0.5 per post-split share on Mar 3, close 5
    g = pd.DataFrame([{"isin": "EGX1", "trade_date": date(2026, 3, d), "close": c, "tier": "A", "flags": ""} for d, c in ((1, 10.0), (4, 5.0))])
    # cash = D per post-action share x shares held after the actions up to its own ex-date (cash is not reinvested)
    sd = rec([act("SPLIT", date(2026, 3, 2), split="2"), act("DIVIDEND", date(2026, 3, 3), cash="0.5")])
    assert total_returns(g, sd)["ret"].iloc[0] == pytest.approx((5 * 2 + 0.5 * 2) / 10 - 1)  # dividend after the split: 2 shares
    ds = rec([act("DIVIDEND", date(2026, 3, 2), cash="0.5"), act("SPLIT", date(2026, 3, 3), split="2")])
    assert total_returns(g, ds)["ret"].iloc[0] == pytest.approx((5 * 2 + 0.5) / 10 - 1)  # dividend before the split: 1 share
    both = rec([act("DIVIDEND", date(2026, 3, 2), cash="0.5"), act("SPLIT", date(2026, 3, 2), split="2")])
    assert total_returns(g, both)["ret"].iloc[0] == pytest.approx((5 * 2 + 0.5 * 2) / 10 - 1)  # same date: split first (unchanged)


def test_action_currency_and_quarantine_flags():  # F8
    usd = rec([{**act("DIVIDEND", date(2026, 3, 2), cash="0.5"), "currency": "USD"}])
    r = total_returns(cdf([10.0, 10.0]), usd).iloc[0]
    assert r["ret"] == 0 and r["dividend"] == 0 and "ACTION_CURRENCY_MISMATCH" in r["flags"]
    q = rec([act("DIVIDEND", date(2026, 3, 2), cash="0.5")]).assign(vendor_flags="YAHOO_EVENTS:record_status=QUARANTINED")
    r = total_returns(cdf([10.0, 10.0]), q).iloc[0]
    assert r["ret"] == pytest.approx(0.05) and "ACTION_QUARANTINED_SOURCE" in r["flags"] and "ACTION_SINGLE_SOURCE:DIVIDEND" in r["flags"]
