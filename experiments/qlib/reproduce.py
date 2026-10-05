"""Reproducible Qlib-vs-narrow-replay comparison harness (pyqlib 0.9.7). Experiment only; nothing in src/egxlab imports this.

Run via reproduce.sh (recreates the venv from requirements-qlib.lock.txt) or directly:
    /path/to/venv/bin/python experiments/qlib/reproduce.py

For every fixture in fixtures/*.json (FIXTURE-labelled; values transcribed from the narrow replay's hand-calculated tests, test
cited per fixture) the harness runs
  * qlib_default : Exchange configured only with documented arguments that express the FIXTURE rules directly (deal_price,
                   trade_unit, combined open/close cost rate + min_cost), Position/Account as shipped, each order submitted once
                   at the first session after its signal session ("oneshot": what a Qlib strategy does), plus the fixture's
                   `base_adaptations` (declared per fixture, only to isolate the behaviour under test);
  * every named variant, and `qlib_adapted` = the fixture's designated variant, built from the adaptations below.
Expected values are the Decimal hand-calculated numbers of the narrow tests; Qlib floats are compared within 0.004.
Observed values come only from running Qlib. Writes results.json next to this file.
"""
from __future__ import annotations

import ast
import copy
import hashlib
import inspect
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import numpy as np
import pandas as pd

import qlib
from qlib.backtest.account import Account
from qlib.backtest.decision import Order
from qlib.backtest.exchange import Exchange
from qlib.backtest.position import Position

HERE = Path(__file__).resolve().parent
FIX = HERE / "fixtures"
SESS: list[str] = json.loads((FIX / "sessions.json").read_text())["sessions"]
NAN = float("nan")
FIELDS = ["open", "high", "low", "close", "volume", "factor", "change"]
TOL = 0.004
PINNED = dict(pyqlib="0.9.7", upstream_tag="v0.9.7", upstream_commit="da920b7f954f48ab1bb64117c976710de198373e",
              wheel="pyqlib-0.9.7-cp311-cp311-manylinux2014_x86_64.manylinux_2_17_x86_64.whl",
              wheel_sha256="f74d6344984dce6e774a90dc0b8ef7ff78d85036aba81b4bdc7bfa9e9184ecae")


# ===================================================================== fixture loading (infrastructure, not an adaptation)
def write_provider(root: Path, series: dict[str, dict[str, list]]) -> None:
    """Qlib's file provider is the documented seam for custom data; `$change` (close/prev_close-1) is the provider's job.
    Sessions without a row are NaN (suspended / no bar)."""
    (root / "calendars").mkdir(parents=True)
    (root / "instruments").mkdir()
    (root / "calendars" / "day.txt").write_text("\n".join(SESS) + "\n")
    lines = []
    for inst, rows in series.items():
        lines.append(f"{inst}\t{SESS[0]}\t{SESS[-1]}")
        d = root / "features" / inst.lower()
        d.mkdir(parents=True)
        cols: dict[str, list[float]] = {f: [] for f in FIELDS}
        prev = NAN
        for s in SESS:
            if s in rows:
                o, h, lo, c, v = rows[s]
                vals = dict(open=o, high=h, low=lo, close=c, volume=v, factor=1.0, change=(c / prev - 1) if prev == prev else 0.0)
                prev = c
            else:
                vals = {f: NAN for f in FIELDS}
                vals["factor"] = 1.0
            for f in FIELDS:
                cols[f].append(vals[f])
        for f in FIELDS:   # qlib bin format: float32 [start_calendar_index, v0, v1, ...]
            np.hstack([[0], np.array(cols[f])]).astype("<f").tofile(d / f"{f}.day.bin")
    (root / "instruments" / "all.txt").write_text("\n".join(lines) + "\n")


def init_qlib(fx: dict, tmp: list[Path]) -> None:
    series = {}
    for inst, rows in fx["series"].items():
        series[inst] = {s: rows["constant"] for s in SESS} if "constant" in rows else rows
    root = Path(tempfile.mkdtemp(prefix="qlibfx_"))
    shutil.rmtree(root)
    tmp.append(root)
    write_provider(root, series)
    qlib.init(provider_uri=str(root), region="us", expression_cache=None, dataset_cache=None, kernels=1,
              logging_level="ERROR", clear_mem_cache=True)


# ===================================================================== ADAPTATIONS (each one is counted by loc())
class LaggedCashPosition(Position):
    """Adaptation `lagged_cash`: T+n cash settlement. Qlib's only mechanism, settle_start('cash'), releases proceeds at the end of
    the SAME step; there is no calendar-aware lag. Override _sell_stock and queue proceeds on a dated settlement session."""

    def __init__(self, cash=0, position_dict={}, lag=2, sessions=SESS):
        super().__init__(cash=cash, position_dict=position_dict)
        self.lag, self.sessions, self.pending, self.today = lag, sessions, defaultdict(float), None

    def _sell_stock(self, stock_id, trade_val, cost, trade_price):
        cash_before = self.position["cash"]
        super()._sell_stock(stock_id, trade_val, cost, trade_price)        # parent credits cash at once (ST_NO)
        self.position["cash"] = cash_before                                # undo; queue on the settlement session instead
        due = "UNKNOWN" if self.lag is None else self.sessions[self.sessions.index(self.today) + self.lag]   # never assume T+2
        self.pending[due] += trade_val - cost

    def release(self, session):
        self.today = session
        self.position["cash"] += self.pending.pop(session, 0.0)


class BasisLedgerMixin:
    """Adaptation `basis_ledger`: average cost, realized P&L and fee totals, which Qlib's Position does not track (it stores
    amount / last close price / weight / count). Fees enter buy basis and reduce sale proceeds, as in ledger/book.py."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.basis = {k: v["amount"] * v["price"] for k, v in self.position.items() if isinstance(v, dict) and v.get("price") is not None}
        self.realized, self.fees_total = 0.0, 0.0

    def _buy_stock(self, stock_id, trade_val, cost, trade_price):
        self.basis[stock_id] = self.basis.get(stock_id, 0.0) + trade_val + cost
        self.fees_total += cost
        super()._buy_stock(stock_id, trade_val, cost, trade_price)

    def _sell_stock(self, stock_id, trade_val, cost, trade_price):
        sold = trade_val / trade_price
        removed = self.basis[stock_id] * sold / self.position[stock_id]["amount"]
        self.realized += trade_val - cost - removed
        self.basis[stock_id] -= removed
        self.fees_total += cost
        super()._sell_stock(stock_id, trade_val, cost, trade_price)
        if stock_id not in self.position:
            self.basis.pop(stock_id, None)


class CorporateActionApplier:
    """Adaptation `event_wrapper`: Qlib has no corporate-action, dividend or receivable concept. This applies dated events to a
    BasisLedgerMixin position at the start of a session (holders at the ex-date open are entitled): share adjustment with optional
    cash in lieu (else fractions kept + flag), dividend entitlement -> receivable -> payment into cash, and cash fees."""

    def __init__(self, events, position):
        self.ev, self.pos, self.receivables, self.dividend_income, self.warnings = events, position, [], 0.0, []

    @property
    def receivables_total(self):
        return sum(r[1] for r in self.receivables)

    def apply(self, session):
        p = self.pos
        for e in self.ev:
            sid = e.get("stock", "SEC_A")
            held = p.position.get(sid)
            if e["type"] == "split" and e["date"] == session and held:
                new = held["amount"] * e["factor"]
                whole = math.floor(new + 1e-9)
                frac = new - whole
                if "cash_in_lieu" in e and frac > 1e-9:
                    removed = p.basis[sid] * frac / new
                    p.realized += e["cash_in_lieu"] - removed
                    p.basis[sid] -= removed
                    p.position["cash"] += e["cash_in_lieu"]
                    held["amount"] = whole
                else:
                    held["amount"] = new
                    if frac > 1e-9:
                        self.warnings.append("FRACTIONAL_SHARES_UNRESOLVED")
            elif e["type"] == "dividend" and e["ex_date"] == session and held:
                self.receivables.append([e["pay_date"], held["amount"] * e["cash_per_share"]])
            elif e["type"] == "fee" and e["date"] == session:
                p.position["cash"] -= e["amount"]
                p.fees_total += e["amount"]
        for r in [r for r in self.receivables if r[0] == session]:        # payment: receivable -> cash
            p.position["cash"] += r[1]
            self.dividend_income += r[1]
            self.receivables.remove(r)


def _q2(x: Decimal) -> Decimal:
    return x.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class ComponentCostExchange(Exchange):
    """Adaptation `cost_components`: Qlib costs one combined rate with ONE min_cost. Call the parent (volume clip, lot rounding, cash
    clipping use the combined rate) and then re-cost the fill per component, each rounded half-up to the piastre:
    commission = max(rate x value, min) + exchange fee + tax. Cash clipping inside the parent still uses the combined rate."""

    def __init__(self, *a, fee_rules, **kw):
        self.fee_rules = fee_rules
        super().__init__(*a, **kw)

    def _fee(self, value, direction):
        r, v = self.fee_rules, Decimal(repr(round(float(value), 6)))
        comm = max(v * Decimal(str(r["commission"]["rate"])), Decimal(str(r["commission"]["min"])))
        tax = r["tax"]["buy" if direction == Order.BUY else "sell"]
        return _q2(comm) + _q2(v * Decimal(str(r["exchange_fee"]))) + _q2(v * Decimal(str(tax)))

    def _calc_trade_info_by_order(self, order, position, dealt_order_amount):
        price, val, cost = super()._calc_trade_info_by_order(order, position, dealt_order_amount)
        return price, val, (float(self._fee(val, order.direction)) if val > 1e-5 else 0.0)


class ComponentCashClipExchange(ComponentCostExchange):
    """Adaptation `cash_clip`: the parent's buy-side cash clipping (_get_buy_amount_by_cash_limit) assumes the combined rate, so with
    per-component fees it can deal a quantity whose true cost exceeds cash (negative cash). Replace it with the largest whole-share
    amount whose notional + component fees fit in cash; the parent then floors to the lot."""

    def _get_buy_amount_by_cash_limit(self, trade_price, cash, cost_ratio):
        fits = lambda n: Decimal(repr(round(n * float(trade_price), 6))) + self._fee(n * float(trade_price), Order.BUY) <= Decimal(repr(round(cash, 6)))  # noqa: E731
        lo, hi = 0, int(cash / float(trade_price)) + 1
        while lo < hi - 1:
            mid = (lo + hi) // 2
            lo, hi = (mid, hi) if fits(mid) else (lo, mid)
        return float(lo)


def unknown_rule_gate(rules):
    """Adaptation `rule_gate`: Qlib applies its own default costs (0.0015 / 0.0025 / min 5.0) when none are passed. Refuse to trade
    when a required rule is unknown. This is a RuleBook in miniature, i.e. logic we keep outside Qlib anyway."""
    names = {"commission": "COMMISSION", "exchange_fee": "EXCHANGE_FEE", "tax": "TAX", "lot": "LOT_SIZE", "participation_cap": "MAX_PARTICIPATION"}
    for key, name in names.items():
        if rules.get(key) is None:
            return name
    return None


def make_settle_step_hook(pos):
    """Adaptation `settle_start_cash` (documented Qlib mechanism): wrap every session in settle_start('cash') / settle_commit()."""
    state = {"open": False}

    def begin(session):
        if state["open"]:
            pos.settle_commit()
        pos.settle_start("cash")
        state["open"] = True

    def finish():
        if state["open"]:
            pos.settle_commit()
    return begin, finish


def run_orders(orders, ex, acct, *, mode, max_wait=5, carry=0, begin=None, end=None, blocked=None):
    """Adaptations `driver_basic` / `driver_eligibility`: Qlib executes an Order only inside its [start_time, end_time] step and has no
    order lifecycle. This driver submits each order at sessions strictly after its signal session, waits for an eligible session
    (up to max_wait), re-submits the remainder for `carry` more sessions, then expires it. mode='basic': an attempt counts only if
    something dealt (what a naive loop sees). mode='eligibility': eligible = tradable per Exchange.check_order AND volume > 0, so a
    zero-fill caused by cash/cap still counts as an attempt (the narrow replay's semantics). `oneshot` (the default configuration)
    is mode='basic' with max_wait=1, carry=0."""
    live = [dict(id=i["id"], stock=i["stock"], side=i["side"], sig=i["signal"], rem=float(i["amount"]), waited=0, attempted=False,
                 carry=0, done=False) for i in orders]
    fills, rej = [], []

    def wait(o, why):
        o["waited"] += 1
        if o["waited"] >= max_wait:
            o["done"] = True
            rej.append([o["id"], f"no eligible session within {max_wait} sessions: {why}"])
    snaps = {}
    for s in SESS:
        ts = pd.Timestamp(s)
        if begin:
            begin(s)
        dealt = defaultdict(float)
        for o in live:
            if o["done"] or s <= o["sig"]:
                continue
            if blocked:
                o["done"] = True
                rej.append([o["id"], f"unknown rule: {blocked}"])
                continue
            if o["attempted"]:
                if o["carry"] <= 0:
                    o["done"] = True
                    rej.append([o["id"], f"expired remainder {o['rem']:g}"])
                    continue
                o["carry"] -= 1
            q = Order(o["stock"], o["rem"], Order.BUY if o["side"] == "BUY" else Order.SELL, ts, ts)
            if mode == "eligibility":
                vol = ex.get_volume(o["stock"], ts, ts)
                if not (ex.check_order(q) and vol is not None and vol == vol and vol > 0):
                    wait(o, "suspended, limit-locked or zero volume")
                    continue
            _, cost, px = ex.deal_order(q, trade_account=acct, dealt_order_amount=dealt)
            if mode == "basic" and q.deal_amount <= 0:
                wait(o, "nothing dealt")
                continue
            if not o["attempted"]:
                o["attempted"], o["carry"] = True, carry
            if q.deal_amount > 0:
                fills.append([o["id"], s, float(q.deal_amount), float(px), round(float(cost), 2)])
                o["rem"] -= q.deal_amount
            if o["rem"] <= 1e-9:
                o["done"] = True
            elif o["carry"] <= 0:
                o["done"] = True
                rej.append([o["id"], f"expired remainder {o['rem']:g}"])
        if end:
            snaps[s] = end(s)
    for o in live:
        if not o["done"]:
            rej.append([o["id"], f"no eligible session in data (ends {SESS[-1]}); unfilled {o['rem']:g}"])
    return fills, rej, snaps


ADAPT_DESC = {
    "driver_basic": ("code", "order driver: wait / carry / expire; attempt = something dealt", run_orders),
    "driver_eligibility": ("code", "order driver with Exchange.check_order + volume>0 eligibility", run_orders),
    "volume_threshold": ("config", "Exchange(volume_threshold=('current', 'cap * $volume'))", None),
    "limit_threshold": ("config", "Exchange(limit_threshold=<PRICE_LIMIT fraction>)", None),
    "settle_start_cash": ("config", "documented Position.settle_start('cash') around every session", make_settle_step_hook),
    "lagged_cash": ("code", "Position subclass: T+n dated cash queue", LaggedCashPosition),
    "cost_components": ("code", "Exchange subclass: per-component fees with commission minimum, piastre rounding", ComponentCostExchange),
    "cash_clip": ("code", "Exchange subclass: buy cash clipping with per-component fees (extends cost_components)", ComponentCashClipExchange),
    "basis_ledger": ("code", "Position mixin: average cost, realized P&L, fee totals", BasisLedgerMixin),
    "event_wrapper": ("code", "wrapper applying split / dividend / fee events (receivable -> cash)", CorporateActionApplier),
    "rule_gate": ("code", "refuse to trade when a required rule is unknown", unknown_rule_gate),
}


def loc(obj) -> int:
    """Non-blank, non-comment, non-docstring source lines of a function/class."""
    src = textwrap.dedent(inspect.getsource(obj))
    skip: set[int] = set()
    for n in ast.walk(ast.parse(src)):
        if isinstance(n, (ast.FunctionDef, ast.ClassDef)) and n.body and isinstance(n.body[0], ast.Expr) \
                and isinstance(n.body[0].value, ast.Constant) and isinstance(n.body[0].value.value, str):
            skip.update(range(n.body[0].lineno, n.body[0].end_lineno + 1))
    return sum(1 for i, ln in enumerate(src.splitlines(), 1) if ln.strip() and not ln.strip().startswith("#") and i not in skip)


def adaptation_loc(names) -> dict[str, int]:
    return {n: (loc(ADAPT_DESC[n][2]) if ADAPT_DESC[n][2] else 1) for n in sorted(set(names)) if n in ADAPT_DESC}


# ===================================================================== running one configuration
def snapshot(session, pos, ex, applier):
    ts = pd.Timestamp(session)
    shares = {k: float(v["amount"]) for k, v in pos.position.items() if isinstance(v, dict)}
    snap = {"shares": shares, "available_cash": float(pos.get_cash())}
    pending = float(sum(v for k, v in pos.pending.items() if k != "UNKNOWN")) if hasattr(pos, "pending") else None
    if pending is not None:
        snap["pending_in"] = pending
        snap["unknown_settlement_in"] = float(pos.pending.get("UNKNOWN", 0.0))
    if hasattr(pos, "basis"):
        snap.update(cost_basis={k: float(v) for k, v in pos.basis.items()}, realized_pnl=float(pos.realized), fees_total=float(pos.fees_total),
                    avg_cost={k: float(pos.basis[k] / shares[k]) for k in pos.basis if shares.get(k)})
    if applier:
        snap.update(receivables_total=float(applier.receivables_total), dividend_income=float(applier.dividend_income), warnings=list(applier.warnings))
    equity = snap["available_cash"] + (pending or 0.0) + snap.get("unknown_settlement_in", 0.0)
    for k, v in pos.position.items():
        if isinstance(v, dict):
            c = ex.get_close(k, ts, ts)
            equity += v["amount"] * (float(c) if c is not None and c == c else float(v.get("price") or 0.0))
    snap["equity"] = float(equity)
    return snap


def run_config(fx: dict, adapt: list[str], tmp: list[Path]) -> dict:
    names = list(dict.fromkeys(list(fx.get("base_adaptations", [])) + list(adapt)))
    A = set(names)
    init_qlib(fx, tmp)
    rules = fx["rules"]
    if fx.get("qlib_costs"):
        costs = dict(fx["qlib_costs"])
    elif rules.get("commission"):
        c, x, t = rules["commission"], rules["exchange_fee"], rules["tax"]
        costs = dict(open_cost=c["rate"] + x + t["buy"], close_cost=c["rate"] + x + t["sell"], min_cost=c["min"])
    else:
        costs = {}                                               # unknown commission: Qlib's own defaults apply
    kw = dict(freq="day", start_time=SESS[0], end_time=SESS[-1], codes=["SEC_A", "SEC_B"], deal_price=fx.get("price_basis", "open"),
              trade_unit=rules.get("lot"), limit_threshold=None, **costs)
    if "volume_threshold" in A:
        kw["volume_threshold"] = ("current", f"{rules['participation_cap']} * $volume")
    if "limit_threshold" in A:
        kw["limit_threshold"] = rules["price_limit"]
    if "cost_components" in A:
        kw["fee_rules"] = rules
    ex = (ComponentCashClipExchange if "cash_clip" in A else ComponentCostExchange if "cost_components" in A else Exchange)(**kw)
    bases = ([BasisLedgerMixin] if "basis_ledger" in A else []) + [LaggedCashPosition if "lagged_cash" in A else Position]
    PosCls = type("AdaptedPosition", tuple(bases), {}) if len(bases) > 1 else bases[0]
    init = fx["initial"]
    acct = Account(init_cash=init["cash"], position_dict=copy.deepcopy(init["positions"]), port_metr_enabled=False)
    pkw = dict(lag=rules.get("settlement_lag_sessions")) if "lagged_cash" in A else {}
    acct.current_position = PosCls(cash=init["cash"], position_dict=copy.deepcopy(init["positions"]), **pkw)
    pos = acct.current_position
    applier = CorporateActionApplier(fx["events"], pos) if "event_wrapper" in A and fx.get("events") else None
    settle_begin = settle_finish = None
    if "settle_start_cash" in A:
        settle_begin, settle_finish = make_settle_step_hook(pos)

    def begin(s):
        if hasattr(pos, "release"):
            pos.release(s)
        if settle_begin:
            settle_begin(s)
        if applier:
            applier.apply(s)
    drv = fx.get("driver", {})
    mode = "eligibility" if "driver_eligibility" in A else "basic"
    oneshot = not ({"driver_basic", "driver_eligibility"} & A)
    fills, rej, snaps = run_orders(fx["orders"], ex, acct, mode=mode, max_wait=1 if oneshot else drv.get("max_wait", 5),
                                   carry=0 if oneshot else drv.get("carry", 0), begin=begin,
                                   end=lambda s: snapshot(s, pos, ex, applier),
                                   blocked=unknown_rule_gate(rules) if "rule_gate" in A else None)
    if settle_finish:
        settle_finish()
    return dict(adaptations=names, exchange_kwargs={k: str(v) for k, v in kw.items() if k not in ("fee_rules",)},
                exchange_class=type(ex).__name__, position_class="+".join(c.__name__ for c in bases), driver="oneshot" if oneshot else mode,
                observed=dict(fills=fills, rejections=rej, final=snaps[SESS[-1]], at=snaps))


# ===================================================================== comparison
MISSING = object()


def compare(exp, got, path, rows):
    if isinstance(exp, dict):
        for k, v in exp.items():
            compare(v, got.get(k, MISSING) if isinstance(got, dict) else MISSING, f"{path}.{k}" if path else k, rows)
    elif isinstance(exp, list):
        if not isinstance(got, list) or len(got) != len(exp):
            rows.append(dict(path=path, expected=exp, got=None if got is MISSING else got, status="absent" if got is MISSING else "mismatch"))
        else:
            for i, (e, g) in enumerate(zip(exp, got)):
                compare(e, g, f"{path}[{i}]", rows)
    elif exp is None:
        pass                                                      # wildcard
    else:
        if got is MISSING:
            status = "absent"
        elif isinstance(exp, str):
            status = "match" if isinstance(got, str) and got.startswith(exp) else "mismatch"
        else:
            status = "match" if isinstance(got, (int, float)) and abs(float(got) - float(exp)) <= TOL else "mismatch"
        rows.append(dict(path=path, expected=exp, got=None if got is MISSING else got, status=status))


def evaluate(expected, observed):
    rows: list[dict] = []
    compare(expected, observed, "", rows)
    bad = [r for r in rows if r["status"] != "match"]
    return dict(match=not bad, n_checks=len(rows), mismatches=bad)


def classify(default_ok, adapted_ok, names) -> str:
    if default_ok:
        return "matches by default"
    if not adapted_ok:
        return "persisted after adaptation"
    code = [n for n in names if ADAPT_DESC[n][0] == "code"]
    return "matches after adaptation" if code else "default-engine limitation (resolved by documented config)"


# ===================================================================== executor-loop smoke (documented backtest loop)
def loop_smoke(fx, tmp, direct_cash) -> dict:
    from qlib.backtest import backtest_loop
    from qlib.backtest.decision import TradeDecisionWO
    from qlib.backtest.executor import SimulatorExecutor
    from qlib.backtest.utils import CommonInfrastructure
    from qlib.strategy.base import BaseStrategy
    init_qlib(fx, tmp)
    rules = fx["rules"]
    c, x, t = rules["commission"], rules["exchange_fee"], rules["tax"]
    ex = Exchange(freq="day", start_time=SESS[0], end_time=SESS[-1], codes=["SEC_A", "SEC_B"], deal_price="open", trade_unit=rules["lot"],
                  limit_threshold=None, open_cost=c["rate"] + x + t["buy"], close_cost=c["rate"] + x + t["sell"], min_cost=c["min"])
    order = fx["orders"][0]

    class Strat(BaseStrategy):
        def generate_trade_decision(self, execute_result=None):
            ts, _ = self.trade_calendar.get_step_time()
            if SESS.index(ts.strftime("%Y-%m-%d")) == SESS.index(order["signal"]) + 1:
                return TradeDecisionWO([Order(order["stock"], order["amount"], Order.BUY, ts, ts)], self)
            return TradeDecisionWO([], self)
    acct = Account(init_cash=fx["initial"]["cash"], port_metr_enabled=True,
                   benchmark_config={"benchmark": "SEC_B", "start_time": SESS[0], "end_time": SESS[-1]})
    infra = CommonInfrastructure(trade_account=acct, trade_exchange=ex)
    sim = SimulatorExecutor(time_per_step="day", generate_portfolio_metrics=True, verbose=False, common_infra=infra)
    strat = Strat(common_infra=infra)
    strat.reset_common_infra(infra)
    sim.reset(start_time=SESS[0], end_time=SESS[-2], common_infra=infra)      # the loop needs one calendar row beyond end_time
    strat.reset(level_infra=sim.get_level_infra())
    for _ in backtest_loop(SESS[0], SESS[-2], strat, sim):
        pass
    pos = acct.current_position
    return dict(ran=True, shares=float(pos.get_stock_amount(order["stock"])), cash=float(pos.get_cash()), cash_equals_direct_driver=abs(float(pos.get_cash()) - direct_cash) <= 1e-9)


# ===================================================================== narrow replay (pytest, project venv)
def narrow_replay_run() -> dict:
    repo = HERE.parent.parent
    py = os.environ.get("NARROW_PYTHON", str(repo / ".venv" / "bin" / "python"))
    if not Path(py).exists():
        return dict(ran=False, reason=f"{py} not found (set NARROW_PYTHON)")
    cmd = [py, "-m", "pytest", "tests/invariants/test_execution_replay.py", "tests/invariants/test_ledger_book.py", "-o", "addopts=", "-p", "no:cacheprovider", "-v"]
    p = subprocess.run(cmd, cwd=repo, capture_output=True, text=True, timeout=600)
    lines = [ln for ln in p.stdout.splitlines() if ln.strip()]
    outcomes = [ln.split("::")[1].split()[0] + " " + next(w for w in ("PASSED", "FAILED", "ERROR") if w in ln) for ln in lines
                if "::" in ln and any(w in ln for w in ("PASSED", "FAILED", "ERROR"))]
    probe = subprocess.run([py, str(HERE / "narrow_probe.py")], cwd=repo, capture_output=True, text=True, timeout=600)
    return dict(ran=True, command=" ".join(cmd[1:]), returncode=p.returncode, summary=lines[-1] if lines else "", tests=outcomes,
                probe_fx16=json.loads(probe.stdout) if probe.returncode == 0 and probe.stdout.strip() else dict(error=probe.stderr[-300:]))


def main() -> int:
    tmp: list[Path] = []
    paths = sorted(FIX.glob("fx*.json"))
    fixtures = [json.loads(p.read_text()) for p in paths]
    fname = {f["fixture_id"]: p.name for f, p in zip(fixtures, paths)}
    out = []
    for fx in fixtures:
        variants = {}
        for vname, adapt in fx["variants"].items():
            run = run_config(fx, adapt, tmp)
            ev = evaluate(fx["expected"], run["observed"])
            keep = set(fx["expected"].get("at", {}))
            run["observed"]["at"] = {k: v for k, v in run["observed"]["at"].items() if k in keep}   # keep results.json small
            variants[vname] = dict(adaptations=run["adaptations"], adaptation_loc=adaptation_loc(run["adaptations"]),
                                   exchange_class=run["exchange_class"], position_class=run["position_class"], driver=run["driver"],
                                   exchange_kwargs=run["exchange_kwargs"], observed=run["observed"], **ev)
        d, a = variants["default"], variants[fx["adapted_variant"]]
        extra = [n for n in a["adaptations"] if n not in fx.get("base_adaptations", [])]
        out.append(dict(
            fixture_id=fx["fixture_id"], fixture_file=f"fixtures/{fname[fx['fixture_id']]}", title=fx["title"],
            origin=fx["origin"], narrow_source_test=fx["source_test"], expected=fx["expected"],
            base_adaptations=fx.get("base_adaptations", []),
            qlib_default=dict(config=dict(adaptations=d["adaptations"]), exchange_kwargs=d["exchange_kwargs"],
                              driver=d["driver"], observed=d["observed"], match=d["match"], mismatches=d["mismatches"]),
            qlib_adapted=dict(variant=fx["adapted_variant"], adaptations_beyond_base=extra, adaptation_loc={n: a["adaptation_loc"][n] for n in extra},
                              loc_total=sum(a["adaptation_loc"][n] for n in extra),
                              description={n: ADAPT_DESC[n][1] for n in extra}, exchange_class=a["exchange_class"], position_class=a["position_class"],
                              driver=a["driver"], observed=a["observed"], match=a["match"], mismatches=a["mismatches"]),
            variants={k: dict(adaptations=v["adaptations"], match=v["match"], failing_paths=[m["path"] for m in v["mismatches"]],
                              observed_fills=v["observed"]["fills"], observed_rejections=v["observed"]["rejections"],
                              observed_final_available_cash=v["observed"]["final"]["available_cash"]) for k, v in variants.items()},
            match_default=d["match"], match_adapted=a["match"],
            classification=classify(d["match"], a["match"], extra)))
    fx1 = next(f for f in fixtures if f["fixture_id"] == "FX-01")
    smoke = loop_smoke(fx1, tmp, run_config(fx1, [], tmp)["observed"]["final"]["available_cash"])
    narrow = narrow_replay_run()
    for r in out:   # tests that exist in the narrow suite are cited; the one derived fixture is checked by running the narrow replay itself
        if r["fixture_id"] == "FX-16" and "probe_fx16" in narrow:
            r["narrow_replay"] = dict(how="narrow_probe.py (egxlab simulate)", observed=narrow["probe_fx16"], **evaluate(r["expected"], narrow["probe_fx16"]))
        else:
            r["narrow_replay"] = dict(how="pytest: expected values are the assertions of the cited test", test_passes=any(
                r["narrow_source_test"].split("::")[1] + " PASSED" == o for o in narrow.get("tests", [])))
    lock = HERE / "requirements-qlib.lock.txt"
    res = dict(
        environment=dict(python=sys.version.split()[0], qlib=qlib.__version__, pandas=pd.__version__, numpy=np.__version__, **PINNED,
                         lock_file="requirements-qlib.lock.txt", lock_sha256=hashlib.sha256(lock.read_bytes()).hexdigest() if lock.exists() else None),
        comparison_rules=f"Qlib floats vs Decimal expectations: absolute tolerance {TOL}; None in expected = wildcard; strings compared by prefix",
        narrow_replay=dict(narrow, probe_fx16=None), executor_loop_smoke=smoke,
        adaptation_registry={k: dict(kind=v[0], description=v[1], loc=adaptation_loc([k]).get(k)) for k, v in ADAPT_DESC.items()},
        scenarios=out)
    (HERE / "results.json").write_text(json.dumps(res, indent=1, default=str) + "\n")
    for p in tmp:
        shutil.rmtree(p, ignore_errors=True)
    for r in out:
        print(f"{r['fixture_id']:7s} default={'ok ' if r['match_default'] else 'NO '} adapted={'ok ' if r['match_adapted'] else 'NO '} "
              f"loc={r['qlib_adapted']['loc_total']:3d}  {r['classification']}")
    print("narrow:", res["narrow_replay"].get("summary"), "| loop smoke:", smoke)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
