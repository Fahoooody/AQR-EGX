"""Price-time-priority limit order book (``quant.orderbook``): the matching core's price-then-time priority, multi-level
walking, partial fills that keep their queue position, the cancel / expiry / duplicate-id / non-monotonic-time / tick /
lot refusal rules, exact integer share conservation on a long seeded run, byte-level determinism, and one four-event
book worked out by hand and asserted fill by fill."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from egxlab.quant import orderbook as OB
from egxlab.quant.experiments import QuantHome
from egxlab.quant.panel import ResearchPanel, synthetic_panel
from egxlab.quant.workbench import ENGINES, load_engines, run_experiment, validate_params


def _p(**kw):
    return validate_params(OB.SPEC, kw)


def _book(tick: float = 0.01, lot: int = 1) -> OB.OrderBook:
    return OB.OrderBook(tick=tick, lot=lot)


# ----------------------------------------------------------------------------------------- 1. FIFO at one price
def test_fifo_at_one_price_fills_the_earliest_arrival_first():
    b = _book()
    b.submit(order_id="b1", side="BUY", quantity=10, price=99.00, time=1)
    b.submit(order_id="b2", side="BUY", quantity=20, price=99.00, time=2)
    r = b.submit(order_id="s1", side="SELL", quantity=10, time=3, kind="MARKET")
    assert [f.passive_order_id for f in r["fills"]] == ["b1"]
    assert r["fills"][0].price_ticks == 9900 and r["fills"][0].quantity_lots == 10
    assert b.orders["b1"].status == "FILLED" and b.orders["b1"].remaining_lots == 0
    assert b.orders["b2"].status == "RESTING" and b.orders["b2"].remaining_lots == 20
    r2 = b.submit(order_id="s2", side="SELL", quantity=20, time=4, kind="MARKET")
    assert [(f.passive_order_id, f.quantity_lots) for f in r2["fills"]] == [("b2", 20)]
    assert b.bids == {}


# ------------------------------------------------------------------------------- 2. price priority beats arrival
def test_price_priority_beats_arrival_time():
    b = _book()
    b.submit(order_id="early_worse", side="BUY", quantity=10, price=98.00, time=1)
    b.submit(order_id="late_better", side="BUY", quantity=10, price=99.00, time=2)
    r = b.submit(order_id="s1", side="SELL", quantity=10, time=3, kind="MARKET")
    assert [f.passive_order_id for f in r["fills"]] == ["late_better"]
    assert r["fills"][0].price_ticks == 9900
    assert b.orders["early_worse"].status == "RESTING" and b.orders["early_worse"].remaining_lots == 10


# --------------------------------------------------------------------------------------------- 3. multi-level walk
def _three_level_asks() -> OB.OrderBook:
    b = _book()
    b.submit(order_id="a1", side="SELL", quantity=5, price=100.01, time=1)
    b.submit(order_id="a2", side="SELL", quantity=7, price=100.02, time=2)
    b.submit(order_id="a3", side="SELL", quantity=9, price=100.03, time=3)
    return b


def test_a_market_order_walks_three_levels_and_its_residual_never_rests():
    b = _three_level_asks()
    r = b.submit(order_id="m1", side="BUY", quantity=30, time=4, kind="MARKET")
    assert [(f.price_ticks, f.quantity_lots) for f in r["fills"]] == [(10001, 5), (10002, 7), (10003, 9)]
    assert r["levels_walked"] == 3
    assert r["filled_lots"] == 21 and r["remaining_lots"] == 9 and r["status"] == "UNFILLED"
    assert b.bids == {}                                     # a market remainder must not rest
    assert b.asks == {} and b.total_unfilled_market_lots == 9
    assert b.depth(3) == {"bids": [], "asks": []}


def test_a_limit_order_walks_levels_until_its_price_is_no_longer_met_and_then_rests_the_rest():
    b = _three_level_asks()
    r = b.submit(order_id="l1", side="BUY", quantity=20, price=100.02, time=4)
    assert [(f.price_ticks, f.quantity_lots) for f in r["fills"]] == [(10001, 5), (10002, 7)]
    assert r["levels_walked"] == 2 and r["status"] == "RESTING" and r["remaining_lots"] == 8
    assert b.depth(3) == {"bids": [(10002, 8)], "asks": [(10003, 9)]}


def test_max_levels_walked_caps_an_aggressive_order():
    b = _three_level_asks()
    r = b.submit(order_id="m2", side="BUY", quantity=30, time=4, kind="MARKET", max_levels=2)
    assert [(f.price_ticks, f.quantity_lots) for f in r["fills"]] == [(10001, 5), (10002, 7)]
    assert r["levels_walked"] == 2 and r["remaining_lots"] == 18
    assert b.depth(3)["asks"] == [(10003, 9)]


# ------------------------------------------------------------------------------------------------- 4. partial fill
def test_a_partial_fill_keeps_its_remaining_size_and_its_time_priority():
    b = _book()
    b.submit(order_id="b1", side="BUY", quantity=20, price=99.00, time=1)
    b.submit(order_id="b2", side="BUY", quantity=10, price=99.00, time=2)
    b.submit(order_id="s1", side="SELL", quantity=15, time=3, kind="MARKET")
    assert b.orders["b1"].remaining_lots == 5 and b.orders["b1"].status == "RESTING"
    assert b.orders["b1"].filled_lots == 15
    r = b.submit(order_id="s2", side="SELL", quantity=10, time=4, kind="MARKET")
    assert [(f.passive_order_id, f.quantity_lots) for f in r["fills"]] == [("b1", 5), ("b2", 5)]
    assert b.orders["b1"].status == "FILLED" and b.orders["b2"].remaining_lots == 5


# ------------------------------------------------------------------------------------------------------ 5. cancel
def test_cancel_removes_the_order_and_it_never_fills_afterwards():
    b = _book()
    b.submit(order_id="b1", side="BUY", quantity=10, price=99.00, time=5)
    out = b.cancel("b1", time=6)
    assert out == {"order_id": "b1", "status": "CANCELLED", "lots": 10}
    assert b.orders["b1"].status == "CANCELLED" and b.bids == {}
    r = b.submit(order_id="s1", side="SELL", quantity=10, time=7, kind="MARKET")
    assert r["fills"] == [] and r["status"] == "UNFILLED"
    assert b.total_cancelled_explicit == 10 and b.fills == []


def test_cancelling_an_unknown_id_and_a_cancel_before_the_order_exists_are_refused():
    b = _book()
    with pytest.raises(ValueError, match="unknown order id"):
        b.cancel("nope", time=1)
    b.submit(order_id="b1", side="BUY", quantity=10, price=99.00, time=10)
    with pytest.raises(ValueError, match="precedes"):
        b.cancel("b1", time=9)
    assert b.orders["b1"].status == "RESTING" and b.total_cancelled_explicit == 0


def test_cancelling_an_order_that_is_not_resting_is_refused():
    b = _book()
    b.submit(order_id="b1", side="BUY", quantity=10, price=99.00, time=1)
    b.submit(order_id="s1", side="SELL", quantity=10, time=2, kind="MARKET")
    with pytest.raises(ValueError, match="not resting"):
        b.cancel("b1", time=3)


# ------------------------------------------------------------------------------------ 6. refusals: id/time/tick/lot
def test_duplicate_ids_are_refused():
    b = _book()
    b.submit(order_id="b1", side="BUY", quantity=10, price=99.00, time=1)
    with pytest.raises(ValueError, match="duplicate order id"):
        b.submit(order_id="b1", side="BUY", quantity=10, price=98.00, time=2)


def test_a_non_monotonic_event_time_is_refused():
    b = _book()
    b.submit(order_id="b1", side="BUY", quantity=10, price=99.00, time=10)
    with pytest.raises(ValueError, match="earlier than the last processed event"):
        b.submit(order_id="b2", side="BUY", quantity=10, price=99.00, time=9)
    assert "b2" not in b.orders and b.total_submitted == 10
    b.submit(order_id="b2", side="BUY", quantity=10, price=99.00, time=10)      # equal time is allowed


def test_a_price_off_the_tick_grid_and_a_quantity_off_the_lot_grid_are_refused():
    b = _book(tick=0.01, lot=10)
    with pytest.raises(ValueError, match="not a whole multiple of the tick"):
        b.submit(order_id="x", side="BUY", quantity=100, price=100.005, time=1)
    with pytest.raises(ValueError, match="not a whole multiple of the lot"):
        b.submit(order_id="y", side="BUY", quantity=15, price=100.00, time=2)
    with pytest.raises(ValueError, match="quantity must be positive"):
        b.submit(order_id="z", side="BUY", quantity=0, price=100.00, time=3)
    assert b.orders == {} and b.total_submitted == 0
    assert OB.to_ticks(100.01, 0.01) == 10001 and OB.to_lots(100, 10) == 10


def test_a_limit_order_needs_one_price_and_a_market_order_needs_none():
    b = _book()
    with pytest.raises(ValueError, match="exactly one of price"):
        b.submit(order_id="x", side="BUY", quantity=10, time=1)
    with pytest.raises(ValueError, match="exactly one of price"):
        b.submit(order_id="y", side="BUY", quantity=10, price=99.00, price_ticks=9900, time=1)
    with pytest.raises(ValueError, match="carries no price"):
        b.submit(order_id="z", side="BUY", quantity=10, price=99.00, time=1, kind="MARKET")
    with pytest.raises(ValueError, match="cannot carry an expiry"):
        b.submit(order_id="w", side="BUY", quantity=10, time=1, kind="MARKET", expiry=5)


# ------------------------------------------------------------------------------------------------------ 7. expiry
def test_expiry_removes_and_reports_an_order_instead_of_filling_it():
    b = _book()
    b.submit(order_id="b1", side="BUY", quantity=10, price=99.00, time=0, expiry=100)
    r = b.submit(order_id="s1", side="SELL", quantity=10, time=99, kind="MARKET")
    assert len(r["fills"]) == 1 and b.orders["b1"].status == "FILLED"      # live strictly before the expiry

    b2 = _book()
    b2.submit(order_id="b1", side="BUY", quantity=10, price=99.00, time=0, expiry=100)
    r2 = b2.submit(order_id="s1", side="SELL", quantity=10, time=100, kind="MARKET")
    assert r2["fills"] == [] and r2["status"] == "UNFILLED"                # expired before this event was matched
    assert b2.orders["b1"].status == "EXPIRED" and b2.total_expired == 10
    assert b2.expired == [{"order_id": "b1", "time": 100, "lots": 10}]
    assert b2.bids == {}


def test_an_expiry_that_is_not_after_the_arrival_time_is_refused():
    b = _book()
    with pytest.raises(ValueError, match="never be live"):
        b.submit(order_id="b1", side="BUY", quantity=10, price=99.00, time=10, expiry=10)


# ------------------------------------------------------------------------------------------------ 8. conservation
def test_conservation_holds_exactly_on_a_long_seeded_run():
    panel = synthetic_panel(seed=11, n_assets=2, n_sessions=250)
    out = OB.simulate(panel, _p(n_events=2000, arrival_rate=6.0, market_order_share=0.4, cancel_prob=0.25,
                                expiry_sessions=1), 5)
    b = out["book"]
    c = b.conservation()
    assert c["conservation_ok"]
    assert c["total_submitted"] == (c["total_filled"] + c["total_cancelled"] + c["total_expired"] + c["total_resting"])
    assert c["total_cancelled"] == c["total_cancelled_explicit"] + c["total_unfilled_market_lots"]
    assert c["filled_buy_lots"] == c["filled_sell_lots"] > 0
    assert c["total_filled"] == 2 * sum(f.quantity_lots for f in b.fills)
    assert c["total_resting"] == b.total_resting == sum(
        o.remaining_lots for book in (b.bids, b.asks) for lvl in book.values() for o in lvl)
    # each order's filled lots are exactly the fills it appears in, on either side of the trade
    per: dict[str, int] = {}
    for f in b.fills:
        per[f.aggressor_order_id] = per.get(f.aggressor_order_id, 0) + f.quantity_lots
        per[f.passive_order_id] = per.get(f.passive_order_id, 0) + f.quantity_lots
    assert all(per.get(o.order_id, 0) == o.filled_lots for o in b.orders.values())
    # and the stream exercised every path
    assert c["total_expired"] > 0 and c["total_unfilled_market_lots"] > 0 and c["total_cancelled_explicit"] > 0


def test_the_run_refuses_and_records_the_events_it_cannot_honour():
    # T-041 (director-authorised replacement, T-034 Review row 2 finding B): the refusals used to come from the generator
    # cancelling orders that had just expired (DEFECT-1, repaired). The source is now genuinely invalid events: with a
    # price of 3 ticks, passive buys are priced at or below zero ticks, which the book refuses as non-positive prices.
    panel = synthetic_panel(seed=3, n_assets=1, n_sessions=120)
    res = OB.run(panel, _p(n_events=400, arrival_rate=6.0, cancel_prob=0.5, expiry_sessions=1, initial_price=0.03), 2, None)
    events = res.artifacts["events"]
    refused = events[events["status"] == "REFUSED"]
    assert res.summary["n_refused"] == len(refused) > 0
    assert all(note for note in refused["note"])
    assert all("not positive" in note for note in refused["note"])
    assert len(res.artifacts["summary_counts"]["refusals"]) == len(refused)
    assert res.summary["conservation_ok"] is True


def test_no_intended_cancel_is_refused_as_expired_and_valid_parameters_give_no_refusals():
    panel = synthetic_panel(seed=3, n_assets=1, n_sessions=120)
    res = OB.run(panel, _p(n_events=400, arrival_rate=6.0, cancel_prob=0.5, expiry_sessions=1), 2, None)
    assert res.summary["n_refused"] == 0 and res.summary["n_cancelled"] > 0 and res.summary["n_expired"] > 0


def test_a_refused_cancel_of_a_non_resting_order_leaves_the_book_unchanged():
    b = OB.OrderBook(tick=0.01)
    b.submit(order_id="a", side="BUY", quantity=1, price=9.0, time=1)
    b.submit(order_id="m", side="SELL", quantity=1, time=2, kind="MARKET")               # fills a
    b.submit(order_id="e", side="SELL", quantity=1, price=20.0, time=3, expiry=50)
    for oid in ("a", "e"):                                                               # filled / expires at the cancel time
        before = (b.last_time, b.total_expired, list(b.expired), b.resting_ids())
        with pytest.raises(ValueError):
            b.cancel(oid, time=100)
        assert (b.last_time, b.total_expired, list(b.expired), b.resting_ids()) == before
    b.submit(order_id="z", side="BUY", quantity=1, price=9.0, time=60)                   # still in order
    assert b.orders["e"].status == "EXPIRED"


def test_the_reference_security_is_the_earliest_usable_one_and_ignores_later_listings():
    idx = pd.date_range("2025-01-05", periods=40, freq="D")
    closes = pd.DataFrame({"AAA": np.full(40, np.nan), "BBB": np.linspace(50, 60, 40)}, index=idx)
    late = closes.copy()
    late.iloc[30:, 0] = 80.0
    mk = lambda c: ResearchPanel("SYNTHETIC", c, pd.DataFrame(False, index=idx, columns=c.columns), None, {}, {})
    assert OB._reference_path(mk(closes))[0] == "BBB" == OB._reference_path(mk(late))[0]
    both = closes.copy()
    both.iloc[:, 0] = np.linspace(10, 20, 40)
    assert OB._reference_path(mk(both))[0] == "AAA"                                       # a tie goes to column order


def test_the_units_artifact_states_lots_versus_shares_for_every_quantity():
    panel = synthetic_panel(seed=21, n_assets=1, n_sessions=60)
    r = OB.run(panel, _p(n_events=300, lot=10), 3, None)
    u = r.artifacts["units"]
    for key in ("total_submitted", "total_filled", "total_resting", "total_cancelled", "total_cancelled_explicit",
                "total_unfilled_market_lots", "total_expired", "filled_buy_lots", "filled_sell_lots"):
        assert "lots" in u[key] and key in r.summary, key
    assert u["shares_traded"].startswith("shares") and r.summary["shares_traded"] == 10 * (r.summary["total_filled"] // 2)


# ------------------------------------------------------------------------------------------------ 9. determinism
def _fills_bytes(tmp_path, tag: str, seed: int) -> tuple[bytes, object]:
    q = QuantHome(tmp_path / tag)
    ps = {"kind": "synthetic", "seed": 4, "n_assets": 2, "n_sessions": 150}
    rec, new = run_experiment(q, "orderbook", panel_spec=ps, params={"n_events": 300, "arrival_rate": 5.0}, seed=seed)
    assert new and rec.status == "SUCCEEDED", rec.error
    return q.artifact(rec.experiment_id, "fills")[0], rec


def test_the_same_seed_gives_a_byte_identical_fills_table_and_a_different_seed_does_not(tmp_path):
    a, rec_a = _fills_bytes(tmp_path, "a", 21)
    b, rec_b = _fills_bytes(tmp_path, "b", 21)
    c, rec_c = _fills_bytes(tmp_path, "c", 22)
    assert a == b and rec_a.summary == rec_b.summary                       # reproducible to the byte
    assert a != c and rec_a.summary != rec_c.summary                       # a different seed is a different stream
    for name in ("events", "fills", "book_snapshots", "summary_counts"):
        assert name in rec_a.artifacts


# --------------------------------------------------------------------------------------------- 10. hand-worked book
def test_a_hand_worked_four_event_book():
    """s1 sells 30 @ 100.10, s2 sells 10 @ 100.00, b1 buys 25 @ 100.10, b2 buys 40 @ 99.90.

    b1 crosses: 10 lots at the better ask 100.00 (s2 filled), then 15 lots at 100.10 (s1 left with 15).
    b2 does not cross the remaining ask 100.10 and rests at 99.90.
    Conservation: submitted 30+10+25+40 = 105 = filled 2*(10+15) = 50 + resting 15+40 = 55."""
    b = _book(tick=0.01, lot=1)
    b.submit(order_id="s1", side="SELL", quantity=30, price=100.10, time=1)
    b.submit(order_id="s2", side="SELL", quantity=10, price=100.00, time=2)
    r = b.submit(order_id="b1", side="BUY", quantity=25, price=100.10, time=3)
    b.submit(order_id="b2", side="BUY", quantity=40, price=99.90, time=4)
    assert [(f.time, f.price_ticks, f.quantity_lots, f.aggressor_side, f.aggressor_order_id, f.passive_order_id)
            for f in r["fills"]] == [(3, 10000, 10, "BUY", "b1", "s2"), (3, 10010, 15, "BUY", "b1", "s1")]
    assert r["status"] == "FILLED" and r["levels_walked"] == 2
    assert {k: (v.status, v.remaining_lots) for k, v in b.orders.items()} == {
        "s1": ("RESTING", 15), "s2": ("FILLED", 0), "b1": ("FILLED", 0), "b2": ("RESTING", 40)}
    assert b.depth(5) == {"bids": [(9990, 40)], "asks": [(10010, 15)]}
    assert b.spread_ticks() == 20
    c = b.conservation()
    assert c["total_submitted"] == 105 and c["total_filled"] == 50 and c["total_resting"] == 55
    assert c["conservation_ok"] and c["filled_buy_lots"] == c["filled_sell_lots"] == 25


def test_the_depth_snapshot_aggregates_a_level_and_is_deterministic():
    b = _book()
    b.submit(order_id="a1", side="SELL", quantity=5, price=100.01, time=1)
    b.submit(order_id="a2", side="SELL", quantity=7, price=100.01, time=2)
    b.submit(order_id="a3", side="SELL", quantity=9, price=100.02, time=3)
    b.submit(order_id="b1", side="BUY", quantity=4, price=99.99, time=4)
    assert b.depth(1) == {"bids": [(9999, 4)], "asks": [(10001, 12)]}
    assert b.depth(5) == {"bids": [(9999, 4)], "asks": [(10001, 12), (10002, 9)]}
    assert b.depth(5) == b.depth(5)
    with pytest.raises(ValueError, match="n_levels"):
        b.depth(0)


# -------------------------------------------------------------------------------------------------- the engine
def test_the_engine_is_registered_and_reports_its_contract():
    load_engines()
    spec, fn = ENGINES["orderbook"]
    assert spec.version == "lob-sim/2" and spec.family == "microstructure" and fn is OB.run
    assert spec.uses_costs is False and spec.panel_kinds == ("synthetic", "demo", "staged")
    assert {q.name for q in spec.params} == {"n_events", "tick", "lot", "initial_price", "arrival_rate",
                                             "market_order_share", "cancel_prob", "order_size_lots", "depth_levels",
                                             "expiry_sessions", "max_levels_walked"}
    assert any("not a market price" in x for x in spec.limitations)
    assert any("cannot validate intraday" in x for x in spec.limitations)


def test_the_summary_reports_the_required_keys_and_the_artifacts_are_saved(tmp_path):
    q = QuantHome(tmp_path / "q")
    ps = {"kind": "synthetic", "seed": 6, "n_assets": 2, "n_sessions": 200}
    rec, new = run_experiment(q, "orderbook", panel_spec=ps, params={"n_events": 400, "arrival_rate": 5.0}, seed=9)
    assert new and rec.status == "SUCCEEDED", rec.error
    for key in ("n_events", "n_fills", "n_refused", "n_cancelled", "n_expired", "total_submitted", "total_filled",
                "total_resting", "conservation_ok", "mean_spread_ticks", "max_depth_levels_used", "vwap"):
        assert key in rec.summary, key
    s = rec.summary
    assert s["conservation_ok"] is True
    assert s["n_fills"] > 0 and s["total_filled"] > 0 and s["vwap"] > 0
    assert s["total_submitted"] == (s["total_filled"] + s["total_cancelled"] + s["total_expired"] + s["total_resting"])
    assert not math.isnan(s["vwap"]) and s["price_note"].startswith("SYNTHETIC")
    fills = q.table(rec.experiment_id, "fills")
    assert list(fills.columns)[:5] == ["time", "price", "quantity", "aggressor_side", "aggressor_order_id"]
    assert "passive_order_id" in fills.columns and len(fills) == s["n_fills"]
    assert set(q.table(rec.experiment_id, "book_snapshots")["side"]) <= {"BID", "ASK"}
    assert set(q.table(rec.experiment_id, "events")["status"]) <= {"RESTING", "FILLED", "CANCELLED", "UNFILLED",
                                                                   "REFUSED"}
    assert q.table(rec.experiment_id, "events").index.is_monotonic_increasing


def test_an_off_grid_stated_start_price_is_refused_with_an_actionable_message(tmp_path):
    q = QuantHome(tmp_path / "q")
    ps = {"kind": "synthetic", "seed": 6, "n_assets": 1, "n_sessions": 60}
    rec, _ = run_experiment(q, "orderbook", panel_spec=ps, params={"initial_price": 100.005}, seed=1)
    # a domain refusal is REFUSED, not FAILED: the method declined, it did not crash
    assert rec.status == "REFUSED"
    assert "not a whole multiple of the tick" in rec.error


def test_the_engine_needs_a_seed():
    panel = synthetic_panel(seed=1, n_assets=1, n_sessions=60)
    with pytest.raises(ValueError, match="seed"):
        OB.run(panel, _p(), None, None)


def test_the_synthetic_anchors_follow_the_panels_own_closes():
    """The session anchor is the panel's close-to-close path carried from the start price: a panel whose reference
    close trends must move the book's prices with it, a flat panel must not, and the tick grid must hold throughout."""
    params = _p(n_events=200, arrival_rate=3.0, market_order_share=0.0)
    flat = synthetic_panel(seed=2, n_assets=1, n_sessions=60, vol_ann=0.0, drift_ann=0.0)
    rising = synthetic_panel(seed=2, n_assets=1, n_sessions=60, vol_ann=0.0, drift_ann=1.0)
    of, orise = OB.simulate(flat, params, 3), OB.simulate(rising, params, 3)
    for out, panel in ((of, flat), (orise, rising)):
        info = out["info"]
        assert info["reference_security"] == "SYN01" and info["initial_price_derived"] is True
        assert info["sessions_used"] == len(panel.sessions)
        assert info["initial_price_used"] == OB.to_price(OB.round_to_ticks(panel.close["SYN01"].iloc[0], 0.01), 0.01)
        snap = out["book_snapshots"]
        assert len(snap) and np.all(snap["price_ticks"] > 0)
        # every reported price is exactly on the tick grid: no float drift anywhere in the ladder
        assert np.allclose(snap["price"], [OB.to_price(int(x), 0.01) for x in snap["price_ticks"]], rtol=0, atol=0)
        assert out["book"].conservation()["conservation_ok"]
    base = of["info"]["initial_price_used"]
    assert of["book_snapshots"]["price"].max() < base * 1.05 and of["book_snapshots"]["price"].min() > base * 0.95
    assert orise["book_snapshots"]["price"].max() > orise["info"]["initial_price_used"] * 1.15
