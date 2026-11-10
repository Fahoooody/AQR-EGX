"""Shared execution definition (``execution-definition/2``, DR-009 section 9).

One definition of how a long-only top-k candidate trades, used by the research runner's target construction
(``research.runner.simulate_variant``), by the continuous portfolio replay (``research.continuous``) and by the daily
paper lane for an approval whose evidence is a continuous-replay FIXED_CANDIDATE (``daily-lane/2``). It fixes:

* **Decision inputs** at a decision session ``s``, read from bars recorded by the decision cutoff (the last
  instant of ``s``'s local calendar day in Africa/Cairo: 23:59:59, and where that wall time occurs twice, its final
  occurrence; ``knowledge`` clock): the factor value, the median traded value over ``liq_window`` (close x
  volume where value is missing), the volume on ``s``, the close known at the cutoff, and the universe
  (``identity.master.universe`` LISTED on ``s``).
* **Eligibility and ranking:** in the universe, finite factor, volume > 0 on ``s``, liquidity >= ``min_adv_egp``, and,
  only when the optional ``min_factor`` is set (time-series momentum/trend), a factor strictly above it (the key is
  then part of the body; bodies without it are unchanged); factor descending, ties by security id; the first ``top_k``.
* **Targets:** equal weight ``equity x (1 - cash_buffer) / top_k``, equity marked at the closes known at the cutoff;
  only differences above ``min_trade_frac x equity`` trade; holdings outside the targets are sold in full; sells come
  before buys. One order ID per (decision, security), so the owner fee is charged once per executed order ID.
* **Sizing:** a buy is a value target converted at its first eligible session's price into the largest lot multiple
  whose notional plus modeled fees fits the target (fee-inclusive); a sell is a share quantity.
* **Rebalance timing and order lifetime:** a decision every ``rebalance`` sessions; an order's first eligible session
  must come within ``min(5, n)`` sessions of the interval of ``n`` sessions, a remainder carries through the interval,
  and whatever is unfilled at the interval's end is rejected by the replay with its own reason.
* **Corporate actions inside an interval** (``replay_interval``, DR-009 section 4a): a share-changing action with a
  sourced (VERIFIED) factor cancels the security's live orders (``CANCELLED_FOR_ACTION``) and reissues them with their
  remaining value or adjusted quantity and remaining lifetime; a confirmed cash dividend books its entitlement at the
  ex-date open and its payment at the payment session while live orders carry on unchanged; anything else withholds
  the result (``UNSUPPORTED_ACTION_ADJUSTMENT`` / ``DIVIDEND_UNCONFIRMED``).
* **Context:** the cost profile, broker and plan, rule origins, knowledge clock and data origin, and the market rules in
  force for the replay (lot, participation cap, settlement, price limit, tick). A deployment whose applicable rules,
  costs or identity rule differ from the evaluated ones is refused with a reason (``deployment_problems``).

No risk overlay is part of the definition: a daily lane that would apply one changes trades and is not this definition.
The legacy ``simulate_variant`` keeps its own replay conventions (fee-exclusive conversion, ``carry_sessions = 0``) for
its existing evidence; it shares the inputs, ranking and target construction. Nothing here places an order: the daily
lane only proposes orders to the owner, who executes manually.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date, datetime, time, timezone
from decimal import ROUND_FLOOR, Decimal
from typing import Any, Callable, Mapping, Sequence
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from egxlab import contracts as C
from egxlab.contracts import Record, content_hash
from egxlab.execution.replay import OpenOrder, Order, ReplayParams, simulate
from egxlab.execution.rules import LAB_SCOPE, RuleBook, TradeContext, UnknownRule
from egxlab.ledger.book import BookState, derive_corporate_action_events

# /2: the decision cutoff is the FINAL occurrence of local 23:59:59 (it was the first, fold 0, in /1; the two differ by
# an hour on a repeated-hour day). Stored /1 bodies are never rewritten and are refused for deployment.
DEFINITION_VERSION = "execution-definition/2"
PARAM_KEYS = ("cash_buffer", "liq_window", "min_adv_egp", "min_trade_frac", "price_basis", "rebalance", "top_k")
EXECUTION_KEYS = ("knowledge", "allow_rule_origins", "required_cost_rules", "cost_profile", "broker", "broker_plan")
REPLAY_RULE_TYPES = (C.RuleType.LOT_SIZE, C.RuleType.MAX_PARTICIPATION, C.RuleType.SETTLEMENT_LAG_SESSIONS,
                     C.RuleType.PRICE_LIMIT, C.RuleType.TICK_SIZE)
UNIVERSE_RULE = "identity.master.universe(LISTED) on the decision session"
SIZING_RULE = "buy: value target, fee-inclusive lot conversion at the first eligible session's price; sell: quantity"
LIFETIME_RULE = "first eligible session within min(5, interval sessions); carry through the interval; one ID per decision"
CANCELLED_FOR_ACTION = "CANCELLED_FOR_ACTION"
UNSUPPORTED_ACTION_ADJUSTMENT = "UNSUPPORTED_ACTION_ADJUSTMENT"
DIVIDEND_UNCONFIRMED = "DIVIDEND_UNCONFIRMED"
A = C.CorporateActionType
SHARE_CHANGING = (A.STOCK_SPLIT, A.BONUS_SHARES, A.REVERSE_SPLIT)
BOUNDARY_TYPES = (*SHARE_CHANGING, A.CASH_DIVIDEND, A.RIGHTS_ISSUE, A.DELISTING)   # RENAME changes no position
FILLS = (C.LedgerEventType.BUY_FILL, C.LedgerEventType.SELL_FILL)
IGNORED_ACTIONS = (C.Verification.REJECTED, C.Verification.SUPERSEDED)    # not facts: never a boundary
CAIRO = ZoneInfo("Africa/Cairo")
Q2 = Decimal("0.01")


def _end_of_local_day(s: date, zone: ZoneInfo) -> datetime:
    """The last whole second of ``s`` in ``zone`` (local 23:59:59), as a UTC instant. Where that wall time occurs twice
    (a repeated hour at the end of the day) it is the FINAL occurrence (``fold=1``); if it does not exist (a skipped
    day end) a ``ValueError`` is raised: nothing is approximated. The result is checked to round-trip to ``s`` 23:59:59."""
    local = datetime.combine(s, time(23, 59, 59), tzinfo=zone).replace(fold=1)
    u = local.astimezone(timezone.utc)
    back = u.astimezone(zone)
    if (back.date(), back.time()) != (s, time(23, 59, 59)):
        raise ValueError(f"local 23:59:59 on {s} does not exist in {zone.key}; the decision cutoff cannot be placed")
    return u


def decision_cutoff(s: date) -> datetime:
    """Decision time of session ``s`` (``execution-definition/2``): the last instant of the session's local calendar
    day in Africa/Cairo (after the close, before the next session): 23:59:59, and on a day where that wall time occurs
    twice, its final occurrence (``fold=1``), as UTC. If 23:59:59 does not exist that day, ``ValueError`` (fail closed).
    ``/1`` used the first occurrence (``fold=0``), up to an hour earlier on such a day. Other time helpers
    (``extract.common.end_of_day_cairo``, library, discovery, calendar) are deliberately unchanged."""
    return _end_of_local_day(s, CAIRO)


def param_projection(params: Mapping[str, Any]) -> dict[str, Any]:
    """The parameters that identify a definition: PARAM_KEYS, plus the optional ``min_factor`` floor (as a float) only
    when set. Every identity built from parameters (definition bodies, strategy bindings) uses this one projection."""
    p = {k: params.get(k) for k in PARAM_KEYS}
    if params.get("min_factor") is not None:       # optional floor (time-series momentum/trend); absent bodies are unchanged
        p["min_factor"] = float(params["min_factor"])
    return p


def definition(expr: dict, params: Mapping[str, Any], execution: Mapping[str, Any], origin: str) -> dict[str, Any]:
    """The canonical body of one execution definition (stored in the evaluation trial and the strategy specification)."""
    return {"version": DEFINITION_VERSION, "expr": expr, "params": param_projection(params),
            "execution": {k: execution.get(k) for k in EXECUTION_KEYS}, "origin": origin, "universe": UNIVERSE_RULE,
            "sizing": SIZING_RULE, "order_lifetime": LIFETIME_RULE}


def definition_id(body: Mapping[str, Any]) -> str:
    return "xdef_" + content_hash(dict(body))[:24]


@dataclass(frozen=True)
class DecisionInputs:
    """Everything a decision at ``session`` reads, as known at its cutoff."""
    session: date
    factor: pd.Series        # factor value per security on the session
    liquidity: pd.Series     # median traded value over liq_window
    volume: pd.Series        # volume on the session
    close: pd.Series         # last close known at the cutoff, per security in the window (forward-filled)
    universe: frozenset[str]
    close_session: pd.Series = field(default_factory=lambda: pd.Series(dtype=object))   # the session of that close


def decision_inputs(store, expr: dict, s: date, calendar: Sequence[date], *, lookback_n: int, liq_window: int,
                    knowledge: str, origin: C.Origin, cutoff: datetime) -> DecisionInputs:
    """Point-in-time inputs at decision session ``s`` (bars recorded by ``cutoff``, ``knowledge`` clock)."""
    from egxlab.features.ops import evaluate
    from egxlab.features.snapshots import build_panels
    from egxlab.identity import master
    from egxlab.marketdata import bars_asof

    i = list(calendar).index(s)
    start = calendar[max(0, i - max(lookback_n, liq_window) - 1)]
    df = bars_asof(store, cutoff, knowledge=knowledge, origins=[origin], start=start, end=s)
    panels = build_panels(df, s)
    fac = evaluate(expr, panels, _validated=True).loc[s]
    vt = panels["value_traded"].where(panels["value_traded"].notna(), panels["close"] * panels["volume"])
    liq = vt.iloc[-liq_window:].median(skipna=True) if len(vt) >= liq_window else vt.median() * np.nan
    close = panels["close"].ffill().iloc[-1] if len(panels["close"]) else pd.Series(dtype=float)
    seen = panels["close"].apply(lambda col: col.last_valid_index()) if len(panels["close"]) else pd.Series(dtype=object)
    return DecisionInputs(s, fac, liq, panels["volume"].loc[s], close, frozenset(master.universe(store, s)), seen)


def definition_inputs(store, body: Mapping[str, Any], s: date, calendar: Sequence[date], *, origin: C.Origin,
                      cutoff: datetime | None = None) -> DecisionInputs:
    """``decision_inputs`` for a definition body at its own decision cutoff (or an earlier ``cutoff``)."""
    from egxlab.features.spec import lookback

    cut = decision_cutoff(s) if cutoff is None else min(cutoff, decision_cutoff(s))
    return decision_inputs(store, body["expr"], s, calendar, lookback_n=lookback(body["expr"]),
                           liq_window=int(body["params"]["liq_window"]), knowledge=body["execution"]["knowledge"],
                           origin=origin, cutoff=cut)


def rank(inputs: DecisionInputs, params: Mapping[str, Any]) -> list[str]:
    """Eligible securities ranked by factor (descending, ties by id), the first ``top_k``. With the optional
    ``min_factor`` only a factor strictly above it is eligible (an unfilled slot's target stays in cash)."""
    fac, liq, vol = inputs.factor, inputs.liquidity, inputs.volume
    floor = params.get("min_factor")
    elig = [sec for sec in fac.index if sec in inputs.universe and np.isfinite(fac[sec]) and pd.notna(vol.get(sec))
            and vol.get(sec, 0) > 0 and pd.notna(liq.get(sec)) and liq[sec] >= float(params["min_adv_egp"])
            and (floor is None or float(fac[sec]) > float(floor))]
    return sorted(elig, key=lambda x: (-float(fac[x]), x))[: int(params["top_k"])]


def target_orders(shares: Mapping[str, Decimal], ranked: Sequence[str], equity: Decimal, prices: Mapping[str, Any],
                  params: Mapping[str, Any], s: date, tag: str = "") -> list[Order]:
    """Sells (holdings outside the targets, then reductions) before buys (value targets) for one decision at ``s``."""
    k = int(params["top_k"])
    tgt = (equity * Decimal(str(1 - float(params["cash_buffer"]))) / Decimal(k)) if ranked else Decimal(0)
    thr = equity * Decimal(str(params["min_trade_frac"]))
    sells, buys = [], []
    for sec, q in sorted(shares.items()):
        if q > 0 and sec not in ranked:
            sells.append(Order(f"{s}{tag}:{sec}:S", sec, "SELL", s, quantity=q))
    for sec in ranked:
        px = Decimal(str(prices[sec]))
        diff = tgt - shares.get(sec, Decimal(0)) * px
        if diff > thr:
            buys.append(Order(f"{s}{tag}:{sec}:B", sec, "BUY", s, target_value=diff.quantize(Decimal("0.01"))))
        elif diff < -thr:
            q = (-diff / px).to_integral_value(rounding=ROUND_FLOOR)
            if q > 0:
                sells.append(Order(f"{s}{tag}:{sec}:S", sec, "SELL", s, quantity=q))
    return sells + buys


def decide(x: DecisionInputs, body: Mapping[str, Any], book: BookState,
           untradable: frozenset[str] | set[str] = frozenset(),
           events: Sequence[C.LedgerEvent] = ()) -> tuple[list[str], Decimal, list[Order]]:
    """One decision of the definition against the current ``book``: (ranked targets, equity at the cutoff, orders).
    ``events``: the book's events, so a held security's last close before a share adjustment is marked adjusted."""
    p = body["params"]
    ranked = [sec for sec in rank(x, p) if sec not in untradable]
    held = {k: v for k, v in book.shares.items() if v and k not in untradable}
    eq = book.equity(held_prices(book.shares, x.close, x.session, x.close_session, events))
    return ranked, eq, target_orders(held, ranked, eq, x.close, p, x.session)


def adjusted_close(sec: str, close: Decimal, close_session: date | None, s: date,
                   events: Sequence[C.LedgerEvent]) -> Decimal:
    """A close observed on ``close_session`` expressed in the shares held on ``s``: divided by the factor of every share
    adjustment booked for ``sec`` after that session (a split while the security had no bar)."""
    if close_session is None:
        return close
    f = Decimal(1)
    for e in events:
        if (e.event_type == C.LedgerEventType.SHARE_ADJUSTMENT and e.security_id == sec and e.price
                and close_session < e.event_date <= s):
            f *= e.price
    return close / f


def replay_params(body: Mapping[str, Any], *, interval_sessions: int, account_id: str, origin: C.Origin,
                  recorded_at: datetime, cost_model: Any, context_for: Callable[[str], TradeContext] | None = None,
                  release_open_at_end: bool = False, process_from: date | None = None) -> ReplayParams:
    """The replay conventions of the definition for one decision interval of ``interval_sessions`` sessions."""
    ex, p = body["execution"], body["params"]
    n = max(1, int(interval_sessions))
    return ReplayParams(account_id=account_id, price_basis=p["price_basis"], max_wait_sessions=min(5, n), carry_sessions=n,
                        strict=True, required_cost_rules=tuple(C.RuleType(x) for x in ex["required_cost_rules"]),
                        origin=origin, recorded_at=recorded_at, cost_model=cost_model, context_for=context_for,
                        carry_is_new_order=False, fee_inclusive_targets=True, release_open_at_end=release_open_at_end,
                        process_from=process_from)


# ------------------------------------------------------------------ one decision interval
@dataclass
class IntervalOutcome:
    fills: list[C.LedgerEvent] = field(default_factory=list)
    action_events: list[C.LedgerEvent] = field(default_factory=list)   # entitlements, adjustments, payments booked
    rejections: list[tuple[str, str]] = field(default_factory=list)    # (order id, the replay's own reason)
    cancellations: list[dict[str, Any]] = field(default_factory=list)
    withheld: list[str] = field(default_factory=list)
    unknowns: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    open: list[OpenOrder] = field(default_factory=list)                # live at the end of an unfinished interval
    replaced: dict[str, str] = field(default_factory=dict)             # replacement order id -> original order id


def book_state(book: BookState) -> dict[str, Any]:
    """Comparable snapshot of a book: positions, settled cash, pending flows and receivables."""
    return {"shares": {k: v for k, v in sorted(book.shares.items()) if v}, "cash_settled": book.cash_settled,
            "pending": sorted((str(p.settle_date), p.amount) for p in book.pending.values()),
            "receivables": sorted((r.key, r.outstanding) for r in book.receivables.values())}


def replay_interval(book: BookState, events: list[C.LedgerEvent], orders: Sequence[Order], d: date,
                    sessions: Sequence[date], n_planned: int, bars: pd.DataFrame, calendar: Sequence[date],
                    actions: Sequence[C.CorporateAction], rulebook: RuleBook, params: ReplayParams, *, lane: C.Lane,
                    account_id: str, origin: C.Origin, trade_context: Callable[[str, date], TradeContext],
                    untradable: set[str], complete: bool,
                    on_session: Callable[[date, list[C.LedgerEvent]], None] | None = None) -> IntervalOutcome:
    """Replay the orders of the decision at ``d`` over ``sessions`` (the interval's sessions processed now, in order) of
    an interval of ``n_planned`` sessions, in the owned ``book`` (mutated: fills and corporate-action events are applied
    session by session and appended to ``events``). ``complete``: the interval ends with ``sessions[-1]`` and the replay
    rejects what is unfilled; otherwise live orders are returned in ``open`` (an interval still running)."""
    out = IntervalOutcome()
    sess = list(sessions)
    if not sess:
        out.open = [OpenOrder(o, o.quantity) for o in orders]
        return out
    cal = list(calendar)
    live: list[OpenOrder] = [OpenOrder(o, o.quantity) for o in orders]
    at_risk = {k for k, v in book.shares.items() if v} | {o.security_id for o in orders}

    def on_or_after(day: date) -> date | None:
        return next((s for s in cal if s >= day), None)

    on: dict[date, list[C.CorporateAction]] = {}
    pays: dict[date, list[C.CorporateAction]] = {}
    for a in actions:
        if a.action_type not in BOUNDARY_TYPES or a.verification in IGNORED_ACTIONS:
            continue
        if a.ex_date is None:                      # an undated rights issue or delisting of a security at risk
            if a.security_id in at_risk:
                out.withheld.append(f"{UNSUPPORTED_ACTION_ADJUSTMENT}: {a.action_type.value} {a.action_id} of "
                                    f"{a.security_id} has no ex-date")
            continue
        e = on_or_after(a.ex_date)
        if e is not None and d < e <= sess[-1] and a.security_id in at_risk:
            on.setdefault(e, []).append(a)
        if a.action_type == A.CASH_DIVIDEND and a.verification == C.Verification.VERIFIED and a.payment_date:
            ps = on_or_after(a.payment_date)
            if ps is not None and d < ps <= sess[-1] and (a.security_id in at_risk or any(
                    r.reference_id == a.action_id for r in book.receivables.values())):
                pays.setdefault(ps, []).append(a)
    cuts = set(on) | set(pays)
    segments: list[list[date]] = [[]]
    for s in sess:
        if s in cuts and segments[-1]:
            segments.append([])
        segments[-1].append(s)

    for g, seg in enumerate(segments):
        b = seg[0]
        if b in cuts:
            live = _boundary(b, on.get(b, []), pays.get(b, []), live, book, events, out, rulebook, params,
                             before_n=cal.index(b) - cal.index(d) - 1, n_planned=n_planned, lane=lane,
                             account_id=account_id, origin=origin, trade_context=trade_context, untradable=untradable)
        # the whole interval so far as context (process_from=b): previous closes for the limit-lock test are the same
        # as in one unsplit call, even for a security without a bar on the session before b
        seg_bars = bars[(bars["session"] >= d) & (bars["session"] <= seg[-1])]
        last = g == len(segments) - 1
        res = simulate((), seg_bars, rulebook, book,
                       replace(params, process_from=b, release_open_at_end=not (last and complete)), carried=live)
        live = res.open
        out.rejections += [(o.order_id, r) for o, r in res.rejections]
        out.unknowns += [u for u in res.unknowns if u not in out.unknowns]
        for s in seg:
            day = [e for e in res.fills if e.event_date == s]
            for e in day:
                book.apply(e)
                events.append(e)
                out.fills.append(e)
            book.advance(s)
            if on_session is not None:
                on_session(s, day)
        if book_state(book) != book_state(res.book):
            out.withheld.append(f"BOOK_MISMATCH: the owned book differs from the replay copy after {seg[-1]}")
    out.open = live
    return out


def _boundary(b: date, acts: list[C.CorporateAction], pays: list[C.CorporateAction], live: list[OpenOrder],
              book: BookState, events: list[C.LedgerEvent], out: IntervalOutcome, rulebook: RuleBook, params: ReplayParams,
              *, before_n: int, n_planned: int, lane: C.Lane, account_id: str, origin: C.Origin,
              trade_context: Callable[[str, date], TradeContext], untradable: set[str]) -> list[OpenOrder]:
    """Before ``b``'s fills: apply the actions taking effect at ``b`` to the owned book and adjust live orders
    (DR-009 section 4a). ``before_n``: interval sessions before ``b``. Returns the orders live after the boundary."""
    by_sec: dict[str, list[C.CorporateAction]] = {}
    for a in acts:
        by_sec.setdefault(a.security_id, []).append(a)
    rest_n = n_planned - before_n                      # sessions from b to the interval end

    def executed(st: OpenOrder) -> Decimal:
        return sum((q for q, _, _ in st.executions), Decimal(0))

    def cancel(st: OpenOrder, reason: str, detail: str) -> dict[str, Any]:
        c = {"order_id": st.order.order_id, "session": b, "reason": reason, "detail": detail,
             "executed": executed(st), "remaining": st.remaining}
        out.cancellations.append(c)
        return c

    def book_action(a: C.CorporateAction) -> None:
        for e in derive_corporate_action_events([a], events, lane, account_id, allow_origins=(origin,),
                                                recorded_at=params.recorded_at):
            book.apply(e)
            events.append(e)
            out.action_events.append(e)

    for sec in sorted(by_sec):
        group = by_sec[sec]
        held_open = book.shares.get(sec, Decimal(0))
        changing = [a for a in group if a.action_type in SHARE_CHANGING]
        divs = [a for a in group if a.action_type == A.CASH_DIVIDEND]
        other = [a for a in group if a not in changing and a not in divs]
        why = ""
        if len(group) > 1:
            why = f"{len(group)} actions of {sec} take effect at {b} without a sourced combined factor"
        elif other:
            why = f"{other[0].action_type.value} {other[0].action_id} of {sec} has no supported adjustment"
        elif changing and changing[0].verification != C.Verification.VERIFIED:
            why = (f"{changing[0].action_type.value} {changing[0].action_id} of {sec} has no sourced factor "
                   f"({changing[0].verification.value})")
        elif changing and (held_open * changing[0].share_factor) % 1:
            why = (f"{changing[0].action_type.value} {changing[0].action_id} of {sec}: {held_open} x "
                   f"{changing[0].share_factor} leaves a fractional share and cash in lieu has no sourced rule")
        if why:
            for st in live:
                if st.order.security_id == sec:
                    cancel(st, UNSUPPORTED_ACTION_ADJUSTMENT, why)
            live = [st for st in live if st.order.security_id != sec]
            untradable.add(sec)
            out.withheld.append(f"{UNSUPPORTED_ACTION_ADJUSTMENT}: {why}")
            continue
        if divs:
            a = divs[0]
            if a.verification == C.Verification.VERIFIED and a.payment_date is not None:
                book_action(a)                     # entitlement of holders at b's open; live orders unchanged
            elif held_open > 0:
                out.withheld.append(f"{DIVIDEND_UNCONFIRMED}: {a.action_id} of {sec} at {b} "
                                    f"({a.verification.value}, payment date {a.payment_date})")
            continue
        a = changing[0]                            # cancel, apply the action, replace (adjust and reissue)
        m = a.share_factor
        book_action(a)
        kept: list[OpenOrder] = []
        for st in live:
            o = st.order
            if o.security_id != sec:
                kept.append(st)
                continue
            c = cancel(st, CANCELLED_FOR_ACTION, f"{a.action_type.value} {a.action_id} (x{m}) at {b}: executed "
                       f"{executed(st)}, remaining {st.remaining}" + (f"; {st.last_reason}" if st.last_reason else ""))
            if st.attempted:                       # its remainder was carrying: the rest of the interval
                wait = rest_n
            else:                                  # its own remaining wait (a replacement's clock started at its issue)
                wait = (st.max_wait_sessions if st.max_wait_sessions is not None else params.max_wait_sessions) - st.waited
            if wait < 1:
                continue
            new_id = f"{o.order_id}~{b.isoformat()}"
            if o.side == "BUY" and o.target_value is not None:
                spent = sum((q * px for q, px, _ in st.executions), Decimal(0)) + sum(
                    (e.fees for e in events if e.reference_id == o.order_id and e.event_type in FILLS), Decimal(0))
                rem = (o.target_value - spent).quantize(Q2)
                if rem <= 0:
                    continue
                rep = OpenOrder(Order(new_id, sec, "BUY", o.signal_session, target_value=rem), None,
                                max_wait_sessions=wait, carry_sessions=rest_n)
            elif o.side == "SELL" and o.quantity is not None:
                q = rulebook.round_lot((st.remaining if st.remaining is not None else o.quantity) * m, b,
                                       trade_context(sec, o.signal_session))
                if q <= 0:
                    continue
                rep = OpenOrder(Order(new_id, sec, "SELL", o.signal_session, quantity=q), q,
                                max_wait_sessions=wait, carry_sessions=rest_n)
            else:
                c["reason"] = UNSUPPORTED_ACTION_ADJUSTMENT
                out.withheld.append(f"{UNSUPPORTED_ACTION_ADJUSTMENT}: the order form of {o.order_id} cannot be adjusted")
                untradable.add(sec)
                continue
            c.update(replaced_by=new_id, replacement_target=rep.order.target_value,
                     replacement_quantity=rep.order.quantity, replacement_wait=wait, replacement_carry=rest_n)
            out.replaced[new_id] = o.order_id
            kept.append(rep)
        live = kept
    for a in pays:                                 # confirmed payments are credited before b's fills
        rec = next((r for r in book.receivables.values() if r.reference_id == a.action_id), None)
        if rec is None:
            continue
        ev = C.LedgerEvent(event_id=f"cap:{lane.value}:{account_id}:{a.action_id}", lane=lane, account_id=account_id,
                           event_type=C.LedgerEventType.DIVIDEND_PAYMENT, event_date=b, recorded_at=params.recorded_at,
                           security_id=a.security_id, amount=rec.outstanding, reference_id=rec.key, settlement_date=b,
                           origin=a.origin, entered_by="system:execution_definition",
                           note="payment of a VERIFIED cash dividend")
        book.apply(ev)
        events.append(ev)
        out.action_events.append(ev)
    return live


# ------------------------------------------------------------------ deployment
class DefinitionDecision(Record):
    """One decision of the daily lane's ``execution-definition/2`` paper account (``daily-lane/2``): the orders it issued
    and the interval they live in. A recommendation record; nothing is sent to a broker."""
    decision_id: str
    account_id: str
    approval_id: str
    definition_id: str
    session: date
    cutoff: datetime
    interval_sessions: int
    equity: Decimal
    ranked: list[str]
    orders: list[dict[str, Any]]
    origin: C.Origin


def order_dict(o: Order) -> dict[str, Any]:
    return {"order_id": o.order_id, "security_id": o.security_id, "side": o.side, "signal_session": o.signal_session.isoformat(),
            "quantity": None if o.quantity is None else str(o.quantity),
            "target_value": None if o.target_value is None else str(o.target_value)}


def order_from(d: Mapping[str, Any]) -> Order:
    return Order(d["order_id"], d["security_id"], d["side"], date.fromisoformat(d["signal_session"]),
                 quantity=None if d["quantity"] is None else Decimal(d["quantity"]),
                 target_value=None if d["target_value"] is None else Decimal(d["target_value"]))


def scope_context(body: Mapping[str, Any]) -> TradeContext:
    """The applicability scope the definition's rules are compared in: EGX equities in EGP, with its broker and plan."""
    ex = body["execution"]
    return LAB_SCOPE.with_(currency="EGP", broker=ex.get("broker"), plan=ex.get("broker_plan"))


def cost_identity(profile_id: str, store: Any = None) -> str:
    """``<profile id>@<sha16 of its description>``: a profile edited under the same name is a different cost model. A home
    profile (T-060) resolves only with its home's ``store``; without it the lookup raises rather than guessing."""
    from egxlab.execution.fees import get_profile

    p = get_profile(profile_id, store=store)
    return f"{p.profile_id}@{content_hash(p.describe())[:16]}"


def rules_in_force(rulebook: RuleBook, on_date: date, ctx: TradeContext,
                   cost_profile: str | None = None, store: Any = None) -> dict[str, str]:
    """Rule type -> ``<rule_id>@<content sha16>`` of the version applying on ``on_date`` in ``ctx`` (or ``UNKNOWN``), and,
    with ``cost_profile``, its identity (``COST_PROFILE``) plus, for a profile that prices from RuleBook schedules, those
    cost rules. Rules a profile does not read are not part of the definition (an unrelated rule never refuses)."""
    from egxlab.execution.fees import get_profile
    from egxlab.execution.rules import COST_RULES, NotApplicable, _parse_required

    out: dict[str, str] = {}
    types = REPLAY_RULE_TYPES
    schedule = None
    if cost_profile is not None:
        out["COST_PROFILE"] = cost_identity(cost_profile, store=store)
        p = get_profile(cost_profile, store=store)
        if p.kind == "rule_schedule":
            types = types + tuple(COST_RULES)
            schedule = p
    for rt in types:
        try:
            r = rulebook.get(rt, on_date, ctx)
        except UnknownRule:
            out[rt.value] = "UNKNOWN"
            continue
        out[rt.value] = f"{r.rule_id}@{content_hash(r.model_dump(mode='json'))[:16]}"
    if schedule is not None:
        # T-063: cost rows told apart by ``component=`` are invisible to the type-level lookup above (it selects the
        # unnamed component), so each named component the schedule prices with - every one with a version on the date
        # plus every obligation the profile requires - is pinned as ``TYPE:component``; an unusable or absent one is
        # pinned UNKNOWN, never omitted. A book with no named components adds no key (earlier identities unchanged).
        # A named component that does not apply to this context (e.g. another plan's row) and is not required is not part
        # of the definition, so an unrelated row never refuses a deployment.
        _, req_comps = _parse_required(schedule.required)
        for rt in COST_RULES:
            required = {c for t, c in req_comps if t == rt}
            comps = {c for c in rulebook._components(rt, on_date) if c is not None} | required
            for comp in sorted(comps):
                try:
                    r = rulebook.get(rt, on_date, ctx, component=comp)
                except NotApplicable:
                    if comp in required:
                        out[f"{rt.value}:{comp}"] = "UNKNOWN"
                    continue
                except UnknownRule:
                    out[f"{rt.value}:{comp}"] = "UNKNOWN"
                    continue
                out[f"{rt.value}:{comp}"] = f"{r.rule_id}@{content_hash(r.model_dump(mode='json'))[:16]}"
    return out


def deployment_problems(body: Mapping[str, Any], evaluated_rules: Mapping[str, str], *, origin: C.Origin,
                        cost_profile: str, broker: str | None, plan: str | None, rulebook: RuleBook,
                        on_date: date, store: Any = None) -> list[str]:
    """Why the daily lane must not deploy this evaluated definition on ``on_date`` (empty: it may). Immutable evidence is
    never re-judged here: later unrelated records are irrelevant; only the scoped inputs the deployment itself would use
    are compared with the evaluated ones."""
    out: list[str] = []
    if body.get("version") != DEFINITION_VERSION:
        return [f"EXECUTION_DEFINITION_UNSUPPORTED: {body.get('version')!r}"]
    ex = body["execution"]
    if body.get("origin") != origin.value:
        out.append(f"DEPLOYMENT_ORIGIN_MISMATCH: evaluated on {body.get('origin')} data, the daily lane runs {origin.value}")
    if ex.get("cost_profile") != cost_profile:
        out.append(f"DEPLOYMENT_COST_PROFILE_MISMATCH: evaluated with {ex.get('cost_profile')}, the daily lane uses {cost_profile}")
    if (ex.get("broker"), ex.get("broker_plan")) != (broker, plan):
        out.append(f"DEPLOYMENT_BROKER_MISMATCH: evaluated for {ex.get('broker')}/{ex.get('broker_plan')}, settings say "
                   f"{broker}/{plan}")
    if ex.get("knowledge") != "recorded":
        out.append(f"DEPLOYMENT_KNOWLEDGE_MISMATCH: evaluated on the {ex.get('knowledge')} clock; the daily lane decides on "
                   "the recorded clock")
    now = rules_in_force(rulebook, on_date, scope_context(body), cost_profile=ex.get("cost_profile"), store=store)
    diff = sorted(k for k in set(evaluated_rules) | set(now) if evaluated_rules.get(k) != now.get(k))
    if diff:
        out.append("EXECUTION_RULES_CHANGED: " + "; ".join(f"{k}: evaluated {evaluated_rules.get(k)}, now {now.get(k)}"
                                                         for k in diff))
    return out


def held_prices(shares: Mapping[str, Decimal], close: pd.Series, s: date, close_session: pd.Series | None = None,
                events: Sequence[C.LedgerEvent] = ()) -> dict[str, Decimal]:
    """Decision-time marks of held securities: the last close known at the cutoff, adjusted for share adjustments booked
    after it (a held name with no close is an error)."""
    out = {}
    for sec, q in shares.items():
        if not q:
            continue
        v = close.get(sec)
        if v is None or pd.isna(v):
            raise ValueError(f"no close known for held {sec} at the decision on {s}")
        seen = close_session.get(sec) if close_session is not None else None
        out[sec] = adjusted_close(sec, Decimal(str(v)), None if seen is None or pd.isna(seen) else seen, s, events)
    return out


__all__ = ["DEFINITION_VERSION", "PARAM_KEYS", "EXECUTION_KEYS", "REPLAY_RULE_TYPES", "DecisionInputs", "DefinitionDecision",
           "IntervalOutcome", "book_state", "decision_cutoff", "definition", "definition_id", "decision_inputs",
           "definition_inputs", "rank", "target_orders", "decide", "replay_params", "replay_interval", "scope_context",
           "rules_in_force", "deployment_problems", "held_prices", "order_dict", "order_from", "CANCELLED_FOR_ACTION",
           "UNSUPPORTED_ACTION_ADJUSTMENT", "DIVIDEND_UNCONFIRMED"]
