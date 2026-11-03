"""Price-time-priority limit order book simulation (catalogue QR-B10). SYNTHETIC microstructure only.

The evidence here is the **matching core**, not a market. ``OrderBook`` is a generic continuous price-time-priority
(FIFO) engine and the tests pin its rules one by one; the event stream that drives it in ``run`` is generated, so every
price it prints is a property of the model, never an EGX quote.

* **Priority.** Best price first; at equal price the earliest arrival first. Arrival order is a monotonic sequence
  number handed out by the book (``seq``), never a wall clock and never insertion into a Python dict, so ties are
  deterministic and reproducible.
* **Limit orders** rest on their side, or cross the opposite side and walk price levels until they are filled or their
  limit price is no longer met; the unfilled remainder rests at the limit price. **Market orders** cross at whatever the
  book offers and their remainder never rests: it is cancelled on arrival (an IOC), counted in ``total_cancelled`` and
  reported separately as ``total_unfilled_market_lots`` so the two are never confused. Partial fills are normal; every
  fill reports price, quantity and the passive order id it hit.
* **Refused, not guessed.** A duplicate order id, an event time earlier than the last processed event, a cancel of an
  unknown id, a cancel timestamped before the order's own arrival time, a cancel of an order that is not resting, an
  expiry that is not after the arrival time, a price that is not a whole multiple of ``tick`` and a quantity that is not
  a whole multiple of ``lot`` all raise ``ValueError`` with an actionable message.
* **Expiry.** An order's optional ``expiry`` is the first event time at which it is no longer live (inclusive): it is
  removed before that event is matched, reported as ``EXPIRED`` with its remaining lots, and never filled.
* **Units.** Prices are integer TICKS and quantities are integer LOTS inside the core; there is no float arithmetic in
  the matching path. The public API takes EGP prices and share quantities and converts them exactly, in ``Decimal``, so
  ``100.005`` at a ``0.01`` tick is refused rather than rounded into a price nobody quoted. Ticks -> EGP conversion
  exists only for reporting.
* **Conservation.** Every match fills one buy lot and one sell lot, so ``total_filled`` counts both sides. Across the
  whole simulation ``total_submitted == total_filled + total_cancelled + total_expired + total_resting`` holds exactly
  in integers; ``conservation()`` computes it from the book's own resting quantity (not from a parallel counter) and
  ``run`` raises instead of returning a summary whose identity is broken.

The driver (``simulate``) builds the event stream from the panel's own closes: the session anchor is the panel's
close-to-close return path carried from ``initial_price`` (a STATED ``initial_price`` must be a whole multiple of
``tick`` and is refused otherwise; a DERIVED one — the panel's first usable close — is snapped to the nearest tick and
the value actually used is reported as ``initial_price_used``), arrivals are Poisson(``arrival_rate``) per session on an
integer time grid, a limit order is priced ``1 + Poisson(1.5)`` ticks away from the LAST TRADED PRICE (not from the
touch): on the passive side of it (a buy below, a sell above) or, with probability 0.25, on the aggressive side of it
(a buy above, a sell below), where the order crosses only if that price reaches the opposite touch. Sizes are exactly ``order_size_lots`` lots, and a fraction
``cancel_prob`` of events cancels a resting order instead of arriving; its target is chosen from the orders still
live at that event time (an order whose expiry is reached at that very event is not a candidate). Everything comes from
``numpy.random.default_rng(seed)``.

Units of the summary (also saved as the ``units`` artifact; keys are not renamed): ``total_*`` order counters,
``filled_buy_lots``, ``filled_sell_lots`` and ``total_unfilled_market_lots`` are in LOTS; ``shares_traded`` is in SHARES
(lots x ``lot``); ``vwap`` and ``initial_price_used`` are EGP per share; ``mean_spread_ticks`` is in ticks.

Limitations: **daily bars cannot validate intraday or order-book behaviour**. This is a generic FIFO core, not the EGX
rulebook: no opening or closing auction, no circuit breakers, no price limits, no hidden or iceberg quantity, no
self-trade prevention, no fees, no latency and no market impact are modelled, and none of them are verified here.
"""
from __future__ import annotations

import heapq
import math
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Decimal
from numbers import Integral
from typing import Any

import numpy as np
import pandas as pd

from egxlab.quant.costs import CostAssumptions
from egxlab.quant.panel import ResearchPanel
from egxlab.quant.workbench import EngineResult, EngineSpec, MethodRefused, ParamSpec, register

VERSION = "lob-sim/2"
SIDES = ("BUY", "SELL")
KINDS = ("LIMIT", "MARKET")
SLOTS_PER_SESSION = 10_000        # integer event-time slots inside one session (the synthetic clock)
PASSIVE_OFFSET_POISSON = 1.5      # a limit order sits 1 + Poisson(1.5) ticks away from the last traded price
AGGRESSIVE_LIMIT_SHARE = 0.25     # a limit order priced that many ticks THROUGH the touch, so it crosses
BUY_SHARE = 0.5                   # side is drawn fair

SPEC = EngineSpec(
    name="orderbook", version=VERSION, title="Price-time-priority limit order book simulation (synthetic flow)",
    summary=("A FIFO matching core (integer ticks and lots, price then time priority, multi-level walking, partial "
             "fills, cancel/expiry/refusal rules, exact share conservation) driven by a seeded synthetic order stream "
             "built from the panel's own closes; fills, event log and book snapshots are saved with the run."),
    panel_kinds=("synthetic", "demo", "staged"),
    params=(
        ParamSpec("n_events", "int", 600, "events generated at most", 10, 20_000),
        ParamSpec("tick", "float", 0.01, "price increment (EGP); prices must be whole multiples of it", 1e-6, 100.0),
        ParamSpec("lot", "int", 1, "share increment; quantities must be whole multiples of it", 1, 100_000),
        ParamSpec("initial_price", "float", 0.0,
                  "price level the stream starts from (EGP); 0 derives it from the panel's first usable close", 0.0, 1e7),
        ParamSpec("arrival_rate", "float", 3.0, "Poisson mean of events per session", 0.1, 200.0),
        ParamSpec("market_order_share", "float", 0.3, "share of arriving orders that are market orders", 0.0, 1.0),
        ParamSpec("cancel_prob", "float", 0.15, "per-event probability of cancelling a resting order instead", 0.0, 1.0),
        ParamSpec("order_size_lots", "int", 5, "size of every synthetic order (lots)", 1, 10_000),
        ParamSpec("depth_levels", "int", 5, "price levels reported per side in each snapshot", 1, 50),
        ParamSpec("expiry_sessions", "int", 2,
                  "limit orders stop being live this many sessions after arrival (0 = no expiry)", 0, 100),
        ParamSpec("max_levels_walked", "int", 3, "price levels an aggressive order may walk (0 = unlimited)", 0, 100),
    ),
    uses_costs=False, min_assets=1,
    limitations=(
        "SYNTHETIC: daily bars cannot validate intraday or order-book behaviour; every price in a result is generated "
        "by the model and is not a market price.",
        "A generic FIFO matching core, not the EGX rulebook: no auctions, circuit breakers, price limits, hidden "
        "quantity, self-trade prevention or fees are modelled.",
        "Order arrivals, offsets, sizes and cancels are stated distributional ASSUMPTIONS (Poisson arrivals, "
        "1 + Poisson(1.5) tick offsets, a fixed lot size), not measured EGX order flow.",
        "No queue position, latency, market impact or adverse selection is modelled; a fill is only what the book's "
        "own stated rules imply.",
    ),
    family="microstructure",
    purpose=("What does a price-time-priority book do with a given order stream: which order trades first, at what "
             "price, and where does the queue end up?"),
    inputs=("close (EGP, only the reference security's close-to-close path sets the session anchor)",),
    timing=("Synthetic intraday event times on an integer slot grid inside each panel session; no intraday data is "
            "read and none is implied."),
    produces=("synthetic_order_flow", "orderbook_fills", "orderbook_depth"),
    comparable=("vwap", "n_fills"),
    evidence="SYNTHETIC_ONLY",
    capability={"backend_complete": "YES", "gui_complete": "YES (quant workbench)", "synthetic_verified": "YES",
                "restricted_historical_tested": "NO (daily bars cannot test intraday book behaviour)",
                "production_data_eligible": "NO", "investment_validated": "NO"})


# ------------------------------------------------------------------------------------- boundary conversions (units)
def to_ticks(price: Any, tick: float) -> int:
    """EGP -> integer ticks, exactly in decimal. A price that is not a whole multiple of ``tick`` is refused."""
    if isinstance(price, bool) or not isinstance(price, (int, float)) or not math.isfinite(float(price)):
        raise MethodRefused(f"price must be a finite number, got {price!r}")
    p, t = Decimal(str(price)), Decimal(str(tick))
    n = int((p / t).to_integral_value(rounding=ROUND_HALF_EVEN))
    if Decimal(n) * t != p:
        raise MethodRefused(f"price {price} is not a whole multiple of the tick {tick}: the book prices in integer ticks, "
                         "so a price off the grid is refused rather than rounded")
    return n


def to_lots(quantity: Any, lot: int) -> int:
    """Share quantity -> integer lots, exactly in decimal. A quantity off the lot grid (or not positive) is refused."""
    if isinstance(quantity, bool) or not isinstance(quantity, (int, float)) or not math.isfinite(float(quantity)):
        raise MethodRefused(f"quantity must be a finite number, got {quantity!r}")
    q = Decimal(str(quantity))
    n = int((q / Decimal(lot)).to_integral_value(rounding=ROUND_HALF_EVEN))
    if Decimal(n) * Decimal(lot) != q:
        raise MethodRefused(f"quantity {quantity} is not a whole multiple of the lot size {lot}: the book trades in whole "
                         "lots, so a quantity off the grid is refused rather than rounded")
    if n <= 0:
        raise MethodRefused(f"quantity must be positive, got {quantity}")
    return n


def to_price(ticks: int, tick: float) -> float:
    """Integer ticks -> EGP for reporting only (never fed back into matching)."""
    return float(Decimal(int(ticks)) * Decimal(str(tick)))


def round_to_ticks(price: float, tick: float) -> int:
    """The nearest integer tick to ``price``, for the synthetic session anchor (which is not a quote or an order)."""
    if not math.isfinite(float(price)) or float(price) <= 0:
        raise MethodRefused(f"anchor price must be finite and positive, got {price!r}")
    return int((Decimal(str(price)) / Decimal(str(tick))).to_integral_value(rounding=ROUND_HALF_EVEN))


# ------------------------------------------------------------------------------------------------------ records
@dataclass(eq=False)
class Order:
    order_id: str
    side: str                       # BUY | SELL
    kind: str                       # LIMIT | MARKET
    price_ticks: int | None         # limit price in ticks; None for a market order
    quantity_lots: int
    seq: int                        # arrival sequence: the time-priority key
    time: int                       # event time (integer slots)
    expiry: int | None
    remaining_lots: int
    status: str = "NEW"             # NEW | RESTING | FILLED | CANCELLED | EXPIRED | UNFILLED

    @property
    def filled_lots(self) -> int:
        return self.quantity_lots - self.remaining_lots

    @property
    def resting(self) -> bool:
        return self.status == "RESTING"


@dataclass(frozen=True)
class Fill:
    seq: int                        # fill sequence (deterministic order of execution)
    time: int
    price_ticks: int
    quantity_lots: int
    aggressor_side: str             # the side of the order that crossed
    aggressor_order_id: str
    passive_order_id: str


# ----------------------------------------------------------------------------------------------------- the book
class OrderBook:
    """A continuous price-time-priority (FIFO) limit order book. Prices in ticks, quantities in lots.

    ``bids`` / ``asks`` map an integer price level to the orders resting there in arrival order (``seq`` ascending).
    All state that decides a fill is integer; the EGP conversions in this module happen at the boundary only."""

    def __init__(self, *, tick: float, lot: int = 1) -> None:
        if isinstance(tick, bool) or not isinstance(tick, (int, float)) or not math.isfinite(float(tick)) or tick <= 0:
            raise MethodRefused(f"tick must be a finite positive number, got {tick!r}")
        if isinstance(lot, bool) or not isinstance(lot, Integral) or int(lot) < 1:
            raise MethodRefused(f"lot must be a positive whole number of shares, got {lot!r}")
        self.tick = float(tick)
        self.lot = int(lot)
        self.bids: dict[int, list[Order]] = {}
        self.asks: dict[int, list[Order]] = {}
        self.orders: dict[str, Order] = {}
        self.fills: list[Fill] = []
        self.cancelled: list[dict[str, Any]] = []
        self.expired: list[dict[str, Any]] = []
        self.last_time: int | None = None
        self._seq = 0
        self._fill_seq = 0
        self._expiry_heap: list[tuple[int, int, str]] = []
        self.total_submitted = 0
        self.filled_buy_lots = 0
        self.filled_sell_lots = 0
        self.total_cancelled_explicit = 0
        self.total_unfilled_market_lots = 0
        self.total_expired = 0

    # ----------------------------------------------------------------------------------------------- counters
    @property
    def total_filled(self) -> int:
        """Lots filled on BOTH sides: every match fills one buy lot and one sell lot."""
        return self.filled_buy_lots + self.filled_sell_lots

    @property
    def total_cancelled(self) -> int:
        """Explicit cancels plus the unfilled remainder of market orders (which never rests)."""
        return self.total_cancelled_explicit + self.total_unfilled_market_lots

    @property
    def total_resting(self) -> int:
        """Lots still resting, computed from the book's own levels rather than from a parallel counter."""
        return sum(o.remaining_lots for book in (self.bids, self.asks) for level in book.values() for o in level)

    def conservation(self) -> dict[str, Any]:
        """The share identity, from the book's own state: submitted == filled + cancelled + expired + resting."""
        filled, cancelled = self.total_filled, self.total_cancelled
        expired, resting = self.total_expired, self.total_resting
        submitted = self.total_submitted
        return {"total_submitted": submitted, "total_filled": filled, "total_cancelled": cancelled,
                "total_cancelled_explicit": self.total_cancelled_explicit,
                "total_unfilled_market_lots": self.total_unfilled_market_lots, "total_expired": expired,
                "total_resting": resting, "filled_buy_lots": self.filled_buy_lots,
                "filled_sell_lots": self.filled_sell_lots,
                "conservation_ok": bool(submitted == filled + cancelled + expired + resting)
                and bool(self.filled_buy_lots == self.filled_sell_lots)}

    # ------------------------------------------------------------------------------------------------- book state
    def levels(self) -> tuple[int, int]:
        """Number of non-empty price levels on each side, uncapped by any depth request."""
        return len(self.bids), len(self.asks)

    def best_bid(self) -> int | None:
        return max(self.bids) if self.bids else None

    def best_ask(self) -> int | None:
        return min(self.asks) if self.asks else None

    def spread_ticks(self) -> int | None:
        """Best ask - best bid in ticks, or None while one side is empty."""
        b, a = self.best_bid(), self.best_ask()
        return None if b is None or a is None else a - b

    def depth(self, n_levels: int) -> dict[str, list[tuple[int, int]]]:
        """Deterministic snapshot: the ``n_levels`` best aggregated (price_ticks, quantity_lots) on each side."""
        if isinstance(n_levels, bool) or not isinstance(n_levels, Integral) or int(n_levels) < 1:
            raise MethodRefused(f"n_levels must be a positive whole number, got {n_levels!r}")
        n = int(n_levels)
        bids = sorted(self.bids.items(), key=lambda kv: -kv[0])[:n]
        asks = sorted(self.asks.items())[:n]
        return {"bids": [(p, sum(o.remaining_lots for o in lvl)) for p, lvl in bids],
                "asks": [(p, sum(o.remaining_lots for o in lvl)) for p, lvl in asks]}

    def resting_ids(self) -> list[str]:
        """Resting order ids in arrival order (deterministic, independent of dict iteration)."""
        rows = sorted((o.seq, o.order_id) for book in (self.bids, self.asks) for lvl in book.values() for o in lvl)
        return [oid for _, oid in rows]

    # -------------------------------------------------------------------------------------------------- helpers
    @staticmethod
    def _check_time(time: Any) -> int:
        if isinstance(time, bool) or not isinstance(time, Integral):
            raise MethodRefused(f"event time must be a whole number of slots, got {time!r}")
        return int(time)

    @staticmethod
    def _check_ticks(value: Any) -> int:
        if isinstance(value, bool) or not isinstance(value, Integral):
            raise MethodRefused(f"price_ticks must be a whole number of ticks, got {value!r}")
        return int(value)

    def _remove_resting(self, o: Order) -> None:
        book = self.bids if o.side == "BUY" else self.asks
        level = book.get(o.price_ticks) if o.price_ticks is not None else None
        if not level:
            return
        rest = [x for x in level if x is not o]
        if rest:
            book[o.price_ticks] = rest
        else:
            del book[o.price_ticks]

    def _advance(self, time: int) -> None:
        """Refuse a non-monotonic event time, then expire everything whose expiry has been reached at ``time``."""
        t = self._check_time(time)
        if self.last_time is not None and t < self.last_time:
            raise MethodRefused(f"event time {t} is earlier than the last processed event time {self.last_time}: the event "
                             "stream must be non-decreasing")
        while self._expiry_heap and self._expiry_heap[0][0] <= t:
            exp, _seq, oid = heapq.heappop(self._expiry_heap)
            o = self.orders.get(oid)
            if o is None or not o.resting or o.expiry != exp:
                continue                        # already filled or cancelled: the heap entry is stale
            self._remove_resting(o)
            o.status = "EXPIRED"
            self.total_expired += o.remaining_lots
            self.expired.append({"order_id": oid, "time": t, "lots": o.remaining_lots})
        self.last_time = t

    def _fill(self, agg: Order, passive: Order, price_ticks: int, q: int) -> None:
        self._fill_seq += 1
        self.fills.append(Fill(seq=self._fill_seq, time=agg.time, price_ticks=price_ticks, quantity_lots=q,
                               aggressor_side=agg.side, aggressor_order_id=agg.order_id,
                               passive_order_id=passive.order_id))
        # a match always fills one buy lot and one sell lot: the passive side is the aggressor's opposite
        self.filled_buy_lots += q
        self.filled_sell_lots += q

    def _match(self, agg: Order, max_levels: int) -> int:
        """Cross ``agg`` against the opposite side, best price first and earliest arrival first. Returns levels walked."""
        opposite = self.asks if agg.side == "BUY" else self.bids
        walked = 0
        while agg.remaining_lots > 0 and opposite:
            if max_levels and walked >= max_levels:
                break
            best = min(opposite) if agg.side == "BUY" else max(opposite)
            if agg.price_ticks is not None:
                if agg.side == "BUY" and best > agg.price_ticks:
                    break
                if agg.side == "SELL" and best < agg.price_ticks:
                    break
            walked += 1
            for passive in list(opposite[best]):
                if agg.remaining_lots <= 0:
                    break
                q = min(agg.remaining_lots, passive.remaining_lots)
                self._fill(agg, passive, best, q)
                agg.remaining_lots -= q
                passive.remaining_lots -= q
                if passive.remaining_lots == 0:
                    passive.status = "FILLED"
                    self._remove_resting(passive)
            if not opposite.get(best):
                opposite.pop(best, None)        # the level may already be gone (its last order was removed above)
        return walked

    # ------------------------------------------------------------------------------------------------ the API
    def submit(self, *, order_id: str, side: str, quantity: float, time: int, price: float | None = None,
               price_ticks: int | None = None, kind: str = "LIMIT", expiry: int | None = None,
               max_levels: int = 0) -> dict[str, Any]:
        """Submit one order. ``quantity`` is in shares and ``price`` in EGP; ``price_ticks`` is the same price already
        in integer ticks (the synthetic driver uses it so no float ever reaches the grid). A limit order needs exactly
        one of ``price`` / ``price_ticks``; a market order needs neither and cannot carry an ``expiry``."""
        if not isinstance(order_id, str) or not order_id or len(order_id) > 64:
            raise MethodRefused(f"order_id must be a short non-empty text, got {order_id!r}")
        if side not in SIDES:
            raise MethodRefused(f"side must be one of {list(SIDES)}, got {side!r}")
        if kind not in KINDS:
            raise MethodRefused(f"kind must be one of {list(KINDS)}, got {kind!r}")
        if order_id in self.orders:
            raise MethodRefused(f"duplicate order id {order_id!r}: an id identifies one order for the life of the book")
        lots = to_lots(quantity, self.lot)
        if isinstance(max_levels, bool) or not isinstance(max_levels, Integral) or int(max_levels) < 0:
            raise MethodRefused(f"max_levels must be a non-negative whole number (0 = unlimited), got {max_levels!r}")
        t = self._check_time(time)
        if kind == "MARKET":
            if price is not None or price_ticks is not None:
                raise MethodRefused("a market order carries no price: it crosses at whatever the book offers")
            if expiry is not None:
                raise MethodRefused("a market order never rests, so it cannot carry an expiry")
            px: int | None = None
        else:
            if (price is None) == (price_ticks is None):
                raise MethodRefused("a limit order needs exactly one of price (EGP) or price_ticks")
            px = to_ticks(price, self.tick) if price_ticks is None else self._check_ticks(price_ticks)
            if px <= 0:
                raise MethodRefused(f"limit price {px} ticks is not positive: the book prices in ticks above zero")
            if expiry is not None:
                exp = self._check_time(expiry)
                if exp <= t:
                    raise MethodRefused(f"expiry {exp} is not after the arrival time {t}: the order would never be live")
                expiry = exp
        self._advance(t)
        self._seq += 1
        o = Order(order_id=order_id, side=side, kind=kind, price_ticks=px, quantity_lots=lots, seq=self._seq, time=t,
                  expiry=expiry, remaining_lots=lots)
        self.orders[order_id] = o
        self.total_submitted += lots
        mark = len(self.fills)
        walked = self._match(o, int(max_levels))
        if o.remaining_lots == 0:
            o.status = "FILLED"
        elif o.kind == "MARKET":
            o.status = "UNFILLED"                                   # never rests: cancelled on arrival
            self.total_unfilled_market_lots += o.remaining_lots
        else:
            o.status = "RESTING"
            book = self.bids if o.side == "BUY" else self.asks
            book.setdefault(px, []).append(o)                       # seq is the highest so far, so arrival order holds
            if o.expiry is not None:
                heapq.heappush(self._expiry_heap, (o.expiry, o.seq, o.order_id))
        return {"order_id": o.order_id, "status": o.status, "filled_lots": o.filled_lots,
                "remaining_lots": o.remaining_lots, "levels_walked": walked, "fills": self.fills[mark:]}

    def cancel(self, order_id: str, *, time: int) -> dict[str, Any]:
        """Cancel a resting order by id. An unknown id, a cancel timestamped before the order's own arrival, and a
        cancel of an order that is not resting (already filled, cancelled or expired, including one whose expiry is reached at
        the cancel time) are all refused, and a refusal leaves the book exactly as it was: no clock advance, no expiries."""
        o = self.orders.get(order_id)
        if o is None:
            raise MethodRefused(f"unknown order id {order_id!r}: there is nothing to cancel")
        t = self._check_time(time)
        if t < o.time:
            raise MethodRefused(f"cancel time {t} precedes order {order_id!r}'s own arrival time {o.time}: an order cannot "
                             "be cancelled before it exists")
        if self.last_time is not None and t < self.last_time:        # refuse before any state changes (see _advance)
            raise MethodRefused(f"event time {t} is earlier than the last processed event time {self.last_time}: the event "
                             "stream must be non-decreasing")
        if not o.resting or (o.expiry is not None and o.expiry <= t):
            status = o.status if not o.resting else "EXPIRED"
            raise MethodRefused(f"order {order_id!r} is {status}, not resting: there is nothing to cancel")
        self._advance(t)                                              # only an accepted cancel moves the clock
        self._remove_resting(o)
        o.status = "CANCELLED"
        self.total_cancelled_explicit += o.remaining_lots
        self.cancelled.append({"order_id": o.order_id, "time": t, "lots": o.remaining_lots})
        return {"order_id": o.order_id, "status": "CANCELLED", "lots": o.remaining_lots}


# ----------------------------------------------------------------------------------------------- the synthetic driver
def _reference_path(panel: ResearchPanel) -> tuple[str, list[tuple[int, float]], int, int]:
    """The reference security, its (row position, close) pairs, and the masked/missing session counts.

    A close is usable when it is present and the return ending on that session is not withheld: the panel's mask says
    that price change may not be used, and a session anchor is a price change.

    Causality rule: the reference is the security with the EARLIEST first usable close (ties go to the panel's column
    order). Whether a security is usable by session t depends only on data up to t, so the choice made for any event at or
    before t never depends on a close that appears after t (choosing "the first security with a usable close anywhere"
    would let a security that lists after t replace the reference and rewrite earlier events)."""
    best: tuple[int, str, list[tuple[int, float]], int, int] | None = None
    for sec in panel.securities:
        col = panel.close[sec].to_numpy(dtype=float)
        mask = panel.withheld[sec].to_numpy(dtype=bool)
        present = np.isfinite(col)
        usable = [(i, float(v)) for i, v in enumerate(col) if present[i] and not mask[i]]
        if usable and (best is None or usable[0][0] < best[0]):
            best = (usable[0][0], sec, usable, int((present & mask).sum()), int((~present).sum()))
    if best is None:
        raise MethodRefused("no security has a usable close: the synthetic order stream is built from the panel's own closes, "
                         "so a panel with no usable close cannot drive a book")
    return best[1], best[2], best[3], best[4]


def simulate(panel: ResearchPanel, p: dict[str, Any], seed: int | None) -> dict[str, Any]:
    """Run the seeded synthetic event stream through a fresh ``OrderBook`` and return the book and its tables.

    Refused events are caught here (``ValueError`` from the book only) and recorded with their reason: that is the
    intended path, not a swallowed failure — the event log keeps the message and the counts."""
    if seed is None:
        raise MethodRefused("an order-book simulation needs a seed (reproducibility)")
    sec, path, n_masked, n_missing = _reference_path(panel)
    tick, lot = float(p["tick"]), int(p["lot"])
    rng = np.random.default_rng(seed)
    book = OrderBook(tick=tick, lot=lot)
    base_close = path[0][1]
    if p["initial_price"] > 0:                          # a STATED price must be on the tick grid: it is refused
        start_ticks, derived = to_ticks(float(p["initial_price"]), tick), False
    else:                                               # a DERIVED price is snapped to the grid and reported as used
        start_ticks, derived = max(round_to_ticks(base_close, tick), 1), True
    start = to_price(start_ticks, tick)
    size_lots = int(p["order_size_lots"])
    cap = int(p["n_events"])
    events: list[dict[str, Any]] = []
    snaps: list[dict[str, Any]] = []
    refusals: list[dict[str, Any]] = []
    spreads: list[int] = []
    max_levels_used = 0
    last_ticks = start_ticks
    for i, close in path:
        if len(events) >= cap:
            break
        anchor = max(round_to_ticks(start * (close / base_close), tick), 1)
        last_ticks = anchor
        want = min(int(rng.poisson(float(p["arrival_rate"]))), cap - len(events))
        if want <= 0:
            continue
        offsets = np.sort(rng.integers(0, SLOTS_PER_SESSION, size=want))
        for k in range(want):
            t = i * SLOTS_PER_SESSION + int(offsets[k])
            row: dict[str, Any] = {"seq": len(events) + 1, "session": panel.sessions[i].isoformat(), "time": t,
                                   "type": "", "side": "", "price": None, "quantity": None, "status": "",
                                   "filled": 0, "remaining": 0, "levels_walked": 0, "note": ""}
            try:
                # cancel targets are the orders still live AT t: one whose expiry is reached at t is removed before the
                # event, so it is not a candidate (otherwise the intended cancel would be refused as EXPIRED)
                ids = [x for x in book.resting_ids() if book.orders[x].expiry is None or book.orders[x].expiry > t]
                if ids and rng.random() < float(p["cancel_prob"]):
                    oid = ids[int(rng.integers(len(ids)))]
                    o = book.orders[oid]
                    r = book.cancel(oid, time=t)
                    row.update(type="CANCEL", side=o.side, price=to_price(o.price_ticks, tick),
                               quantity=r["lots"] * lot, status="CANCELLED")
                else:
                    side = "BUY" if rng.random() < BUY_SHARE else "SELL"
                    if rng.random() < float(p["market_order_share"]):
                        r = book.submit(order_id=f"o{row['seq']:06d}", side=side, quantity=size_lots * lot, time=t,
                                        kind="MARKET", max_levels=int(p["max_levels_walked"]))
                        row.update(type="MARKET", price=None)
                    else:
                        k_ticks = 1 + int(rng.poisson(PASSIVE_OFFSET_POISSON))
                        through = rng.random() < AGGRESSIVE_LIMIT_SHARE      # priced through the touch: it crosses
                        step = k_ticks if (side == "BUY") == through else -k_ticks
                        px = last_ticks + step
                        if px < 1:
                            raise MethodRefused(f"synthetic order priced at {px} ticks is not positive: refused")
                        expiry = (i + int(p["expiry_sessions"])) * SLOTS_PER_SESSION if p["expiry_sessions"] > 0 else None
                        r = book.submit(order_id=f"o{row['seq']:06d}", side=side, quantity=size_lots * lot, time=t,
                                        price_ticks=px, kind="LIMIT", expiry=expiry,
                                        max_levels=int(p["max_levels_walked"]))
                        row.update(type="LIMIT", price=to_price(px, tick))
                    row.update(side=side, quantity=size_lots * lot, status=r["status"],
                               filled=r["filled_lots"] * lot, remaining=r["remaining_lots"] * lot,
                               levels_walked=r["levels_walked"])
                    if r["fills"]:
                        last_ticks = r["fills"][-1].price_ticks           # the last traded price moves the stream
            except ValueError as e:                                          # the book's own refusal path
                row.update(status="REFUSED", note=str(e))
                refusals.append({"seq": row["seq"], "time": t, "reason": str(e)})
            events.append(row)
            b_levels, a_levels = book.levels()
            max_levels_used = max(max_levels_used, b_levels, a_levels)
            snap = book.depth(int(p["depth_levels"]))
            for name, ladder in (("BID", snap["bids"]), ("ASK", snap["asks"])):
                for lvl, (pxt, qty) in enumerate(ladder):
                    snaps.append({"seq": row["seq"], "time": t, "session": row["session"], "side": name, "level": lvl,
                                  "price_ticks": pxt, "price": to_price(pxt, tick), "quantity": qty * lot})
            s = book.spread_ticks()
            if s is not None:
                spreads.append(s)
    return {"book": book, "events": pd.DataFrame(events, columns=["seq", "session", "time", "type", "side", "price",
                                                                  "quantity", "status", "filled", "remaining",
                                                                  "levels_walked", "note"]).set_index("seq"),
            "fills": _fills_frame(book, tick), "book_snapshots": pd.DataFrame(
                snaps, columns=["seq", "time", "session", "side", "level", "price_ticks", "price", "quantity"]),
            "info": {"reference_security": sec, "initial_price_used": to_price(start_ticks, tick),
                     "initial_price_derived": derived,
                     "sessions_used": len(path), "sessions_masked": n_masked, "sessions_missing": n_missing,
                     "events_capped_by_sessions": len(events) < cap, "refusals": refusals,
                     "mean_spread_ticks": float(np.mean(spreads)) if spreads else None,
                     "max_depth_levels_used": int(max_levels_used)}}


def _fills_frame(book: OrderBook, tick: float) -> pd.DataFrame:
    rows = [{"seq": f.seq, "time": f.time, "price": to_price(f.price_ticks, tick), "quantity": f.quantity_lots * book.lot,
             "aggressor_side": f.aggressor_side, "aggressor_order_id": f.aggressor_order_id,
             "passive_order_id": f.passive_order_id, "price_ticks": f.price_ticks,
             "quantity_lots": f.quantity_lots} for f in book.fills]
    return pd.DataFrame(rows, columns=["seq", "time", "price", "quantity", "aggressor_side", "aggressor_order_id",
                                       "passive_order_id", "price_ticks", "quantity_lots"]).set_index("seq")


# --------------------------------------------------------------------------------------------------- the engine
def _units(lot: int) -> dict[str, Any]:
    """Lots versus shares for every summary quantity (the summary keys keep their names; this map states the unit)."""
    lots = "lots (1 lot = `lot` shares)"
    out = {k: lots for k in ("total_submitted", "total_filled", "total_resting", "total_cancelled",
                             "total_cancelled_explicit", "total_unfilled_market_lots", "total_expired",
                             "filled_buy_lots", "filled_sell_lots")}
    out.update({"shares_traded": f"shares (= traded lots x lot, lot = {lot})",
                "n_events / n_fills / n_refused / n_cancelled / n_expired": "event or order COUNTS (not lots, not shares)",
                "total_filled_note": "counts both sides of every match, so total_filled = filled_buy_lots + filled_sell_lots "
                                     "= 2 x traded lots",
                "vwap / initial_price_used": "EGP per share (synthetic)", "mean_spread_ticks": "ticks",
                "tick": "EGP per tick", "lot": "shares per lot",
                "events.quantity / fills.quantity / book_snapshots.quantity": "shares"})
    return out


@register(SPEC)
def run(panel: ResearchPanel, p: dict[str, Any], seed: int | None, cost: CostAssumptions) -> EngineResult:
    out = simulate(panel, p, seed)
    book, info = out["book"], out["info"]
    cons = book.conservation()
    if not cons["conservation_ok"]:
        raise AssertionError(f"share conservation is broken and the run is not reportable: {cons}")
    fills = out["fills"]
    lots = int(fills["quantity_lots"].sum()) if len(fills) else 0
    vwap = (float((fills["price"] * fills["quantity"]).sum() / fills["quantity"].sum())
            if len(fills) and fills["quantity"].sum() > 0 else None)
    summary = {"n_events": int(len(out["events"])), "n_fills": int(len(fills)),
               "n_refused": len(info["refusals"]), "n_cancelled": len(book.cancelled), "n_expired": len(book.expired),
               "total_submitted": cons["total_submitted"], "total_filled": cons["total_filled"],
               "total_resting": cons["total_resting"], "conservation_ok": cons["conservation_ok"],
               "mean_spread_ticks": info["mean_spread_ticks"], "max_depth_levels_used": info["max_depth_levels_used"],
               "vwap": vwap,
               # the counters behind the identity, so nothing is hidden inside a total
               "total_cancelled": cons["total_cancelled"],
               "total_cancelled_explicit": cons["total_cancelled_explicit"],
               "total_unfilled_market_lots": cons["total_unfilled_market_lots"],
               "total_expired": cons["total_expired"], "filled_buy_lots": cons["filled_buy_lots"],
               "filled_sell_lots": cons["filled_sell_lots"], "shares_traded": lots * int(p["lot"]),
               "reference_security": info["reference_security"], "initial_price_used": info["initial_price_used"],
               "initial_price_derived": bool(info["initial_price_derived"]),
               "tick": float(p["tick"]), "lot": int(p["lot"]), "sessions_used": info["sessions_used"],
               "sessions_masked": info["sessions_masked"], "sessions_missing": info["sessions_missing"],
               "events_capped_by_sessions": bool(info["events_capped_by_sessions"]),
               "price_note": "SYNTHETIC book prices generated by the model; not market prices",
               "result_basis": "matching-core demonstration, not an executable or measurable market result"}
    counts = {**cons, "n_events": summary["n_events"], "n_fills": summary["n_fills"],
              "n_refused": summary["n_refused"], "n_cancelled": summary["n_cancelled"],
              "n_expired": summary["n_expired"], "refusals": info["refusals"],
              "cancels": book.cancelled, "expiries": book.expired}
    return EngineResult(summary, {"events": out["events"], "fills": fills, "book_snapshots": out["book_snapshots"],
                                  "summary_counts": counts, "units": _units(int(p["lot"]))})


__all__ = ["SPEC", "run", "OrderBook", "Order", "Fill", "simulate", "to_ticks", "to_lots", "to_price",
           "round_to_ticks", "SIDES", "KINDS"]
