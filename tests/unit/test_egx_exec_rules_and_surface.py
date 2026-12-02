"""EGX OWNER_SUPPLIED execution rules on the existing replay (egx-exec-rules/1) and vectorbt stability surfaces.

Hand-calculated. Sessions S0..S7 = tests.invariants.test_execution_replay.S (S0 = signal session). SEC_A trades at 10.00;
SEC_B defines the calendar. Prior close 10.00, 10% limit => upper 11.00, lower 9.00; a bar with high == low is locked.
"""
from __future__ import annotations

import importlib.util
from decimal import Decimal as Dec

import pandas as pd
import pytest

from egxlab import contracts as C
from egxlab.execution.egx_rules import egx_exec_rulebook
from egxlab.execution.replay import Order, ReplayParams, simulate
from egxlab.ledger.book import SettlementPolicy, rebuild
from tests.invariants.test_execution_replay import REC, S, ev
from tests.unit.test_replay_resume import frame

T = C.LedgerEventType
A = (10.0, 10.2, 9.8, 10.0, 1000)           # open, high, low, close, volume
LOCK_UP = (11.0, 11.0, 11.0, 11.0, 1000)    # locked at +10%


def run(orders, a, *, cash="100000", events=(), carry=0, **rb_kw):
    rb, ctx_for, assumptions = egx_exec_rulebook(**rb_kw)
    book = rebuild([ev("dep", T.CASH_DEPOSIT, S[0], amount=Dec(cash)), *events], S[0], SettlementPolicy.from_rulebook(rb, S))
    p = ReplayParams(context_for=ctx_for, origin=C.Origin.FIXTURE, recorded_at=REC, round_to_tick=True,
                     carry_sessions=carry, required_cost_rules=())
    return simulate(orders, frame(a, S), rb, book, p), assumptions


def test_locked_buy_queues_and_fills_next_unlocked_session_with_queue_reported():
    a = {S[0]: A, S[1]: A, S[2]: A, S[3]: LOCK_UP, S[4]: A}      # S3: 11.00 = +10% on 10.00 close, high == low
    res, _ = run([Order("o", "SEC_A", "BUY", S[2], quantity=Dec(10))], a)
    assert [f.event_date for f in res.fills] == [S[4]]                       # S3 locked: not filled, fills S4
    assert any("queued 1 session(s)" in n and S[4].isoformat() in n for n in res.notes)


def test_default_band_is_10pct_and_override_per_security_is_20pct():
    a = {S[0]: A, S[1]: A, S[2]: (12.0, 12.0, 12.0, 12.0, 1000), S[3]: A}  # +20% lock
    o = [Order("o", "SEC_A", "BUY", S[1], quantity=Dec(10))]
    res, _ = run(o, a)
    assert S[2] not in [f.event_date for f in res.fills]                     # 12 >= 11 upper
    res, _ = run(o, a, limit_overrides={"SEC_A": "0.30"})
    assert [f.event_date for f in res.fills] == [S[2]]                       # a 30% band: 12 is inside, not locked


def test_t_plus_2_cash_availability():
    # sell 100 SEC_A at S1 open 10 = 1000 settles S3 (S1 + 2 sessions); a buy needing it cannot fill before S3.
    held = [ev("b", T.BUY_FILL, S[0], security_id="SEC_A", quantity=Dec(100), price=Dec(10), fees=Dec(0), settlement_date=S[0])]
    a = {s: A for s in S}
    orders = [Order("sell", "SEC_A", "SELL", S[0], quantity=Dec(100)), Order("buy", "SEC_B", "BUY", S[1], quantity=Dec(20))]
    res, ass = run(orders, a, cash="1000", events=held, carry=5)
    sell = next(f for f in res.fills if f.reference_id == "sell")
    assert sell.event_date == S[1] and sell.settlement_date == S[3] and ass["settlement_sessions"] == 2
    buy_days = [f.event_date for f in res.fills if f.reference_id == "buy"]
    assert buy_days == [S[3]]                                               # S2: cash 0 (proceeds unsettled); S3: settled
    res0, _ = run(orders, a, cash="1000", events=held, settlement_sessions=None, carry=5)
    assert [f.event_date for f in res0.fills if f.reference_id == "buy"] == [S[2]]       # rule off: usable at once


def test_tick_rounds_prices_never_better_and_is_flagged_assumed():
    a = {S[0]: A, S[1]: (10.0004, 10.2, 9.8, 10.0, 1000)}
    res, ass = run([Order("o", "SEC_A", "BUY", S[0], quantity=Dec(1))], a)
    assert res.fills[0].price == Dec("10.001") and ass["flags"] == ["TICK_ASSUMED"]     # BUY rounds up
    res, _ = run([Order("o", "SEC_A", "SELL", S[0], quantity=Dec(1))], a,
                 events=[ev("b", T.BUY_FILL, S[0], security_id="SEC_A", quantity=Dec(5), price=Dec(10), fees=Dec(0), settlement_date=S[0])])
    assert res.fills[0].price == Dec("10")                                                # SELL rounds down


def test_participation_cap_fills_remainder_next_session_and_zero_volume_fills_nothing():
    a = {s: (10.0, 10.2, 9.8, 10.0, 100) for s in S}                          # cap 10% x 100 = 10 per session
    res, _ = run([Order("o", "SEC_A", "BUY", S[0], quantity=Dec(25))], a, carry=5)
    assert [(f.event_date, f.quantity) for f in res.fills] == [(S[1], Dec(10)), (S[2], Dec(10)), (S[3], Dec(5))]
    a[S[1]] = (10.0, 10.2, 9.8, 10.0, 0)                                      # zero-volume session: nothing
    res, _ = run([Order("o", "SEC_A", "BUY", S[0], quantity=Dec(5))], a)
    assert S[1] not in [f.event_date for f in res.fills]
    assert any("zero/missing volume" in n for n in res.notes)


def test_assumptions_are_labelled_owner_supplied():
    rb, _, ass = egx_exec_rulebook()
    assert ass["status"] == "OWNER_SUPPLIED" and ass["verified_tariff"] is False and ass["rules"] == "egx-exec-rules/1"
    assert all("OWNER_SUPPLIED" in (r.notes or "") for r in rb.rules)


def test_plateau_score_smooth_vs_spiky():
    from egxlab.research.stability_surface import plateau_score
    grid = {"a": [1, 2, 3, 4, 5], "b": [1, 2, 3]}
    idx = pd.MultiIndex.from_product(grid.values(), names=grid)
    smooth = pd.DataFrame({"sharpe": [2.0 - 0.05 * abs(a - 3) - 0.05 * abs(b - 2) for a, b in idx]}, index=idx)
    spiky = pd.DataFrame({"sharpe": [3.0 if (a, b) == (3, 2) else 0.1 for a, b in idx]}, index=idx)
    assert plateau_score(smooth, grid) == 1.0 and plateau_score(spiky, grid) == 0.0


def test_parameter_surface_shape():
    if importlib.util.find_spec("vectorbt") is None:
        pytest.skip("vectorbt is research-venv only")
    import numpy as np
    from egxlab.research.stability_surface import parameter_surface
    rng = np.random.default_rng(0)
    close = pd.DataFrame(100 * np.exp(np.cumsum(rng.normal(0, 0.01, (300, 2)), axis=0)),
                         index=pd.bdate_range("2024-01-01", periods=300), columns=["A", "B"])

    def sig(c, fast, slow):
        f, s = c.rolling(fast).mean(), c.rolling(slow).mean()
        return f > s, f < s
    grid = {"fast": [5, 10], "slow": [20, 40, 60]}
    df, score = parameter_surface(close, sig, grid, fees_bps=10, init_cash=100000)
    assert df.shape == (6, 4) and list(df.columns) == ["total_return", "sharpe", "max_drawdown", "trades"]
    assert df.index.names == ["fast", "slow"] and 0.0 <= score <= 1.0
