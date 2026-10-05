"""Pilot: replay four narrow-replay invariant scenarios through Qlib's Exchange + Account (pyqlib 0.9.7).

Run with the throwaway env (NOT the project .venv):  /tmp/qlibenv/bin/python experiments/qlib/adapter_prototype.py

Scope: experiment only. Nothing here is imported by src/egxlab. Money is float (Qlib) and compared to the
Decimal hand-calculated numbers copied from tests/invariants/test_execution_replay.py and test_ledger_book.py
(the Decimal expectations are restated here as literals; the narrow replay itself is run by pytest, not here).

Qlib features used (documented): Exchange(deal_price, trade_unit, volume_threshold, open_cost/close_cost/min_cost,
limit_threshold), Account/Position, Position.settle_start("cash"). Everything marked ADAPTER below is logic we had
to write ourselves because Qlib has no seam for it. Line counts of those blocks are reported in RESULTS.md.
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

import qlib
from qlib.backtest.account import Account
from qlib.backtest.decision import Order
from qlib.backtest.exchange import Exchange
from qlib.backtest.position import Position

NAN = float("nan")
SESS = ["2026-03-01", "2026-03-02", "2026-03-03", "2026-03-04", "2026-03-05",
        "2026-03-08", "2026-03-09", "2026-03-10", "2026-03-11", "2026-03-12"]   # 10 EGX-like sessions (no Fri/Sat)
FIELDS = ["open", "high", "low", "close", "volume", "factor", "change"]


# ------------------------------------------------------------------ in-memory fixture -> qlib bin provider
def write_provider(root: Path, series: dict[str, dict[str, tuple]]) -> None:
    """series: {instrument: {session: (o,h,lo,c,v)}}; sessions not listed are suspended (NaN rows).
    Qlib's file provider is the documented seam for custom data; $change is the provider's job (close/prev_close-1)."""
    (root / "calendars").mkdir(parents=True)
    (root / "instruments").mkdir()
    (root / "calendars" / "day.txt").write_text("\n".join(SESS) + "\n")
    lines = []
    for inst, rows in series.items():
        lines.append(f"{inst}\t{SESS[0]}\t{SESS[-1]}")
        d = root / "features" / inst.lower()
        d.mkdir(parents=True)
        cols = {f: [] for f in FIELDS}
        prev_close = NAN
        for s in SESS:
            if s in rows:
                o, h, lo, c, v = rows[s]
                chg = c / prev_close - 1 if prev_close == prev_close else 0.0
                vals = dict(open=o, high=h, low=lo, close=c, volume=v, factor=1.0, change=chg)
                prev_close = c
            else:
                vals = {f: NAN for f in FIELDS}
                vals["factor"] = 1.0
            for f in FIELDS:
                cols[f].append(vals[f])
        for f in FIELDS:   # qlib bin format: float32 [start_calendar_index, v0, v1, ...]
            np.hstack([[0], np.array(cols[f])]).astype("<f").tofile(d / f"{f}.day.bin")
    (root / "instruments" / "all.txt").write_text("\n".join(lines) + "\n")


def sec_b() -> dict[str, tuple]:
    return {s: (50.0, 51.0, 49.0, 50.0, 1e6) for s in SESS}


def init_qlib(series, tmp: list[Path]) -> None:
    root = Path(tempfile.mkdtemp(prefix="qlibfx_"))
    shutil.rmtree(root)
    tmp.append(root)
    write_provider(root, series)
    qlib.init(provider_uri=str(root), region="us", expression_cache=None, dataset_cache=None, kernels=1,
              logging_level="ERROR", clear_mem_cache=True)


# ------------------------------------------------------------------ ADAPTER: driver (Qlib has no order lifecycle)
class LaggedCashPosition(Position):
    """ADAPTER (scenario 4): T+n cash settlement. Qlib only has settle_start('cash') = proceeds delayed to the END OF
    THE SAME STEP; no calendar-aware lag. We override _sell_stock (copy of the 30-line parent minus the cash line)."""

    def __init__(self, cash=0, position_dict={}, lag=2, sessions=SESS):
        super().__init__(cash=cash, position_dict=position_dict)
        self.lag, self.sessions, self.pending = lag, sessions, defaultdict(float)
        self.today = None

    def _sell_stock(self, stock_id, trade_val, cost, trade_price):
        parent_cash = self.position["cash"]
        super()._sell_stock(stock_id, trade_val, cost, trade_price)        # parent credits cash immediately (ST_NO)
        self.position["cash"] = parent_cash                                # undo, then queue on the settlement date
        i = self.sessions.index(self.today)
        self.pending[self.sessions[i + self.lag]] += trade_val - cost

    def release(self, session: str):
        self.today = session
        self.position["cash"] += self.pending.pop(session, 0.0)


def run_orders(orders, ex: Exchange, acct: Account, *, max_wait=5, carry=0, on_session=None, pos_lag=False):
    """ADAPTER: next-eligible-session driver. orders: [(id, stock, side, signal_session, amount)].
    Qlib executes an Order only inside its [start_time, end_time] step; deciding the step, re-submitting the
    remainder, waiting/expiring are all caller logic (here ~35 lines)."""
    live = [dict(id=i, stock=s, side=d, sig=sig, rem=a, waited=0, attempted=False, carry=0, done=False, why="")
            for i, s, d, sig, a in orders]
    fills, rej = [], []
    for k, s in enumerate(SESS):
        ts = pd.Timestamp(s)
        if pos_lag:
            acct.current_position.release(s)
        if on_session:
            on_session(s, acct)
        dealt = defaultdict(float)
        for o in live:
            if o["done"] or s <= o["sig"]:     # same-session fill impossible: caller must enforce (Qlib has no signal_session)
                continue
            if o["attempted"] and o["carry"] <= 0:
                o["done"] = True
                rej.append((o["id"], f"expired remainder {o['rem']:g}"))
                continue
            if o["attempted"]:
                o["carry"] -= 1
            q = Order(o["stock"], o["rem"], Order.BUY if o["side"] == "BUY" else Order.SELL, ts, ts)
            val, cost, px = ex.deal_order(q, trade_account=acct, dealt_order_amount=dealt)
            if q.deal_amount <= 0:
                if not o["attempted"]:
                    o["waited"] += 1
                    if o["waited"] >= max_wait:
                        o["done"] = True
                        rej.append((o["id"], "no eligible session"))
                continue
            if not o["attempted"]:
                o["attempted"], o["carry"] = True, carry
            fills.append(dict(id=o["id"], session=s, qty=q.deal_amount, price=float(px), cost=float(cost), value=float(val)))
            o["rem"] -= q.deal_amount
            if o["rem"] <= 1e-9:
                o["done"] = True
            elif o["carry"] <= 0:
                o["done"] = True
                rej.append((o["id"], f"expired remainder {o['rem']:g}"))
    for o in live:
        if not o["done"]:
            rej.append((o["id"], f"no eligible session (data ends {SESS[-1]}); unfilled {o['rem']:g}"))
    return fills, rej


def mk_exchange(**kw) -> Exchange:
    base = dict(freq="day", start_time=SESS[0], end_time=SESS[-1], codes=["SEC_A", "SEC_B"], deal_price="open",
                trade_unit=10, open_cost=0.0015, close_cost=0.0025, min_cost=2.0, limit_threshold=None)
    base.update(kw)
    return Exchange(**base)


def mk_account(cash, positions=None, lagged=False) -> Account:
    a = Account(init_cash=cash, position_dict=positions or {}, port_metr_enabled=False)
    if lagged:
        a.current_position = LaggedCashPosition(cash=cash, position_dict=positions or {})
    return a


RESULTS: list[dict] = []


def record(name, narrow, qlib_got, ok, adaptation, note=""):
    RESULTS.append(dict(scenario=name, narrow_expected=narrow, qlib_got=qlib_got, match=bool(ok), adaptation=adaptation, note=note))
    print(f"[{'MATCH' if ok else 'DIFF '}] {name}\n   narrow: {narrow}\n   qlib  : {qlib_got}\n   adapt : {adaptation}  {note}")


def close(a, b, tol=1e-6):
    return abs(a - b) <= tol


# ------------------------------------------------------------------ scenarios
def s1_next_open_and_min_cost(tmp):
    """test_same_session_fill_impossible_next_open_price: BUY 100 signal 03-01; fill 03-02 open 11.00;
    narrow fees = max(0.1% x 1,100, 2.00) + 0.05% x 1,100 = 2.55; cash 98,897.45."""
    a = {SESS[0]: (10.0, 10.6, 9.9, 10.5, 50000), SESS[1]: (11.0, 11.5, 10.8, 11.2, 100000)}
    init_qlib({"SEC_A": a, "SEC_B": sec_b()}, tmp)
    ex, acct = mk_exchange(), mk_account(100000.0)
    # Qlib cost = max(rate x value, min_cost) with ONE combined rate: commission 0.10% + exchange 0.05% = 0.15%
    fills, rej = run_orders([("o1", "SEC_A", "BUY", SESS[0], 100)], ex, acct)
    f = fills[0]
    cash = acct.current_position.get_cash()
    ok_fill = (f["session"], f["price"], f["qty"]) == (SESS[1], 11.0, 100.0)
    record("1a same-session impossible / next-open fill (session, price, qty)", "03-02, 11.00, 100", f"{f['session']}, {f['price']}, {f['qty']:g}",
           ok_fill, "none beyond caller enforcing signal_session < step (Exchange has no notion of signal time)")
    record("1b commission-with-minimum + separate exchange fee", "fees 2.55, cash 98,897.45", f"fees {f['cost']:.2f}, cash {cash:,.2f}",
           close(f["cost"], 2.55) and close(cash, 98897.45),
           "cost = max(0.15% x v, min): min applies to commission+exchange fee combined, not commission alone -> must override "
           "Exchange._calc_trade_info_by_order (~100 lines copied) or pre-compute cost outside",
           "Qlib 2.00 = max(1.65, 2.00); narrow 2.55 = max(1.10, 2.00) + 0.55")
    # close basis variant
    ex2 = mk_exchange(deal_price="close")
    acct2 = mk_account(100000.0)
    f2 = run_orders([("o1", "SEC_A", "BUY", SESS[0], 100)], ex2, acct2)[0][0]
    record("1c price_basis=close", "11.20 on 03-02", f"{f2['price']:.2f} on {f2['session']}", close(f2["price"], 11.2) and f2["session"] == SESS[1], "none (deal_price='close')")
    # silent price fallback seam: open NaN but close present
    return fills


def s2_suspension_participation_partial(tmp):
    """test_suspension_skipped_partial_fill_and_expired_remainder: BUY 800, signal 03-01.
    03-02 no bar; 03-03 volume 0; 03-04 vol 5,055 -> cap 10% = 505.5 -> lot 10 -> 500 @ 20.00, fees 15.00; cash 89,985.00;
    remainder 300 expires. carry=1: +200 @ 21.00 (03-05, vol 2,000) fees 6.30, cash 85,778.70."""
    a = {SESS[0]: (19.0, 19.6, 18.9, 19.5, 10000), SESS[2]: (19.5, 19.5, 19.5, 19.5, 0),
         SESS[3]: (20.0, 20.5, 19.8, 20.2, 5055), SESS[4]: (21.0, 21.2, 20.9, 21.0, 2000)}
    out = {}
    for label, carry, vt in (("carry0", 0, ("current", "0.1 * $volume")), ("carry1", 1, ("current", "0.1 * $volume")), ("carry0_novolcap", 0, None)):
        init_qlib({"SEC_A": a, "SEC_B": sec_b()}, tmp)
        ex = mk_exchange(volume_threshold=vt) if vt else mk_exchange()
        acct = mk_account(100000.0)
        out[label] = (*run_orders([("o1", "SEC_A", "BUY", SESS[0], 800)], ex, acct, carry=carry), acct.current_position.get_cash())
    fills, rej, cash = out["carry0"]
    got = [(f["session"], float(f["qty"]), round(f["cost"], 2)) for f in fills]
    record("2a suspension skip + 10% participation cap + lot floor + expiry", "(03-04, 500, 15.00); cash 89,985.00; expired remainder 300",
           f"{got}; cash {cash:,.2f}; {rej}", got == [(SESS[3], 500.0, 15.0)] and close(cash, 89985.0) and rej == [("o1", "expired remainder 300")],
           "participation: documented volume_threshold=('current','0.1*$volume') -> match. Skip/carry/expire = caller loop (run_orders); "
           "NaN-close suspension is native; remaining/waiting/expiry reasons are not")
    fills, rej, cash = out["carry1"]
    got = [(f["session"], float(f["qty"]), round(f["cost"], 2)) for f in fills]
    record("2b carry 1 session then expire", "[(03-04,500,15.00),(03-05,200,6.30)]; cash 85,778.70; expired 100",
           f"{got}; cash {cash:,.2f}; {rej}", got == [(SESS[3], 500.0, 15.0), (SESS[4], 200.0, 6.3)] and close(cash, 85778.70) and rej == [("o1", "expired remainder 100")],
           "caller loop only")
    fills, rej, cash = out["carry0_novolcap"]
    got = [(f["session"], float(f["qty"])) for f in fills]
    record("2c zero-volume bar WITHOUT a volume_threshold", "skipped (volume 0 ineligible)", f"fills {got}",
           bool(got) and got[0][0] != SESS[2], "DEFAULT Exchange treats any non-NaN $close as tradable: a zero-volume bar fills the full order. "
           "Must configure volume_threshold (or map volume==0 -> NaN close in the provider = data-layer logic)")


def s3_limit_locked(tmp):
    """test_limit_locked_session_blocked_then_partial_sell_exact_cash: hold 1,000 @15.00 basis, cash 1,000.00; SELL 600 signal 03-01.
    03-02 high==low==16.00 = 20.00 x (1-0.2) locked; 03-03 cap 400 @16.50, fees 16.50, proceeds 6,583.50 (settle 03-05)."""
    a = {SESS[0]: (19.8, 20.1, 19.7, 20.0, 10000), SESS[1]: (16.0, 16.0, 16.0, 16.0, 5000),
         SESS[2]: (16.5, 16.8, 16.2, 16.6, 4000), SESS[3]: (16.6, 16.9, 16.4, 16.7, 4000)}
    res = {}
    for label, kw in (("float_threshold_0.2", dict(limit_threshold=0.2)),
                      ("expr_high==low_and_change<=-0.1999", dict(limit_threshold=("And(Eq($high,$low),Ge($change,0.1999))", "And(Eq($high,$low),Le($change,-0.1999))")))):
        init_qlib({"SEC_A": a, "SEC_B": sec_b()}, tmp)
        ex = mk_exchange(volume_threshold=("current", "0.1 * $volume"), **kw)
        acct = mk_account(1000.0, {"SEC_A": {"amount": 1000.0, "price": 15.0}})
        fills, rej = run_orders([("s1", "SEC_A", "SELL", SESS[0], 600)], ex, acct)
        res[label] = (fills, rej, acct)
    for label, (fills, rej, acct) in res.items():
        got = [(f["session"], float(f["qty"]), round(f["price"], 2), round(f["cost"], 2)) for f in fills]
        pos = acct.current_position
        record(f"3 limit-locked sell blocked [{label}]", "(03-03, 400, 16.50, 16.50); expired remainder 200",
               f"{got}; {rej}", got == [(SESS[2], 400.0, 16.5, 16.5)],
               "matched on this fixture (change -0.2 stored as float32). Per the code the float threshold is `$change <= -limit` with no tick tolerance, "
               "direction-specific, and no high==low test (a one-tick-short lock would not be detected; NOT run)" if "float" in label else
               "expression threshold works but 0.1999 is a hand-picked constant; per-security tick tolerance / PRICE_LIMIT rule versions are not expressible")
    fills, rej, acct = res["expr_high==low_and_change<=-0.1999"]
    pos = acct.current_position
    cash_now = pos.get_cash()
    record("3b realized P&L / cost basis / pending proceeds after the sell", "basis 9,000.00; realized 583.50; pending_in {03-05: 6,583.50}; available 1,000.00 on 03-04",
           f"cash {cash_now:,.2f} (proceeds available immediately); position dict keys {sorted(pos.position['SEC_A'])}; no basis, no realized P&L",
           False, "Position stores amount/price(last close)/weight/count only. Average cost, realized P&L, receivables = a parallel ledger (our book.py equivalent)")


def s4_settled_cash_only(tmp):
    """test_buy_funded_only_by_settled_cash: hold 1,000 SEC_A, cash 0. SELL 1,000 (signal 03-01) fills 03-02 @12.00 fees 30.00,
    proceeds 11,970.00 settle 03-04. buy_early (SEC_B 100, signal 03-02, fills 03-03) must get nothing; buy_late (signal 03-03) fills 03-04:
    100 @ 50 + 7.50 = 5,007.50; final cash 6,962.50."""
    a = {SESS[0]: (10.0, 10.2, 9.9, 10.0, 1e6), SESS[1]: (12.0, 12.2, 11.9, 12.0, 1e6)}
    orders = [("sell", "SEC_A", "SELL", SESS[0], 1000), ("buy_early", "SEC_B", "BUY", SESS[1], 100), ("buy_late", "SEC_B", "BUY", SESS[2], 100)]
    rows = {}
    for label, kw in (("ST_NO default", {}), ("settle_start('cash') per step", dict(settle=True)), ("ADAPTER LaggedCashPosition T+2", dict(lagged=True))):
        init_qlib({"SEC_A": a, "SEC_B": sec_b()}, tmp)
        ex = mk_exchange(open_cost=0.0015, close_cost=0.0025, volume_threshold=("current", "0.1 * $volume"))
        acct = mk_account(0.0, {"SEC_A": {"amount": 1000.0, "price": 10.0}}, lagged=kw.get("lagged", False))
        hook, state = None, {"open": False}
        if kw.get("settle"):
            pos = acct.current_position

            def hook(s, ac, pos=pos, state=state):   # documented per-step delay: settle_start/commit around every session
                if state["open"]:
                    pos.settle_commit()
                pos.settle_start("cash")
                state["open"] = True
        fills, rej = run_orders(orders, ex, acct, on_session=hook, pos_lag=kw.get("lagged", False), max_wait=1)
        if kw.get("settle") and state["open"]:
            acct.current_position.settle_commit()
        rows[label] = ([(f["id"], f["session"], round(f["cost"], 2)) for f in fills], rej, acct.current_position.get_cash(include_settle=True))
    want = [("sell", SESS[1], 30.0), ("buy_late", SESS[3], 7.5)]
    for label, (fl, rj, cash) in rows.items():
        ok = fl == want and close(cash, 6962.5) and [r[0] for r in rj] == ["buy_early"]
        record(f"4 settled-cash-only buying [{label}]", f"{want}; buy_early rejected (available cash 0); cash 6,962.50", f"{fl}; {rj}; cash {cash:,.2f}", ok,
               {"ST_NO default": "none possible: sale proceeds credited at once -> buy_early fills (violates settled-cash rule)",
                "settle_start('cash') per step": "only delays proceeds to end of the SAME step (T+0 for next session) -> buy_early still fills; fixed 1-step lag, not T+n, no calendar",
                "ADAPTER LaggedCashPosition T+2": "override Position._sell_stock + dated pending queue + session release hook (~20 lines here) -> match; unknown-lag (SETTLEMENT_UNKNOWN) and purchase-obligation netting not modelled"}[label])


def s5_split_dividend(tmp):
    """test_split_dividend_fees_reconcile_to_the_piastre (cash/shares part): deposit 20,000; buy 100 @150 fee 15.60 on 03-02;
    2-for-1 split ex 03-05 (-> 200); dividend 1.25/share ex 03-08, pay 03-10 (+250.00); sell 50 @80 fee 4.20 on 03-09; custody fee 10 on 03-10.
    Narrow: shares 150, cash_settled 03-10 = 5,224.40; after 03-11 settle 9,220.20; realized 241.90; basis 11,261.70; equity@82 21,520.20.
    Fees via Qlib rates 15.60/15,000 = 0.00104 (open) and 4.20/4,000 = 0.00105 (close), min 0 (contrived to isolate accounting)."""
    px = lambda p: (p, p + 1.0, p - 1.0, p, 1e6)   # noqa: E731
    a = {s: px(150.0 if k < 4 else 80.0 if k < 8 else 82.0) for k, s in enumerate(SESS)}   # raw prices; split ex 03-05 (k=4)
    init_qlib({"SEC_A": a, "SEC_B": sec_b()}, tmp)
    ex = mk_exchange(open_cost=0.00104, close_cost=0.00105, min_cost=0.0, trade_unit=None, volume_threshold=("current", "0.5 * $volume"))
    acct = mk_account(20000.0, lagged=True)
    pos = acct.current_position
    ledger = []     # ADAPTER-owned: Qlib has no corporate-action / receivable concept

    def corp_actions(s, ac):
        p = ac.current_position
        if s == SESS[4] and p.check_stock("SEC_A"):          # ex-date 03-05: 2-for-1 split -> mutate amount by hand
            p.position["SEC_A"]["amount"] *= 2
            ledger.append(("split", s))
        if s == SESS[5] and p.check_stock("SEC_A"):          # ex 03-08: entitlement = holders at ex-date open x 1.25
            ledger.append(("receivable", p.position["SEC_A"]["amount"] * 1.25, SESS[7]))
        if s == SESS[7]:                                     # pay 03-10: receivable -> cash, custody fee -10
            for e in ledger:
                if e[0] == "receivable":
                    p.position["cash"] += e[1]
            p.position["cash"] -= 10.0

    orders = [("buy", "SEC_A", "BUY", SESS[0], 100), ("sell", "SEC_A", "SELL", SESS[5], 50)]
    # sell must fill on 03-09 (S[6]): signal 03-08 (S[5]); buy fills 03-02 (S[1])
    fills, rej = run_orders(orders, ex, acct, on_session=corp_actions, pos_lag=True)
    # run to end of calendar (03-12); cash after 03-11 settlement:
    shares = pos.get_stock_amount("SEC_A")
    cash = pos.get_cash()
    fl = [(f["id"], f["session"], round(f["cost"], 2)) for f in fills]
    record("5a split + dividend + fees: shares and final cash", "shares 150; cash 9,220.20 (03-11); fills buy 03-02 fee 15.60, sell 03-09 fee 4.20",
           f"{fl}; shares {shares:g}; cash {cash:,.2f}", shares == 150.0 and close(cash, 9220.20, 1e-4) and fl == [("buy", SESS[1], 15.6), ("sell", SESS[6], 4.2)],
           "split = manual position['amount'] *= 2 (adapter); dividend = adapter-owned receivable + manual cash credit; no Qlib event for either; "
           "numbers reproduce only because the adapter wrote them in")
    record("5b average cost / realized P&L / receivable / equity", "basis 11,261.70; avg 75.078; realized 241.90; receivable 250.00 held back from buys; equity@82 21,520.20",
           f"position keys {sorted(pos.position['SEC_A'])}; no basis/realized/receivable fields",
           False, "Position has no cost basis, realized P&L, receivables or fee totals; equity = cash + amount x last price (price refreshed only by Account.update_bar_end in the executor loop; unsettled queue is outside it). "
           "Split-adjusted basis, entitlement-vs-payment separation (hard rule 5) require our own ledger anyway")


def s6_full_backtest_loop_smoke(tmp):
    """Does the documented executor loop (backtest_loop + SimulatorExecutor + BaseStrategy) run on this env (pandas 3 / numpy 2)?
    Strategy decides at step k from data <= step k-1 and the order executes at step k (Qlib executes a decision in the same step
    it is generated, so 'signal after close of t-1' is the strategy author's discipline, not an engine guarantee)."""
    from qlib.backtest import backtest_loop
    from qlib.backtest.decision import TradeDecisionWO
    from qlib.backtest.executor import SimulatorExecutor
    from qlib.strategy.base import BaseStrategy
    a = {SESS[0]: (10.0, 10.6, 9.9, 10.5, 50000), SESS[1]: (11.0, 11.5, 10.8, 11.2, 100000)}
    for s in SESS[2:]:
        a[s] = (11.0, 11.5, 10.8, 11.2, 100000)
    init_qlib({"SEC_A": a, "SEC_B": sec_b()}, tmp)
    ex = mk_exchange()

    class Buy100OnSecondStep(BaseStrategy):
        def generate_trade_decision(self, execute_result=None):
            ts, _ = self.trade_calendar.get_step_time()
            if ts == pd.Timestamp(SESS[1]):
                return TradeDecisionWO([Order("SEC_A", 100, Order.BUY, ts, ts)], self)
            return TradeDecisionWO([], self)

    acct = Account(init_cash=100000.0, port_metr_enabled=True, benchmark_config={"benchmark": "SEC_B", "start_time": SESS[0], "end_time": SESS[-1]})
    from qlib.backtest.utils import CommonInfrastructure
    infra = CommonInfrastructure(trade_account=acct, trade_exchange=ex)
    sim = SimulatorExecutor(time_per_step="day", generate_portfolio_metrics=True, verbose=False, common_infra=infra)
    strat = Buy100OnSecondStep(common_infra=infra)
    # drive the documented loop with our pre-built exchange/account
    strat.reset_common_infra(infra)
    sim.reset(start_time=SESS[0], end_time=SESS[-2], common_infra=infra)   # loop needs one calendar row beyond end_time
    strat.reset(level_infra=sim.get_level_infra())
    for _ in backtest_loop(SESS[0], SESS[-2], strat, sim):
        pass
    pos = acct.current_position
    ok = close(pos.get_cash(), 98898.0) and pos.get_stock_amount("SEC_A") == 100.0
    record("6 full executor loop smoke (BaseStrategy + SimulatorExecutor, pandas 3 / numpy 2)", "100 SEC_A, cash 98,897.45 (as 1b)",
           f"{pos.get_stock_amount('SEC_A'):g} SEC_A, cash {pos.get_cash():,.2f}; hist_positions {len(acct.hist_positions)} days", False,
           f"loop ran without patching (qlib-side check ok={ok}); cash differs from narrow only by the 1b combined-cost minimum (0.55)")


def main() -> int:
    tmp: list[Path] = []
    for fn in (s1_next_open_and_min_cost, s2_suspension_participation_partial, s3_limit_locked, s4_settled_cash_only, s5_split_dividend, s6_full_backtest_loop_smoke):
        print("\n==", fn.__name__)
        try:
            fn(tmp)
        except Exception as e:  # keep going; a crash is itself a result
            import traceback
            traceback.print_exc()
            RESULTS.append(dict(scenario=fn.__name__, narrow_expected="-", qlib_got=f"EXCEPTION {type(e).__name__}: {e}", match=False, adaptation="crash", note=""))
    out = Path(__file__).with_name("results.json")
    out.write_text(json.dumps(dict(qlib=qlib.__version__, pandas=pd.__version__, numpy=np.__version__, python=sys.version.split()[0], results=RESULTS), indent=1, default=str))
    for p in tmp:
        shutil.rmtree(p, ignore_errors=True)
    print(f"\n{sum(r['match'] for r in RESULTS)}/{len(RESULTS)} rows match narrow expectations; wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
