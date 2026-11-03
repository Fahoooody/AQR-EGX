"""T-034 independent verification of ``egxlab.quant.orderbook`` (``lob-sim/1``, catalogue QR-B10).

Synthetic data only. No expected value is taken from engine output: the matching core is compared with a plain-Python,
list-based, O(n^2) reference matcher (``RefBook``) written in this file from the docstring rules, hand-worked books, and
declared-criteria simulations (scipy.stats only as a reference distribution).

Source position (frozen before comparing with engine output; see docs/tasks/T-034-*.md and the conformance record):
  Neither the docstring, SPEC nor limitations cite a paper. P025 Cont-Stoikov-Talreja 2010 is link-only in the register
  and P026 Cont-Kukanov-Stoikov (order-flow imbalance) is on disk; neither defines FIFO matching and the engine
  computes no order-flow imbalance or queueing intensities. PAPER CONFORMANCE: NOT APPLICABLE. The generator
  (Poisson arrivals, 1 + Poisson(1.5) tick offsets, 0.25 crossing share, fair side) is a declared AQR construction and is
  verified for what it declares, not against a paper.

Claim -> test map
  M1 price-time priority, walking, partial fills     test_hand_*, test_differential_*, test_mutant_*
  M2 market remainder IOC, counted separately         test_market_remainder_*, test_differential_*
  M3 expiry inclusive, never filled                   test_expiry_*, test_differential_*
  M4 every docstring refusal raises ValueError        test_refusal_*
  M5 Decimal tick / lot conversion                    test_decimal_*
  M6 conservation, read from the book                 test_conservation_*
  G1 seed reproducibility                             test_generator_seed_*
  G2 Poisson arrival rate (declared band)             test_generator_arrival_*
  G3 offset 1+Poisson(1.5), crossing 0.25, side 0.5   test_generator_offsets_*
  G4 initial price stated vs derived                  test_initial_price_*
  G5 no future closes                                 test_no_future_closes_*
  G6 driver stream replayed through the reference     test_driver_stream_*
  R  registry, labels, units, limitations             test_registry_*, test_summary_*
  Causality control that passes: test_causality_availability_* (blanking later closes of the reference security).
  Defects (strict xfail, asserting the correct behaviour): DEFECT-1 generator cancels an order that expires at the same
  event (REFUSED); DEFECT-2 reference security chosen with look-ahead (causality, MEDIUM); DEFECT-3 a refused cancel of a
  non-resting order still moves the clock and expires orders (LOW); DEFECT-4 summary lot/share quantities carry no unit
  (LOW, presentation).  Wording finding without a test: the docstring says limit offsets are 'behind the touch' and that a
  'through' order 'crosses'; the code measures offsets from the LAST TRADED PRICE and 15.3 % of limit orders trade on
  arrival (review probe P5), so 'crosses' is inaccurate (wording fix in the repair).

Declared simulation criteria (all tests use fixed seeds, so the verdict is deterministic; the false-alarm rate is the
probability that a correct engine would breach the band for an unlucky seed):
  G2 mean per session within 4.5 standard errors (two-sided 6.8e-6), variance/mean within 4.5 sd of the chi-square
     dispersion index; Poisson pmf chi-square at alpha 1e-4.  G3 chi-square at alpha 1e-4, proportions within 4.5 sd.
  Budget: 4 tests at 1e-4 (two pmf chi-squares, offsets chi-square, Mann-Whitney) + 11 at 6.8e-6 (8 arrival checks, offset
  mean, through share, side share) -> family-wise false-alarm rate about 4.8e-4. Offsets chi-square bins are 0..6 and 7+.
"""
from __future__ import annotations

import copy
import dataclasses
import math
import random
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any

import numpy as np
import pandas as pd
import pytest
from scipy import stats as sps

from egxlab.quant import orderbook as OB
from egxlab.quant.experiments import QuantHome
from egxlab.quant.panel import ResearchPanel, synthetic_panel
from egxlab.quant.workbench import ENGINES, load_engines, run_experiment, validate_params


# ============================================================================== the independent reference matcher
class RefBook:
    """Obviously-correct reference: every order ever seen sits in one list; every question is answered by scanning it.
    Prices are integer ticks, quantities integer lots, converted with exact Decimal division (not round-then-multiply)."""

    def __init__(self, tick: float, lot: int) -> None:
        self.tick, self.lot = Decimal(str(tick)), lot
        self.orders: list[dict[str, Any]] = []
        self.last: int | None = None
        self.seq = 0
        self.fills: list[tuple] = []
        self.cancelled: list[tuple] = []
        self.expired: list[tuple] = []
        self.submitted = self.unfilled_mkt = self.cancel_explicit = self.expired_lots = 0

    def _find(self, oid: str) -> dict[str, Any] | None:
        return next((o for o in self.orders if o["id"] == oid), None)

    def _lots(self, q: Any) -> int:
        d = Decimal(str(q)) / self.lot
        if d != d.to_integral_value() or d <= 0:
            raise ValueError("quantity off the lot grid or not positive")
        return int(d)

    def _ticks(self, price: Any) -> int:
        d = Decimal(str(price)) / self.tick
        if d != d.to_integral_value():
            raise ValueError("price off the tick grid")
        return int(d)

    def _adv(self, t: int) -> None:
        if self.last is not None and t < self.last:
            raise ValueError("time goes backwards")
        due = sorted((o for o in self.orders if o["status"] == "RESTING" and o["expiry"] is not None and o["expiry"] <= t),
                     key=lambda o: (o["expiry"], o["seq"]))
        for o in due:
            o["status"] = "EXPIRED"
            self.expired_lots += o["rem"]
            self.expired.append((o["id"], t, o["rem"]))
        self.last = t

    def submit(self, *, order_id, side, quantity, time, price=None, price_ticks=None, kind="LIMIT", expiry=None,
               max_levels=0):
        if side not in ("BUY", "SELL") or kind not in ("LIMIT", "MARKET"):
            raise ValueError("bad side or kind")
        if self._find(order_id) is not None:
            raise ValueError("duplicate id")
        lots = self._lots(quantity)
        if max_levels < 0:
            raise ValueError("max_levels")
        if kind == "MARKET":
            if price is not None or price_ticks is not None or expiry is not None:
                raise ValueError("market order carries price or expiry")
            px = None
        else:
            if (price is None) == (price_ticks is None):
                raise ValueError("exactly one of price / price_ticks")
            px = self._ticks(price) if price_ticks is None else price_ticks
            if px <= 0:
                raise ValueError("non-positive price")
            if expiry is not None and expiry <= time:
                raise ValueError("expiry not after arrival")
        self._adv(time)
        self.seq += 1
        o = {"id": order_id, "side": side, "px": px, "qty": lots, "rem": lots, "seq": self.seq, "time": time,
             "expiry": expiry, "status": "NEW", "kind": kind}
        self.orders.append(o)
        self.submitted += lots
        n_fill0 = len(self.fills)
        # candidates: opposite-side resting orders, best price first, then earliest arrival
        opp = [x for x in self.orders if x["status"] == "RESTING" and x["side"] != side]
        opp.sort(key=lambda x: ((x["px"] if side == "BUY" else -x["px"]), x["seq"]))
        prices_seen: list[int] = []
        for x in opp:
            if o["rem"] == 0:
                break
            if px is not None and ((side == "BUY" and x["px"] > px) or (side == "SELL" and x["px"] < px)):
                break
            if x["px"] not in prices_seen:
                if max_levels and len(prices_seen) >= max_levels:
                    break
                prices_seen.append(x["px"])
            q = min(o["rem"], x["rem"])
            self.fills.append((len(self.fills) + 1, time, x["px"], q, side, order_id, x["id"]))
            o["rem"] -= q
            x["rem"] -= q
            if x["rem"] == 0:
                x["status"] = "FILLED"
        if o["rem"] == 0:
            o["status"] = "FILLED"
        elif kind == "MARKET":
            o["status"] = "UNFILLED"
            self.unfilled_mkt += o["rem"]
        else:
            o["status"] = "RESTING"
        return (o["status"], lots - o["rem"], o["rem"], len(prices_seen), tuple(self.fills[n_fill0:]))

    def would_refuse_nonresting(self, order_id: str, time: int) -> bool:
        """True when a cancel at ``time`` would be refused only because the order is not live then (filled, cancelled,
        expired, or reaching its expiry at ``time``). Written from the docstring rule, not from the engine: the previous
        version of this class MIRRORED the engine and moved the clock before refusing (see DEFECT-3)."""
        o = self._find(order_id)
        if o is None or time < o["time"] or (self.last is not None and time < self.last):
            return False
        return o["status"] != "RESTING" or (o["expiry"] is not None and o["expiry"] <= time)

    def cancel(self, order_id, *, time):
        o = self._find(order_id)
        if o is None:
            raise ValueError("unknown id")
        if time < o["time"]:
            raise ValueError("cancel before arrival")
        if self.would_refuse_nonresting(order_id, time):      # a refusal leaves the book unchanged (as every other one)
            raise ValueError("not resting")
        if self.last is not None and time < self.last:
            raise ValueError("time goes backwards")
        self._adv(time)
        o["status"] = "CANCELLED"
        self.cancel_explicit += o["rem"]
        self.cancelled.append((order_id, time, o["rem"]))
        return ("CANCELLED", o["rem"])

    # ----- comparable views
    def book(self) -> dict[str, dict[int, list[tuple[str, int]]]]:
        out: dict[str, dict[int, list[tuple[str, int]]]] = {"BUY": {}, "SELL": {}}
        for o in sorted((x for x in self.orders if x["status"] == "RESTING"), key=lambda x: x["seq"]):
            out[o["side"]].setdefault(o["px"], []).append((o["id"], o["rem"]))
        return out

    def counters(self) -> dict[str, int]:
        resting = sum(o["rem"] for o in self.orders if o["status"] == "RESTING")
        return {"submitted": self.submitted, "filled": 2 * sum(f[3] for f in self.fills),
                "cancelled": self.cancel_explicit + self.unfilled_mkt, "unfilled_mkt": self.unfilled_mkt,
                "expired": self.expired_lots, "resting": resting}


def engine_view(b: OB.OrderBook) -> dict[str, Any]:
    book = {"BUY": {p: [(o.order_id, o.remaining_lots) for o in lv] for p, lv in b.bids.items()},
            "SELL": {p: [(o.order_id, o.remaining_lots) for o in lv] for p, lv in b.asks.items()}}
    return {"fills": [(f.seq, f.time, f.price_ticks, f.quantity_lots, f.aggressor_side, f.aggressor_order_id,
                       f.passive_order_id) for f in b.fills],
            "book": book, "cancelled": [(c["order_id"], c["time"], c["lots"]) for c in b.cancelled],
            "expired": [(c["order_id"], c["time"], c["lots"]) for c in b.expired],
            "counters": {"submitted": b.total_submitted, "filled": b.total_filled, "cancelled": b.total_cancelled,
                         "unfilled_mkt": b.total_unfilled_market_lots, "expired": b.total_expired,
                         "resting": b.total_resting}}


def ref_view(r: RefBook) -> dict[str, Any]:
    return {"fills": list(r.fills), "book": r.book(), "cancelled": list(r.cancelled), "expired": list(r.expired),
            "counters": r.counters()}


# ================================================================================================ random event streams
def make_stream(seed: int, n: int = 250) -> tuple[float, int, list[tuple[str, dict[str, Any]]]]:
    """A seeded stream of valid and invalid events built with ``random.Random`` (independent of numpy / the engine)."""
    r = random.Random(seed)
    tick, lot = r.choice([(0.01, 1), (0.05, 10), (0.25, 1), (0.01, 100)])
    centre, band = r.choice([200, 1000]), r.choice([2, 6])
    dtick = Decimal(str(tick))
    ev: list[tuple[str, dict[str, Any]]] = []
    t, issued, nid = 0, [], 0

    def egp(k: int) -> float:
        return float(Decimal(k) * dtick)

    for _ in range(n):
        t += r.choice([0, 0, 1, 1, 2, 3, 5])
        x = r.random()
        if x < 0.12:                                                     # invalid events: both implementations must refuse
            kind = r.choice(["dup", "back", "offtick", "offlot", "zeroqty", "exp_le_t", "unknown", "cancel_early",
                             "mkt_price", "mkt_exp", "no_price", "both_price", "zero_price", "neg_levels"])
            nid += 1
            oid = f"x{nid}"
            base = dict(order_id=oid, side="BUY", quantity=lot * 2, time=t, price_ticks=centre, kind="LIMIT")
            if kind == "dup" and issued:
                ev.append(("submit", {**base, "order_id": r.choice(issued)}))
            elif kind == "back":
                ev.append(("submit", {**base, "time": max(t - 2, 0)}))
            elif kind == "offtick":
                ev.append(("submit", {**base, "price_ticks": None, "price": float(Decimal(centre) * dtick + dtick / 2)}))
            elif kind == "offlot":
                ev.append(("submit", {**base, "quantity": float(Decimal(lot) * 3 + (Decimal(lot) / 2 if lot > 1 else Decimal("0.5")))}))
            elif kind == "zeroqty":
                ev.append(("submit", {**base, "quantity": r.choice([0, -lot])}))
            elif kind == "exp_le_t":
                ev.append(("submit", {**base, "expiry": t - r.choice([0, 1])}))
            elif kind == "unknown":
                ev.append(("cancel", {"order_id": "nope", "time": t}))
            elif kind == "cancel_early" and issued:
                ev.append(("cancel", {"order_id": issued[-1], "time": 0 if t == 0 else max(t - 1000, 0)}))
            elif kind == "mkt_price":
                ev.append(("submit", {**base, "kind": "MARKET", "price_ticks": centre}))
            elif kind == "mkt_exp":
                ev.append(("submit", {**base, "kind": "MARKET", "price_ticks": None, "expiry": t + 3}))
            elif kind == "no_price":
                ev.append(("submit", {**base, "price_ticks": None}))
            elif kind == "both_price":
                ev.append(("submit", {**base, "price": egp(centre)}))
            elif kind == "zero_price":
                ev.append(("submit", {**base, "price_ticks": r.choice([0, -3])}))
            else:
                ev.append(("submit", {**base, "max_levels": -1}))
            continue
        if x < 0.58 or not issued:
            nid += 1
            oid = f"o{nid}"
            issued.append(oid)
            k = centre + r.randint(-band, band)
            kw: dict[str, Any] = dict(order_id=oid, side=r.choice(["BUY", "SELL"]), quantity=lot * r.randint(1, 9), time=t,
                                      kind="LIMIT", max_levels=r.choice([0, 0, 1, 2, 3]))
            if r.random() < 0.5:
                kw["price_ticks"] = k
            else:
                kw["price"] = egp(k)
            if r.random() < 0.4:
                kw["expiry"] = t + r.randint(1, 12)
            ev.append(("submit", kw))
        elif x < 0.76:
            nid += 1
            oid = f"m{nid}"
            issued.append(oid)
            ev.append(("submit", dict(order_id=oid, side=r.choice(["BUY", "SELL"]), quantity=lot * r.randint(1, 14),
                                      time=t, kind="MARKET", max_levels=r.choice([0, 0, 1, 2, 3]))))
        else:
            ev.append(("cancel", {"order_id": r.choice(issued), "time": t}))
    return tick, lot, ev


def _run_one(book: Any, op: str, kw: dict[str, Any]) -> tuple:
    try:
        if op == "submit":
            res = book.submit(**kw)
            if isinstance(res, dict):                                   # engine result -> comparable tuple
                res = (res["status"], res["filled_lots"], res["remaining_lots"], res["levels_walked"],
                       tuple((f.seq, f.time, f.price_ticks, f.quantity_lots, f.aggressor_side, f.aggressor_order_id,
                              f.passive_order_id) for f in res["fills"]))
            return ("OK", res)
        res = book.cancel(kw["order_id"], time=kw["time"])
        if isinstance(res, dict):
            res = (res["status"], res["lots"])
        return ("OK", res)
    except ValueError:
        return ("REFUSED",)


def differential(make_engine, seeds) -> tuple[int, dict[str, int]]:
    """Run each stream through ``make_engine(tick, lot)`` and the reference in lockstep; return (#streams with any
    divergence, feature coverage counters)."""
    bad = 0
    cov = dict(events=0, refused=0, partial_passive=0, multi_level=0, level_capped=0, expiries=0, mkt_unfilled=0,
               cancels_ok=0, fills=0, crossing_limit_rested=0, skipped_nonresting_cancel=0)
    for s in seeds:
        tick, lot, events = make_stream(s)
        eng, ref = make_engine(tick, lot), RefBook(tick, lot)
        diverged = False
        for op, kw in events:
            if op == "cancel" and ref.would_refuse_nonresting(kw["order_id"], kw["time"]):
                cov["skipped_nonresting_cancel"] += 1        # DEFECT-3 territory: engine and spec differ; xfail below
                if _run_one(copy.deepcopy(eng), op, dict(kw))[0] != "REFUSED":
                    diverged = True                           # the skip must not hide a cancel the engine wrongly ACCEPTS
                    break
                continue
            a, b = _run_one(eng, op, dict(kw)), _run_one(ref, op, dict(kw))
            cov["events"] += 1
            cov["refused"] += a[0] == "REFUSED"
            if a != b:
                diverged = True
                break
            if a[0] == "OK" and op == "submit":
                st, filled, rem, walked, fills = a[1]
                cov["multi_level"] += walked >= 2
                cov["level_capped"] += bool(kw.get("max_levels")) and walked == kw["max_levels"] and rem > 0
                cov["mkt_unfilled"] += st == "UNFILLED"
                cov["crossing_limit_rested"] += kw["kind"] == "LIMIT" and filled > 0 and rem > 0
            if a[0] == "OK" and op == "cancel":
                cov["cancels_ok"] += 1
        if not diverged:
            diverged = engine_view(eng) != ref_view(ref)
        if not diverged:
            cov["fills"] += len(ref.fills)
            cov["expiries"] += len(ref.expired)
            cov["partial_passive"] += sum(1 for o in ref.orders if o["status"] == "RESTING" and 0 < o["rem"] < o["qty"])
        bad += diverged
    return bad, cov


def _real(tick: float, lot: int) -> OB.OrderBook:
    return OB.OrderBook(tick=tick, lot=lot)


# declared: 400 streams x 250 events, seeds 5000..5399 (100,000 events)
DIFF_SEEDS = range(5000, 5400)


def test_differential_400_seeded_streams_match_the_reference_exactly():
    bad, cov = differential(_real, DIFF_SEEDS)
    assert bad == 0
    # the streams must actually exercise the rules (guards against a vacuous comparison)
    assert cov["events"] + cov["skipped_nonresting_cancel"] == 100_000 and cov["skipped_nonresting_cancel"] > 500
    assert cov["fills"] > 20_000 and cov["multi_level"] > 1_000 and cov["level_capped"] > 200
    assert cov["partial_passive"] > 100 and cov["expiries"] > 3_000 and cov["mkt_unfilled"] > 1_000
    assert cov["cancels_ok"] > 1_000 and cov["refused"] > 8_000 and cov["crossing_limit_rested"] > 1_000


# ------------------------------------------------------------------------------------------------ planted mutations
def _mutant_match(self, agg, max_levels, *, lifo=False, worse_first=False, drop_remainder=False, agg_price=False):
    opposite = self.asks if agg.side == "BUY" else self.bids
    walked = 0
    while agg.remaining_lots > 0 and opposite:
        if max_levels and walked >= max_levels:
            break
        if worse_first:
            best = max(opposite) if agg.side == "BUY" else min(opposite)
        else:
            best = min(opposite) if agg.side == "BUY" else max(opposite)
        if agg.price_ticks is not None:
            if agg.side == "BUY" and best > agg.price_ticks:
                break
            if agg.side == "SELL" and best < agg.price_ticks:
                break
        walked += 1
        queue = list(opposite[best])
        for passive in (reversed(queue) if lifo else queue):
            if agg.remaining_lots <= 0:
                break
            q = min(agg.remaining_lots, passive.remaining_lots)
            self._fill(agg, passive, agg.price_ticks if (agg_price and agg.price_ticks is not None) else best, q)
            agg.remaining_lots -= q
            passive.remaining_lots -= q
            if passive.remaining_lots == 0:
                passive.status = "FILLED"
                self._remove_resting(passive)
            elif drop_remainder:
                self._remove_resting(passive)       # the unfilled remainder of a partially filled passive order vanishes
        if not opposite.get(best):
            opposite.pop(best, None)
    return walked


def _mutant_class(**flags):
    class Mut(OB.OrderBook):
        def _match(self, agg, max_levels):
            return _mutant_match(self, agg, max_levels, **flags)
    return Mut


def test_the_unmutated_copy_of_the_match_loop_equals_the_engine():
    """Control for the mutants: the transcribed loop with no flag set must pass, so a mutant failure is its flag's."""
    bad, _ = differential(lambda t, l: _mutant_class()(tick=t, lot=l), range(5000, 5060))
    assert bad == 0


@pytest.mark.parametrize("flag", ["lifo", "worse_first", "drop_remainder", "agg_price"])
def test_mutant_is_caught_by_the_differential_test(flag):
    cls = _mutant_class(**{flag: True})
    bad, _ = differential(lambda t, l: cls(tick=t, lot=l), range(5000, 5060))
    assert bad > 10, f"mutant {flag} escaped on {60 - bad}/60 streams"


def test_mutant_expiry_exclusive_instead_of_inclusive_is_caught():
    import heapq

    class Mut(OB.OrderBook):
        def _advance(self, time):
            t = self._check_time(time)
            if self.last_time is not None and t < self.last_time:
                raise ValueError("backwards")
            while self._expiry_heap and self._expiry_heap[0][0] < t:        # '<' instead of '<='
                exp, _s, oid = heapq.heappop(self._expiry_heap)
                o = self.orders.get(oid)
                if o is None or not o.resting or o.expiry != exp:
                    continue
                self._remove_resting(o)
                o.status = "EXPIRED"
                self.total_expired += o.remaining_lots
                self.expired.append({"order_id": oid, "time": t, "lots": o.remaining_lots})
            self.last_time = t
    bad, _ = differential(lambda t, l: Mut(tick=t, lot=l), range(5000, 5060))
    assert bad > 10


class _CancelBeforeExpire(OB.OrderBook):
    """Cancels an order that reaches its expiry at the cancel's own time (checks 'resting' before expiring)."""
    def cancel(self, order_id, *, time):
        o = self.orders.get(order_id)
        if o is not None and o.resting and o.expiry is not None and o.expiry <= time and time >= o.time                 and (self.last_time is None or time >= self.last_time):
            self._remove_resting(o)
            o.status = "CANCELLED"
            self.total_cancelled_explicit += o.remaining_lots
            self.cancelled.append({"order_id": order_id, "time": time, "lots": o.remaining_lots})
            self.last_time = time
            return {"order_id": order_id, "status": "CANCELLED", "lots": o.remaining_lots}
        return super().cancel(order_id, time=time)


class _CancelFilledOK(OB.OrderBook):
    """Accepts a cancel of a FILLED order."""
    def cancel(self, order_id, *, time):
        o = self.orders.get(order_id)
        if o is not None and o.status == "FILLED" and time >= o.time:
            self.cancelled.append({"order_id": order_id, "time": time, "lots": 0})
            return {"order_id": order_id, "status": "CANCELLED", "lots": 0}
        return super().cancel(order_id, time=time)


@pytest.mark.parametrize("cls", [_CancelBeforeExpire, _CancelFilledOK])
def test_mutant_wrongly_accepted_non_resting_cancel_is_caught_despite_the_defect_3_skip(cls):
    bad, cov = differential(lambda t, l: cls(tick=t, lot=l), range(5000, 5060))
    assert bad > 0 and cov["skipped_nonresting_cancel"] > 0


def test_mutant_market_remainder_resting_is_caught():
    class Mut(OB.OrderBook):
        def _match(self, agg, max_levels):
            w = super()._match(agg, max_levels)
            if agg.kind == "MARKET" and agg.remaining_lots > 0 and self.fills:
                agg.kind, agg.price_ticks = "LIMIT", self.fills[-1].price_ticks
            return w
    bad, _ = differential(lambda t, l: Mut(tick=t, lot=l), range(5000, 5060))
    assert bad > 10


# ---------------------------------------------------------------------------------------------------- hand-worked book
def test_hand_worked_book_fill_by_fill_and_conservation():
    """Own numbers. B1 10@100.00(t1), B2 5@100.00(t2), B3 8@99.99(t3); sell limit 20@99.99 (t4) takes B1, B2 at 100.00
    (the passive price, price improvement for the aggressor) then 5 of B3 at 99.99; B3 keeps 3; a market sell of 7 takes
    3 and 4 are cancelled as unfilled."""
    b = OB.OrderBook(tick=0.01, lot=1)
    b.submit(order_id="B1", side="BUY", quantity=10, price=100.00, time=1)
    b.submit(order_id="B2", side="BUY", quantity=5, price=100.00, time=2)
    b.submit(order_id="B3", side="BUY", quantity=8, price=99.99, time=3)
    r = b.submit(order_id="S1", side="SELL", quantity=20, price=99.99, time=4)
    assert [(f.passive_order_id, f.price_ticks, f.quantity_lots) for f in r["fills"]] == [
        ("B1", 10000, 10), ("B2", 10000, 5), ("B3", 9999, 5)]
    assert (r["status"], r["levels_walked"], r["remaining_lots"]) == ("FILLED", 2, 0)
    assert b.orders["B3"].remaining_lots == 3 and b.depth(2) == {"bids": [(9999, 3)], "asks": []}
    m = b.submit(order_id="M1", side="SELL", quantity=7, time=5, kind="MARKET")
    assert [(f.passive_order_id, f.quantity_lots) for f in m["fills"]] == [("B3", 3)]
    assert m["status"] == "UNFILLED" and b.total_unfilled_market_lots == 4 and b.asks == {} and b.bids == {}
    c = b.conservation()
    assert (c["total_submitted"], c["total_filled"], c["total_cancelled"], c["total_unfilled_market_lots"],
            c["total_expired"], c["total_resting"]) == (50, 46, 4, 4, 0, 0)
    assert c["total_cancelled_explicit"] == 0 and c["conservation_ok"] is True


def test_partial_fill_keeps_queue_position():
    b = OB.OrderBook(tick=0.01)
    b.submit(order_id="a", side="SELL", quantity=10, price=50.00, time=1)
    b.submit(order_id="b", side="SELL", quantity=10, price=50.00, time=2)
    b.submit(order_id="m", side="BUY", quantity=4, time=3, kind="MARKET")        # partial fill of 'a'
    assert b.resting_ids() == ["a", "b"] and b.orders["a"].remaining_lots == 6
    r = b.submit(order_id="n", side="BUY", quantity=8, time=4, kind="MARKET")
    assert [(f.passive_order_id, f.quantity_lots) for f in r["fills"]] == [("a", 6), ("b", 2)]


def test_max_levels_caps_the_walk_by_hand():
    b = OB.OrderBook(tick=1.0)
    for i, p in enumerate([10, 11, 12, 13], start=1):
        b.submit(order_id=f"a{i}", side="SELL", quantity=1, price=p, time=i)
    r = b.submit(order_id="m", side="BUY", quantity=4, time=9, kind="MARKET", max_levels=2)
    assert [f.price_ticks for f in r["fills"]] == [10, 11] and r["levels_walked"] == 2
    assert r["remaining_lots"] == 2 and b.total_unfilled_market_lots == 2 and b.best_ask() == 12


def test_market_remainder_is_ioc_counted_in_cancelled_and_separately():
    b = OB.OrderBook(tick=0.01)
    b.submit(order_id="a", side="SELL", quantity=3, price=10.00, time=1)
    b.submit(order_id="c", side="BUY", quantity=2, price=9.00, time=2)
    b.cancel("c", time=3)
    b.submit(order_id="m", side="BUY", quantity=10, time=4, kind="MARKET")
    assert b.total_cancelled_explicit == 2 and b.total_unfilled_market_lots == 7 and b.total_cancelled == 9
    assert b.orders["m"].status == "UNFILLED" and b.bids == {} and b.resting_ids() == []
    assert b.conservation()["conservation_ok"]


def test_expiry_is_inclusive_at_the_first_event_time_at_or_after_expiry_and_never_filled():
    for t_next, expect_fill in ((9, True), (10, False), (15, False)):
        b = OB.OrderBook(tick=0.01)
        b.submit(order_id="e", side="SELL", quantity=5, price=20.00, time=1, expiry=10)
        r = b.submit(order_id="m", side="BUY", quantity=5, time=t_next, kind="MARKET")
        assert bool(r["fills"]) is expect_fill
        if not expect_fill:
            assert b.orders["e"].status == "EXPIRED" and b.expired == [{"order_id": "e", "time": t_next, "lots": 5}]
            assert b.total_expired == 5 and b.total_unfilled_market_lots == 5 and b.conservation()["conservation_ok"]
    b = OB.OrderBook(tick=0.01)
    b.submit(order_id="e", side="SELL", quantity=5, price=20.00, time=1, expiry=10)
    b.submit(order_id="p", side="BUY", quantity=2, time=2, kind="MARKET")           # partial fill, then expiry of the rest
    b.submit(order_id="q", side="BUY", quantity=1, price=1.00, time=10)
    assert b.expired == [{"order_id": "e", "time": 10, "lots": 3}]


# ------------------------------------------------------------------------------------------------------ refusals
def _seeded() -> OB.OrderBook:
    b = OB.OrderBook(tick=0.01, lot=10)
    b.submit(order_id="r1", side="BUY", quantity=20, price=10.00, time=5)
    return b


@pytest.mark.parametrize("name,call", [
    ("duplicate id", lambda b: b.submit(order_id="r1", side="SELL", quantity=10, price=11.0, time=6)),
    ("time backwards (submit)", lambda b: b.submit(order_id="z", side="SELL", quantity=10, price=11.0, time=4)),
    ("time backwards (cancel)", lambda b: b.cancel("r1", time=4)),
    ("unknown cancel", lambda b: b.cancel("ghost", time=6)),
    ("expiry not after arrival", lambda b: b.submit(order_id="z", side="SELL", quantity=10, price=11.0, time=6, expiry=6)),
    ("expiry before arrival", lambda b: b.submit(order_id="z", side="SELL", quantity=10, price=11.0, time=6, expiry=2)),
    ("off tick", lambda b: b.submit(order_id="z", side="SELL", quantity=10, price=11.005, time=6)),
    ("off lot", lambda b: b.submit(order_id="z", side="SELL", quantity=15, price=11.0, time=6)),
    ("zero quantity", lambda b: b.submit(order_id="z", side="SELL", quantity=0, price=11.0, time=6)),
    ("market with price", lambda b: b.submit(order_id="z", side="SELL", quantity=10, price=11.0, time=6, kind="MARKET")),
    ("market with expiry", lambda b: b.submit(order_id="z", side="SELL", quantity=10, time=6, kind="MARKET", expiry=9)),
])
def test_refusal_raises_value_error_and_leaves_the_book_unchanged(name, call):
    b = _seeded()
    before = engine_view(b)
    with pytest.raises(ValueError):
        call(b)
    assert engine_view(b) == before, name
    assert "z" not in b.orders and b.last_time == 5


def test_refusal_cancel_before_arrival_and_cancel_of_non_resting():
    b = _seeded()
    b.submit(order_id="s", side="SELL", quantity=20, time=7, kind="MARKET")           # fills r1 completely at t=7
    with pytest.raises(ValueError, match="precedes"):
        b.cancel("s", time=6)                                                           # before its own arrival
    with pytest.raises(ValueError, match="not resting"):
        b.cancel("r1", time=8)                                                          # already filled
    b.submit(order_id="c1", side="BUY", quantity=10, price=9.00, time=9)
    b.cancel("c1", time=9)
    with pytest.raises(ValueError, match="not resting"):
        b.cancel("c1", time=10)                                                         # already cancelled
    b.submit(order_id="x1", side="BUY", quantity=10, price=9.00, time=11, expiry=12)
    with pytest.raises(ValueError, match="not resting"):
        b.cancel("x1", time=12)                                                         # expired at the cancel's own time


# -------------------------------------------------------------------------------------------------- Decimal conversion
def test_decimal_tick_conversion_exact_and_refusing():
    with pytest.raises(ValueError, match="whole multiple of the tick"):
        OB.to_ticks(100.005, 0.01)
    assert OB.to_ticks(100.01, 0.01) == 10001 and OB.to_ticks(0.3, 0.1) == 3 and OB.to_ticks(1.15, 0.05) == 23
    assert OB.to_ticks(10.025, 0.025) == 401
    for k in range(1, 6000, 7):                                      # every on-grid decimal price maps to its own tick
        assert OB.to_ticks(float(Decimal(k) * Decimal("0.01")), 0.01) == k
    with pytest.raises(ValueError):
        OB.to_ticks(100.0049999, 0.01)
    with pytest.raises(ValueError):
        OB.to_ticks(float("nan"), 0.01)
    with pytest.raises(ValueError, match="lot"):
        OB.to_lots(15, 10)
    assert OB.to_lots(30, 10) == 3 and OB.to_lots(2.0, 1) == 2
    assert OB.to_price(10001, 0.01) == 100.01
    assert OB.round_to_ticks(10.025, 0.05) == 200 and OB.round_to_ticks(10.075, 0.05) == 202   # half-even on exact ties
    b = OB.OrderBook(tick=0.01)
    with pytest.raises(ValueError, match="whole multiple of the tick"):
        b.submit(order_id="a", side="BUY", quantity=1, price=100.005, time=1)


# ----------------------------------------------------------------------------------------------------- conservation
def test_conservation_identity_holds_on_every_stream_and_reads_the_book():
    for s in range(5000, 5040):
        tick, lot, events = make_stream(s)
        eng, ref = OB.OrderBook(tick=tick, lot=lot), RefBook(tick, lot)
        for op, kw in events:
            if op == "cancel" and ref.would_refuse_nonresting(kw["order_id"], kw["time"]):
                assert _run_one(copy.deepcopy(eng), op, dict(kw))[0] == "REFUSED"
                continue                                         # DEFECT-3 territory (engine moves its clock)
            _run_one(eng, op, dict(kw))
            _run_one(ref, op, dict(kw))
            c = eng.conservation()
            assert c["total_submitted"] == c["total_filled"] + c["total_cancelled"] + c["total_expired"] + c["total_resting"]
            assert c["conservation_ok"]
        assert c["total_resting"] == ref.counters()["resting"]            # the book's lots equal the reference's lots
    # reads the book, not a counter: remove a resting order behind the engine's back and the identity must break
    b = OB.OrderBook(tick=0.01)
    b.submit(order_id="a", side="BUY", quantity=5, price=9.00, time=1)
    assert b.conservation()["conservation_ok"] and b.total_resting == 5
    b.bids.clear()
    c = b.conservation()
    assert c["total_resting"] == 0 and c["conservation_ok"] is False


def test_conservation_mutant_dropping_a_partial_remainder_breaks_the_identity():
    cls = _mutant_class(drop_remainder=True)
    b = cls(tick=0.01)
    b.submit(order_id="a", side="SELL", quantity=10, price=10.00, time=1)
    b.submit(order_id="m", side="BUY", quantity=4, time=2, kind="MARKET")
    assert b.conservation()["conservation_ok"] is False                   # 10 != 8 filled + 0 + 0 + 0 resting


# --------------------------------------------------------------------------------------------------------- generator
def _events_per_session(out: dict, panel: ResearchPanel) -> np.ndarray:
    sessions = [s.isoformat() for s in panel.sessions]
    c = out["events"]["session"].value_counts()
    return np.array([c.get(s, 0) for s in sessions], dtype=float)


def test_generator_seed_reproducibility_and_sensitivity():
    panel = synthetic_panel(seed=4, n_assets=1, n_sessions=150)
    p = validate_params(OB.SPEC, {"n_events": 800})
    a, b, c = OB.simulate(panel, p, 21), OB.simulate(panel, p, 21), OB.simulate(panel, p, 22)
    for key in ("events", "fills", "book_snapshots"):
        pd.testing.assert_frame_equal(a[key], b[key])
    assert not a["events"].equals(c["events"])
    ra, rb = OB.run(panel, p, 21, None), OB.run(panel, p, 21, None)
    assert ra.summary == rb.summary
    with pytest.raises(ValueError, match="seed"):
        OB.simulate(panel, p, None)


@pytest.mark.parametrize("rate,n_sessions,seed", [(0.5, 3000, 1), (3.0, 2000, 2), (3.0, 2000, 3), (20.0, 800, 4)])
def test_generator_arrival_rate_is_poisson_within_declared_band(rate, n_sessions, seed):
    panel = synthetic_panel(seed=seed, n_assets=1, n_sessions=n_sessions)
    p = validate_params(OB.SPEC, {"n_events": 20_000, "arrival_rate": rate})
    out = OB.simulate(panel, p, seed + 100)
    assert len(out["events"]) < 20_000                  # the cap did not truncate the arrival process
    x = _events_per_session(out, panel)
    n = len(x)
    assert abs(x.mean() - rate) <= 4.5 * math.sqrt(rate / n)                                # mean: 4.5 standard errors
    index = x.var(ddof=1) / x.mean()                                                         # dispersion index ~ 1
    assert abs(index - 1.0) <= 4.5 * math.sqrt(2.0 / (n - 1))
    if rate == 3.0:                                                                          # pmf chi-square, alpha 1e-4
        edges = list(range(0, 9))
        obs = np.array([np.sum(x == k) for k in edges[:-1]] + [np.sum(x >= edges[-1])], dtype=float)
        pm = sps.poisson.pmf(edges[:-1], rate)
        exp = n * np.append(pm, 1 - pm.sum())
        chi2 = ((obs - exp) ** 2 / exp).sum()
        assert chi2 < sps.chi2.ppf(1 - 1e-4, df=len(obs) - 1)
        # control: the same band rejects a wrong claimed rate (3.4 instead of 3.0)
        assert abs(x.mean() - 3.4) > 4.5 * math.sqrt(3.4 / n)


def _anchors_independent(panel: ResearchPanel, tick: float) -> tuple[list[int], float]:
    """Session anchors, written from the docstring: start price carried by close_t / close_first, snapped half-even."""
    sec = panel.securities[0]
    closes = panel.close[sec].to_numpy(dtype=float)
    base = closes[0]
    start = float(Decimal(str(float((Decimal(str(base)) / Decimal(str(tick))).to_integral_value(ROUND_HALF_EVEN))))
                  * Decimal(str(tick)))
    anchors = [int((Decimal(str(start * (c / base))) / Decimal(str(tick))).to_integral_value(ROUND_HALF_EVEN))
               for c in closes]
    return anchors, start


def _reconstruct_offsets(out: dict, panel: ResearchPanel, tick: float) -> pd.DataFrame:
    anchors, _ = _anchors_independent(panel, tick)
    sess_idx = {s.isoformat(): i for i, s in enumerate(panel.sessions)}
    fills = out["fills"]
    last_fill = fills.groupby("aggressor_order_id")["price_ticks"].last().to_dict()
    rows, last, cur = [], None, None
    for seq, e in out["events"].iterrows():
        i = sess_idx[e["session"]]
        if i != cur:
            cur, last = i, anchors[i]                        # last traded price restarts at the session anchor
        if e["type"] in ("LIMIT", "MARKET"):
            oid = f"o{seq:06d}"
            if e["type"] == "LIMIT":
                px = int(round(e["price"] / tick))
                d = px - last
                rows.append({"seq": seq, "side": e["side"], "d": d, "first": False})
            else:
                rows.append({"seq": seq, "side": e["side"], "d": None, "first": False})
            if oid in last_fill:
                last = int(last_fill[oid])
    return pd.DataFrame(rows)


def test_generator_offsets_crossing_share_and_side_follow_the_declared_distribution():
    panel = synthetic_panel(seed=7, n_assets=1, n_sessions=4000)
    p = validate_params(OB.SPEC, {"n_events": 20_000, "arrival_rate": 3.0, "cancel_prob": 0.0})
    out = OB.simulate(panel, p, 77)
    assert out["info"]["refusals"] == []
    df = _reconstruct_offsets(out, panel, 0.01)
    lim = df[df["d"].notna()].copy()
    n = len(lim)
    assert n > 6000
    lim["d"] = lim["d"].astype(int)
    assert (lim["d"] != 0).all()                                                     # offsets are >= 1 tick, never 0
    k = lim["d"].abs() - 1                                                           # should be Poisson(1.5)
    through = ((lim["side"] == "BUY") & (lim["d"] > 0)) | ((lim["side"] == "SELL") & (lim["d"] < 0))
    # Poisson(1.5) chi-square, bins 0..6, 7+ pooled (expected counts >= 5), alpha 1e-4
    obs = np.array([np.sum(k == j) for j in range(7)] + [np.sum(k >= 7)], dtype=float)
    pm = sps.poisson.pmf(range(7), 1.5)
    exp = n * np.append(pm, 1 - pm.sum())
    assert ((obs - exp) ** 2 / exp).sum() < sps.chi2.ppf(1 - 1e-4, df=len(obs) - 1)
    assert abs(k.mean() - 1.5) <= 4.5 * math.sqrt(1.5 / n)
    assert abs(through.mean() - 0.25) <= 4.5 * math.sqrt(0.25 * 0.75 / n)            # crossing probability 0.25
    both = df
    buys = (both["side"] == "BUY").mean()
    assert abs(buys - 0.5) <= 4.5 * math.sqrt(0.25 / len(both))
    # independence of the crossing draw and the size of the offset (same distribution of k either way)
    assert sps.mannwhitneyu(k[through], k[~through]).pvalue > 1e-4
    # control: a wrong claimed mean offset is rejected by the same band
    assert abs(k.mean() - 2.5) > 4.5 * math.sqrt(1.5 / n)


def test_generator_order_attributes_sizes_expiry_and_slot_times():
    panel = synthetic_panel(seed=8, n_assets=1, n_sessions=120)
    p = validate_params(OB.SPEC, {"n_events": 2000, "lot": 10, "order_size_lots": 3, "expiry_sessions": 2,
                                  "arrival_rate": 4.0})
    out = OB.simulate(panel, p, 5)
    book, ev = out["book"], out["events"]
    sess_idx = {s.isoformat(): i for i, s in enumerate(panel.sessions)}
    assert ev["time"].is_monotonic_increasing
    for seq, e in ev.iterrows():
        i = sess_idx[e["session"]]
        assert i * OB.SLOTS_PER_SESSION <= e["time"] < (i + 1) * OB.SLOTS_PER_SESSION
        if e["type"] in ("LIMIT", "MARKET"):
            o = book.orders[f"o{seq:06d}"]
            assert o.quantity_lots == 3 and e["quantity"] == 30
            assert o.expiry == ((i + 2) * OB.SLOTS_PER_SESSION if e["type"] == "LIMIT" else None)
    p0 = validate_params(OB.SPEC, {"n_events": 500, "expiry_sessions": 0})
    out0 = OB.simulate(panel, p0, 5)
    assert all(o.expiry is None for o in out0["book"].orders.values()) and out0["book"].expired == []


@pytest.mark.parametrize("first_close,tick,expected_ticks", [(10.025, 0.05, 200), (10.075, 0.05, 202), (10.004, 0.01, 1000),
                                                              (33.333, 0.25, 133)])
def test_initial_price_derived_is_snapped_half_even_and_reported(first_close, tick, expected_ticks):
    idx = pd.date_range("2025-01-05", periods=5, freq="D")
    close = pd.DataFrame({"AAA": [first_close, first_close * 1.01, first_close * 1.02, first_close, first_close]}, index=idx)
    panel = ResearchPanel("SYNTHETIC", close, pd.DataFrame(False, index=idx, columns=["AAA"]), None, {}, {})
    p = validate_params(OB.SPEC, {"tick": tick, "n_events": 50, "arrival_rate": 5.0})
    info = OB.simulate(panel, p, 1)["info"]
    assert info["initial_price_derived"] is True
    assert info["initial_price_used"] == float(Decimal(expected_ticks) * Decimal(str(tick)))


def test_initial_price_stated_must_be_on_the_grid_and_is_used_verbatim():
    panel = synthetic_panel(seed=3, n_assets=1, n_sessions=30)
    ok = OB.simulate(panel, validate_params(OB.SPEC, {"initial_price": 100.01, "n_events": 50}), 1)["info"]
    assert ok["initial_price_used"] == 100.01 and ok["initial_price_derived"] is False
    for bad, tick in ((100.005, 0.01), (10.03, 0.05)):
        with pytest.raises(ValueError, match="whole multiple of the tick"):
            OB.simulate(panel, validate_params(OB.SPEC, {"initial_price": bad, "tick": tick}), 1)


def _with_closes(panel: ResearchPanel, new_close: pd.DataFrame) -> ResearchPanel:
    return dataclasses.replace(panel, close=new_close)


def test_no_future_closes_events_up_to_session_t_ignore_closes_after_t():
    panel = synthetic_panel(seed=11, n_assets=2, n_sessions=300)
    p = validate_params(OB.SPEC, {"n_events": 20_000, "arrival_rate": 4.0})
    t_idx = 150
    rng = np.random.default_rng(0)
    late, early = panel.close.copy(), panel.close.copy()
    late.iloc[t_idx + 1:] = late.iloc[t_idx + 1:] * rng.uniform(0.3, 3.0, size=late.iloc[t_idx + 1:].shape)
    early.iloc[t_idx - 20:t_idx + 1] = early.iloc[t_idx - 20:t_idx + 1] * 1.5
    a = OB.simulate(panel, p, 9)
    b = OB.simulate(_with_closes(panel, late), p, 9)
    c = OB.simulate(_with_closes(panel, early), p, 9)
    cut = panel.sessions[t_idx].isoformat()

    def upto(df):
        return df[df["session"] <= cut]
    pd.testing.assert_frame_equal(upto(a["events"]), upto(b["events"]))
    pd.testing.assert_frame_equal(upto(a["book_snapshots"]), upto(b["book_snapshots"]))
    assert len(upto(a["events"])) > 400
    assert not a["events"].equals(b["events"])                              # the perturbation does change what follows t
    assert not upto(a["events"]).equals(upto(c["events"]))                  # sensitivity: closes <= t DO matter


def test_masked_sessions_are_skipped_by_the_stream():
    panel = synthetic_panel(seed=13, n_assets=1, n_sessions=200, mask_prob=0.3)
    p = validate_params(OB.SPEC, {"n_events": 20_000, "arrival_rate": 3.0})
    out = OB.simulate(panel, p, 3)
    masked = {s.isoformat() for s, m in zip(panel.sessions, panel.withheld["SYN01"].to_numpy()) if m}
    assert masked and not (set(out["events"]["session"]) & masked)
    assert out["info"]["sessions_used"] == len(panel.sessions) - len(masked)


# ------------------------------------- the driver's own stream replayed through the independent reference matcher
@pytest.mark.parametrize("seed,params", [
    (1, {}), (2, {"arrival_rate": 12.0, "market_order_share": 0.5, "max_levels_walked": 0}),
    (3, {"lot": 10, "tick": 0.05, "order_size_lots": 7, "expiry_sessions": 1, "cancel_prob": 0.4}),
    (4, {"max_levels_walked": 1, "arrival_rate": 8.0, "expiry_sessions": 0})])
def test_driver_stream_replayed_through_the_reference_matcher_gives_identical_fills_and_book(seed, params):
    panel = synthetic_panel(seed=seed + 20, n_assets=1, n_sessions=400)
    p = validate_params(OB.SPEC, {"n_events": 6000, **params})
    out = OB.simulate(panel, p, seed)
    book, ev, tick, lot = out["book"], out["events"], float(p["tick"]), int(p["lot"])
    sess_idx = {s.isoformat(): i for i, s in enumerate(panel.sessions)}
    ref = RefBook(tick, lot)
    cancels = iter(book.cancelled)
    for seq, e in ev.iterrows():
        if e["type"] == "LIMIT":
            i = sess_idx[e["session"]]
            ref.submit(order_id=f"o{seq:06d}", side=e["side"], quantity=e["quantity"], time=int(e["time"]),
                       price=e["price"], kind="LIMIT", max_levels=p["max_levels_walked"],
                       expiry=(i + p["expiry_sessions"]) * OB.SLOTS_PER_SESSION if p["expiry_sessions"] else None)
        elif e["type"] == "MARKET":
            ref.submit(order_id=f"o{seq:06d}", side=e["side"], quantity=e["quantity"], time=int(e["time"]),
                       kind="MARKET", max_levels=p["max_levels_walked"])
        elif e["type"] == "CANCEL":
            c = next(cancels)
            ref.cancel(c["order_id"], time=int(e["time"]))
    ref._adv(book.last_time)                                            # the engine also moved its clock on refused events (DEFECT-3)
    ev_, rv = engine_view(book), ref_view(ref)
    assert [f[1:] for f in ev_["fills"]] == [f[1:] for f in rv["fills"]] and len(rv["fills"]) > 50
    assert ev_["book"] == rv["book"] and ev_["counters"] == rv["counters"]
    assert [(a, c) for a, _t, c in ev_["expired"]] == [(a, c) for a, _t, c in rv["expired"]]
    assert [(a, c) for a, _t, c in ev_["cancelled"]] == [(a, c) for a, _t, c in rv["cancelled"]]
    # fills frame equals the book's fills, in EGP and shares
    fr = out["fills"]
    assert list(fr["price_ticks"]) == [f[2] for f in rv["fills"]] and list(fr["quantity"]) == [f[3] * lot for f in rv["fills"]]
    assert np.allclose(fr["price"], [float(Decimal(f[2]) * Decimal(str(tick))) for f in rv["fills"]], rtol=0, atol=0)


@pytest.mark.xfail(strict=True, reason="T-034 DEFECT-1: the generator picks a cancel target from the pre-expiry book, so an "
                   "order that expires at that very event is cancelled after it expired and the event is logged REFUSED "
                   "('is EXPIRED, not resting'); with default parameters about 1 in 10 intended cancels is lost "
                   "(29 of 272 on seed 11, 800 sessions)")
def test_defect_1_generator_emits_no_refused_event_for_valid_parameters():
    panel = synthetic_panel(seed=3, n_assets=1, n_sessions=800)
    out = OB.simulate(panel, validate_params(OB.SPEC, {"n_events": 5000}), 11)
    assert out["info"]["refusals"] == []


def _g(summary: dict[str, Any], base: str) -> Any:
    """A lot counter under its current name or a unit-suffixed one (a DEFECT-4 repair may rename it)."""
    return summary[base] if base in summary else summary[base + "_lots"]


def test_causality_availability_of_later_closes_of_the_reference_does_not_change_earlier_events():
    """Changes WHETHER a close is present (not its scale): blank every close of the reference security after session t."""
    panel = synthetic_panel(seed=12, n_assets=2, n_sessions=240)
    p = validate_params(OB.SPEC, {"n_events": 20_000, "arrival_rate": 4.0})
    t_idx = 120
    gone = panel.close.copy()
    gone.iloc[t_idx + 1:, 0] = np.nan
    a, b = OB.simulate(panel, p, 4), OB.simulate(_with_closes(panel, gone), p, 4)
    cut = panel.sessions[t_idx].isoformat()
    pd.testing.assert_frame_equal(a["events"][a["events"]["session"] <= cut], b["events"][b["events"]["session"] <= cut])
    assert b["info"]["reference_security"] == a["info"]["reference_security"] == "SYN01" and len(b["events"]) < len(a["events"])


def _late_listing_panels() -> tuple[ResearchPanel, ResearchPanel, str]:
    idx = pd.date_range("2025-01-05", periods=40, freq="D")
    only_b = pd.DataFrame({"AAA": np.full(40, np.nan), "BBB": np.linspace(50, 60, 40)}, index=idx)
    late_a = only_b.copy()
    late_a.iloc[30:, 0] = 80.0                                       # AAA lists only AFTER session 29
    mk = lambda c: ResearchPanel("SYNTHETIC", c, pd.DataFrame(False, index=idx, columns=c.columns), None, {}, {})
    return mk(only_b), mk(late_a), idx[29].date().isoformat()


@pytest.mark.xfail(strict=True, reason="T-034 DEFECT-2 (MEDIUM, causality): _reference_path takes the first security with a "
                   "usable close ANYWHERE in the panel, so a security whose closes start after session t becomes the "
                   "reference and every event at or before t changes (152 events become 0 in the reproduction)")
def test_defect_2_events_up_to_t_depend_only_on_data_available_up_to_t():
    p0, p1, cut = _late_listing_panels()
    pp = validate_params(OB.SPEC, {"n_events": 2000, "arrival_rate": 5.0})
    e0, e1 = OB.simulate(p0, pp, 1)["events"], OB.simulate(p1, pp, 1)["events"]
    assert len(e0[e0["session"] <= cut]) > 50
    pd.testing.assert_frame_equal(e0[e0["session"] <= cut], e1[e1["session"] <= cut])


@pytest.mark.xfail(strict=True, reason="T-034 DEFECT-3 (LOW): a refused cancel of an order that is not resting still moves "
                   "last_time forward and expires orders, so a later in-order event is refused; every other refusal leaves "
                   "the book unchanged")
def test_defect_3_a_refused_cancel_of_a_non_resting_order_leaves_the_book_unchanged():
    b = OB.OrderBook(tick=0.01)
    b.submit(order_id="a", side="BUY", quantity=1, price=9.0, time=1)
    b.submit(order_id="m", side="SELL", quantity=1, time=2, kind="MARKET")        # fills a
    b.submit(order_id="e", side="SELL", quantity=1, price=20.0, time=3, expiry=50)
    before = (engine_view(b), b.last_time)
    with pytest.raises(ValueError):
        b.cancel("a", time=100)
    assert (engine_view(b), b.last_time) == before
    b.submit(order_id="z", side="BUY", quantity=1, price=9.0, time=60)             # in order relative to the last accepted event


@pytest.mark.xfail(strict=True, reason="T-034 DEFECT-4 (LOW, presentation): summary quantities in lots (total_submitted, "
                   "total_filled, total_resting, total_cancelled*, total_expired) and in shares (shares_traded) carry no "
                   "unit in the key and no units map is saved; derivatives_lab saves a 'units' artifact")
def test_defect_4_summary_lot_and_share_quantities_carry_their_unit():
    panel = synthetic_panel(seed=21, n_assets=1, n_sessions=60)
    r = OB.run(panel, validate_params(OB.SPEC, {"n_events": 300, "lot": 10}), 3, None)
    units = str(r.artifacts.get("units", "")).lower()
    for key in ("total_submitted", "total_filled", "total_resting", "total_cancelled", "total_expired"):
        name = next((k for k in r.summary if k == key or k.startswith(key + "_lots")), None)
        assert name is not None and (name.endswith("_lots") or ("lot" in units and key in units)), key


# --------------------------------------------------------------------------------- registry, labels, units, summary
def test_registry_reachability_labels_units_and_limitations(tmp_path):
    reg = load_engines()
    assert "orderbook" in reg and reg["orderbook"][1] is OB.run
    d = reg["orderbook"][0].describe()
    assert d["version"] == "lob-sim/1" and d["evidence"] == "SYNTHETIC_ONLY" and d["family"] == "microstructure"
    assert d["capability"]["investment_validated"] == "NO" and d["capability"]["production_data_eligible"] == "NO"
    assert d["capability"]["restricted_historical_tested"].startswith("NO")
    text = " ".join(d["limitations"])
    assert "daily bars cannot validate intraday or order-book behaviour" in text
    assert "not the EGX rulebook" in text and "not a market price" in text
    assert "ASSUMPTIONS" in text and "not measured EGX order flow" in text
    params = {p["name"]: p for p in d["params"]}
    assert "EGP" in params["tick"]["help"] and "EGP" in params["initial_price"]["help"]
    assert "share" in params["lot"]["help"] and "lots" in params["order_size_lots"]["help"]
    q = QuantHome(tmp_path / "q")
    rec, new = run_experiment(q, "orderbook", panel_spec={"kind": "synthetic", "seed": 6, "n_assets": 1, "n_sessions": 200},
                              params={"n_events": 500, "arrival_rate": 4.0}, seed=5)
    assert new and rec.status == "SUCCEEDED" and rec.engine_version.startswith("lob-sim/1")
    assert rec.summary["price_note"].startswith("SYNTHETIC") and "not an executable" in rec.summary["result_basis"]
    assert "SYNTHETIC" in str(rec.origin).upper()           # the synthetic origin label travels with the record


def test_summary_numbers_equal_independent_recomputation_and_unit_labelling():
    panel = synthetic_panel(seed=21, n_assets=1, n_sessions=300)
    for lot, size in ((1, 5), (10, 4)):
        p = validate_params(OB.SPEC, {"n_events": 4000, "lot": lot, "order_size_lots": size, "depth_levels": 50,
                                      "arrival_rate": 5.0})
        r = OB.run(panel, p, 31, None)
        s, ev, fills, snaps = r.summary, r.artifacts["events"], r.artifacts["fills"], r.artifacts["book_snapshots"]
        sub = ev[ev["type"].isin(["LIMIT", "MARKET"])]
        assert _g(s, "total_submitted") == int((sub["quantity"] // lot).sum())              # lots, from the event table
        assert _g(s, "total_filled") == 2 * int((fills["quantity"] // lot).sum())            # both sides, in lots
        assert s["shares_traded"] == int(fills["quantity"].sum())                        # shares
        assert s["vwap"] == pytest.approx(float((fills["price"] * fills["quantity"]).sum() / fills["quantity"].sum()),
                                          rel=1e-12)
        best = snaps[snaps["level"] == 0].pivot(index="seq", columns="side", values="price_ticks").dropna()
        assert s["mean_spread_ticks"] == pytest.approx(float((best["ASK"] - best["BID"]).mean()), rel=1e-12)
        top = snaps.groupby(["seq", "side"])["level"].max().max() + 1
        assert s["max_depth_levels_used"] == top < 50
        assert s["tick"] == 0.01 and s["lot"] == lot and s["conservation_ok"] is True
        assert s["n_events"] == len(ev) and s["n_fills"] == len(fills)
        assert _g(s, "total_cancelled") == _g(s, "total_cancelled_explicit") + s["total_unfilled_market_lots"]
        assert set(snaps["side"]) <= {"BID", "ASK"}
