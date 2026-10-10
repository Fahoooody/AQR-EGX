"""Continuous portfolio replay (DR-009, ``continuous-replay/1``).

One evaluation book runs from the first fold decision to the research end and follows a frozen
:class:`SelectionSchedule`: at each decision the active candidate's targets are computed against the *current* book
(holdings, settled cash, receivables and obligations carry across every switch). It reuses the Decimal ledger
(``ledger.book``), the replay (``execution.replay``) and the shared execution definition (``execution.definition``,
including its interval replay with corporate-action boundaries, the same code the daily lane's ``daily-lane/2`` paper
account runs):

* **Selection** (``select_schedule``): at each fold's decision (the close of the session before its first test session)
  every candidate is scored by the training Sharpe of its own ``simulate_variant`` replay through that cutoff, read from
  bars recorded by the cutoff (point in time), on the fold's training rows (labels mature at the cutoff). The highest
  score wins; ``None`` ranks below every number; ties go to the lowest candidate index. A candidate whose scoring replay
  errors is not selectable at that fold (recorded with its reason) and stays in the frozen candidate set.
* **Rebalance timing:** the active candidate decides every ``rebalance`` sessions from its (re)start. A fold decision
  that keeps the active candidate continues its cadence; a switch restarts it at the switch decision. A one-candidate
  schedule is therefore an uninterrupted cadence from the first decision, as the daily lane runs it.
* **Decisions** read only what is known at their cutoff (``definition.decision_inputs``); sizing uses the closes known
  then. An interval's fills and marks use the bar versions known at its end's cutoff (the next decision's), so a
  revision recorded later never changes the book a decision saw. A held security without a bar is marked at its last
  known close, adjusted for share adjustments booked since (flagged).
* **Intervals:** one interval per decision (the decision session to the next decision, inclusive), ``max_wait =
  min(5, n)`` and ``carry = n`` sessions; unfilled orders end with the replay's own reason (``definition.replay_interval``).
* **Base and stress** books replay the same schedule; stress only scales the modeled fees.

Fees are the configured cost profile (default ``owner-flat-egp2``: EGP 2 per executed order ID, OWNER_MODEL); every
result is "after modeled fees". Nothing here places an order or approves a strategy.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd

from egxlab import contracts as C
from egxlab.contracts import content_hash
from egxlab.execution import definition as DEF
from egxlab.ledger.book import BookState, SettlementPolicy
from egxlab.marketdata import bars_asof
from egxlab.research import runner as RN

CONTINUOUS_VERSION = "continuous-replay/1"
SELECTION_RULE = ("max point-in-time training Sharpe at the fold's decision (None below every number; ties: lowest "
                  "candidate index); a candidate whose scoring replay errors is not selectable at that fold")
FIXED_RULE = "fixed candidate (no selection)"
CADENCE_RULE = ("every rebalance sessions from the active candidate's (re)start; a fold decision that keeps the candidate "
                "continues the cadence; a switch restarts it")
CANCELLED_FOR_ACTION = DEF.CANCELLED_FOR_ACTION
UNSUPPORTED_ACTION_ADJUSTMENT = DEF.UNSUPPORTED_ACTION_ADJUSTMENT
DIVIDEND_UNCONFIRMED = DEF.DIVIDEND_UNCONFIRMED
ACCOUNT = RN.ACCOUNT


# ------------------------------------------------------------------ the frozen schedule
@dataclass(frozen=True)
class Decision:
    fold: int
    session: date                              # orders signal on this session; fills from the next one
    active: int                                # candidate index


@dataclass(frozen=True)
class SelectionSchedule:
    candidates: tuple[dict, ...]               # execution-definition bodies (DEF.DEFINITION_VERSION), in their frozen order
    decisions: tuple[Decision, ...]
    end: date                                  # last evaluated session
    selection: str = SELECTION_RULE
    folds: tuple[dict, ...] = ()               # fold specs the selections came from
    selections: tuple[dict, ...] = ()          # per fold: session, active, scores, reasons
    version: str = CONTINUOUS_VERSION

    @property
    def unit(self) -> str:
        return "FIXED_CANDIDATE" if len(self.candidates) == 1 else "ADAPTIVE_POLICY"

    def body(self) -> dict[str, Any]:
        return {"version": self.version, "selection": self.selection, "cadence": CADENCE_RULE, "end": self.end.isoformat(),
                "candidates": [{"definition_id": DEF.definition_id(c), **c} for c in self.candidates],
                "folds": list(self.folds), "selections": list(self.selections),
                "decisions": [{"fold": d.fold, "session": d.session.isoformat(), "active": d.active}
                              for d in self.decisions]}

    @property
    def schedule_hash(self) -> str:
        return content_hash(self.body())


def expand_decisions(candidates: Sequence[Mapping[str, Any]], calendar: Sequence[date],
                     fold_choices: Sequence[tuple[date, int]], end: date) -> tuple[Decision, ...]:
    """Fold choices ``(decision session, active index)`` -> every decision under ``CADENCE_RULE``."""
    cal = list(calendar)
    starts = [d for d, _ in fold_choices]
    if not starts or any(b <= a for a, b in zip(starts, starts[1:])) or starts[-1] >= end:
        raise ValueError("fold decisions must be increasing sessions before the end")
    out: list[Decision] = []
    cur: int | None = None
    due = 0
    for k, (d0, act) in enumerate(fold_choices):
        stop = cal.index(starts[k + 1]) if k + 1 < len(starts) else cal.index(end)
        i = cal.index(d0) if act != cur else due
        cur = act
        while i < stop:
            out.append(Decision(k, cal[i], act))
            i += int(candidates[act]["params"]["rebalance"])
        due = i
    return tuple(out)


def select_schedule(store_ro, cfg: Mapping[str, Any], candidates: Sequence[Mapping[str, Any]], obs: Sequence[date],
                    folds: Sequence[Any]) -> SelectionSchedule:
    """Freeze the policy's schedule: per fold, point-in-time training scores at the fold's decision and the choice."""
    cfg = {**RN.DEFAULT_CONFIG, **cfg}
    cands = tuple(dict(c) for c in candidates)
    folds = [f for f in folds if f.test_idx]
    if not cands or not folds:
        raise ValueError("a schedule needs at least one candidate and one fold with test sessions")
    choices, selections = [], []
    for f in folds:
        d = f.training_cutoff
        tr = [obs[i] for i in f.train_idx]
        scores: list[float | None] = []
        reasons: list[str] = []
        errored: set[int] = set()
        ctxs: dict[str, Any] = {}
        for ci, body in enumerate(cands):
            try:
                key = content_hash(body["expr"])
                if key not in ctxs:
                    ctxs[key] = RN._Context(store_ro, body["expr"], cfg, cutoff=RN._cutoff(d))
                run = RN.simulate_variant(ctxs[key], dict(body["params"]), d)
                scores.append(RN._sharpe(run.ret.reindex(tr).to_numpy(float)))
            except Exception as e:  # noqa: BLE001 - recorded; the candidate is not selectable at this fold
                scores.append(None)
                errored.add(ci)
                reasons.append(f"candidate {ci}: {type(e).__name__}: {e}")
        ok = [ci for ci in range(len(cands)) if ci not in errored]
        if not ok:
            raise ValueError(f"fold {f.fold}: no selectable candidate at {d}: " + "; ".join(reasons))
        act = max(ok, key=lambda c: (scores[c] if scores[c] is not None else -np.inf, -c))
        choices.append((d, act))
        selections.append({"fold": f.fold, "session": d.isoformat(), "active": act, "scores": scores, "reasons": reasons})
    end = obs[folds[-1].test_idx[-1]]
    return SelectionSchedule(cands, expand_decisions(cands, obs, choices, end), end, SELECTION_RULE,
                             tuple(f.spec() for f in folds), tuple(selections))


def fixed_schedule(candidate: Mapping[str, Any], obs: Sequence[date], folds: Sequence[Any]) -> SelectionSchedule:
    """The one-candidate schedule on the policy's basis (same first decision and end): an uninterrupted cadence."""
    folds = [f for f in folds if f.test_idx]
    end = obs[folds[-1].test_idx[-1]]
    choices = [(f.training_cutoff, 0) for f in folds]
    return SelectionSchedule((dict(candidate),), expand_decisions([candidate], obs, choices, end), end, FIXED_RULE,
                             tuple(f.spec() for f in folds),
                             tuple({"fold": f.fold, "session": d.isoformat(), "active": 0, "scores": None, "reasons": []}
                                   for f, (d, _) in zip(folds, choices)))


# ------------------------------------------------------------------ the continuous book
@dataclass
class ContinuousRun:
    schedule_hash: str
    unit: str
    cost_multiplier: float
    sessions: list[date]                       # the first decision session, then every evaluated session
    equity: dict[date, Decimal]                # marked at each close (after modeled fees)
    returns: pd.Series                         # earned on each session after the first decision
    turnover: pd.Series                        # executed notional on the session / equity at the previous close
    participation: pd.Series                   # mean fill quantity / bar volume on the session (NaN: no fills)
    fees: pd.Series                            # modeled fees of the session's fills
    cash_weight: pd.Series                     # 1 - market value / equity at each close
    drawdown: pd.Series
    decisions: list[dict[str, Any]]
    fills: list[C.LedgerEvent]
    events: list[C.LedgerEvent]                # every event of the one book (deposit, fills, corporate actions)
    rejections: list[tuple[str, str]]          # (order id, the replay's own reason)
    cancellations: list[dict[str, Any]]        # CANCELLED_FOR_ACTION / UNSUPPORTED_ACTION_ADJUSTMENT
    withheld: list[str]                        # non-empty: the result is withheld, never approximated
    unknowns: list[str]
    warnings: list[str]
    states: dict[date, dict[str, Any]]         # book snapshot at each close
    switches: int
    switch_fees: Decimal
    fees_total: Decimal
    book: BookState

    def metrics(self, periods_per_year: int = 252) -> dict[str, float | None]:
        m = RN._run_metrics(self.returns.to_numpy(float), self.turnover.to_numpy(float),
                            self.participation.to_numpy(float), periods_per_year)
        m.update(fees_total=float(self.fees_total), switches=float(self.switches), switch_fees=float(self.switch_fees),
                 avg_cash_weight=RN._finite(self.cash_weight.iloc[1:].mean()) if len(self.cash_weight) > 1 else None,
                 n_fills=float(len(self.fills)), n_rejections=float(len(self.rejections)),
                 n_cancelled_for_action=float(len(self.cancellations)), result_withheld=float(bool(self.withheld)),
                 n_unknowns=float(len(self.unknowns)), n_warnings=float(len(self.warnings)))
        return m


_state = DEF.book_state


def run_continuous(store_ro, cfg: Mapping[str, Any], schedule: SelectionSchedule, cost_multiplier: float = 1.0,
                   ctx: Any = None) -> ContinuousRun:
    """Replay ``schedule`` in one continuous book (base: ``cost_multiplier = 1``; stress: the same schedule)."""
    cfg = {**RN.DEFAULT_CONFIG, **cfg}
    if not schedule.decisions:
        raise ValueError("empty schedule")
    ctx = ctx or RN._Context(store_ro, schedule.candidates[0]["expr"], cfg)
    cal = [s for s in ctx.calendar if s <= schedule.end]
    if schedule.end not in cal or any(d.session not in cal for d in schedule.decisions):
        raise ValueError("schedule sessions are not sessions of the evaluation data")
    fees_model = ctx.cost_model if cost_multiplier == 1.0 else ctx.cost_model.scaled(cost_multiplier)
    rb = ctx.rulebook
    d0 = schedule.decisions[0].session
    cur: dict[str, Any] = {}

    def interval_bars(d: date, nxt: date) -> pd.DataFrame:
        """The interval's bars as known at its end's cutoff (point in time): a revision recorded after the next
        decision's cutoff never changes the fills, marks or book that decision sees (DR-009 section 10.2)."""
        cut = RN._cutoff(nxt)
        b = bars_asof(store_ro, cut, knowledge=cfg["knowledge"], origins=[ctx.origin],
                      start=cal[max(0, cal.index(d) - 1)], end=nxt)
        piv = (lambda col: b.pivot(index="session", columns="security_id", values=col).sort_index()) if len(b) else \
            (lambda col: pd.DataFrame())
        cur.update(cut=cut, closes=piv("close"), vol=piv("volume"))
        return b
    dep = C.LedgerEvent(event_id=f"paper:{ACCOUNT}:deposit", lane=C.Lane.PAPER, account_id=ACCOUNT,
                        event_type=C.LedgerEventType.CASH_DEPOSIT, event_date=d0, recorded_at=RN._cutoff(d0),
                        amount=Decimal(str(cfg["initial_cash"])), origin=ctx.origin, entered_by="system:research")
    book = BookState(settlement=SettlementPolicy.from_rulebook(rb, cal))
    book.apply(dep)
    book.advance(d0)
    events: list[C.LedgerEvent] = [dep]
    equity = {d0: book.equity({})}
    states = {d0: _state(book)}
    notional: dict[date, Decimal] = {}
    fee_day: dict[date, Decimal] = {}
    part: dict[date, list[float]] = {}
    cash_w = {d0: 1.0}
    decisions: list[dict[str, Any]] = []
    total = DEF.IntervalOutcome()
    untradable: set[str] = set()
    origin_of: dict[str, int] = {}             # order id -> decision index (a replacement inherits it)
    switch_dec: set[int] = set()
    xs: dict[tuple[str, date, int], DEF.DecisionInputs] = {}
    actions = list(ctx.actions)

    def note(bucket: list[str], msg: str) -> None:
        if msg not in bucket:
            bucket.append(msg)

    def last_close(sec: str, s: date) -> tuple[Decimal, date]:
        closes = cur["closes"]
        col = (closes[sec].loc[:s] if sec in closes.columns else pd.Series(dtype=float)).dropna()
        if not col.empty:
            return Decimal(str(col.iloc[-1])), col.index[-1]
        older = bars_asof(store_ro, cur["cut"], knowledge=cfg["knowledge"], origins=[ctx.origin], security_ids=[sec],
                          end=s).dropna(subset=["close"])
        if older.empty:
            raise ValueError(f"no close ever observed for held {sec} by {s}")
        return Decimal(str(older.iloc[-1]["close"])), older.iloc[-1]["session"]

    def marks(s: date) -> dict[str, Decimal]:
        out = {}
        for sec, q in book.shares.items():
            if not q:
                continue
            px, seen = last_close(sec, s)
            if seen != s:              # no bar: the last known close, in the shares held now (split-adjusted)
                adj = DEF.adjusted_close(sec, px, seen, s, events)
                note(total.warnings, f"{s}: held {sec} marked at the last known close of {seen} (no bar)"
                     + (f", adjusted by the share factor booked since ({px} -> {adj})" if adj != px else ""))
                px = adj
            out[sec] = px
        return out

    def on_session(s: date, day: list[C.LedgerEvent]) -> None:
        for e in day:
            notional[s] = notional.get(s, Decimal(0)) + e.quantity * e.price
            fee_day[s] = fee_day.get(s, Decimal(0)) + e.fees
            part.setdefault(s, []).append(float(e.quantity) / float(cur["vol"].at[s, e.security_id]))
        mk = marks(s)
        equity[s] = book.equity(mk)
        cash_w[s] = float(1 - book.market_value(mk) / equity[s]) if equity[s] else float("nan")
        states[s] = _state(book)

    prev_active: int | None = None
    for j, dec in enumerate(schedule.decisions):
        d = dec.session
        nxt = schedule.decisions[j + 1].session if j + 1 < len(schedule.decisions) else schedule.end
        sess = [s for s in cal if d < s <= nxt]
        body = schedule.candidates[dec.active]
        key = (content_hash(body["expr"]), d, int(body["params"]["liq_window"]))
        if key not in xs:
            xs[key] = DEF.definition_inputs(store_ro, body, d, ctx.calendar, origin=ctx.origin)
        ranked, eq_d, orders = DEF.decide(xs[key], body, book, untradable, events)
        switch = prev_active is not None and dec.active != prev_active
        prev_active = dec.active
        if switch:
            switch_dec.add(j)
        for o in orders:
            origin_of[o.order_id] = j
        decisions.append({"index": j, "fold": dec.fold, "session": d, "active": dec.active, "switch": switch,
                          "equity": eq_d, "ranked": ranked, "orders": [o.order_id for o in orders]})
        rparams = DEF.replay_params(body, interval_sessions=len(sess), account_id=ACCOUNT, origin=ctx.origin,
                                    recorded_at=RN._cutoff(d), cost_model=fees_model,
                                    context_for=lambda sec, d=d: ctx.trade_context(sec, d))
        res = DEF.replay_interval(book, events, orders, d, sess, len(sess), interval_bars(d, nxt), cal, actions, rb, rparams,
                                  lane=C.Lane.PAPER, account_id=ACCOUNT, origin=ctx.origin,
                                  trade_context=ctx.trade_context, untradable=untradable, complete=True,
                                  on_session=on_session)
        for new_id, old in res.replaced.items():
            origin_of[new_id] = origin_of.get(old, -1)
        total.fills += res.fills
        total.rejections += res.rejections
        total.cancellations += res.cancellations
        for w in res.withheld:
            note(total.withheld, w)
        for u in res.unknowns:
            note(total.unknowns, u)
        for w in res.warnings:
            note(total.warnings, w)
    for e in book.errors:
        note(total.withheld, f"BOOK_ERROR: {e}")
    for w in book.warnings:
        note(total.warnings, w)
    for u in book.unknowns:
        note(total.unknowns, u)

    days = [d0] + [s for s in cal if d0 < s <= schedule.end]
    eqf = pd.Series({s: float(equity[s]) for s in days})
    ret = (eqf / eqf.shift(1) - 1.0).iloc[1:]
    turn = pd.Series({s: float(notional.get(s, 0)) / float(equity[days[i]]) for i, s in enumerate(days[1:])})
    pp = pd.Series({s: (float(np.mean(part[s])) if s in part else np.nan) for s in days[1:]})
    fee_s = pd.Series({s: float(fee_day.get(s, 0)) for s in days[1:]})
    fills = total.fills
    sw_fees = sum((e.fees for e in fills if origin_of.get(e.reference_id) in switch_dec), Decimal(0))
    return ContinuousRun(schedule.schedule_hash, schedule.unit, cost_multiplier, days, {s: equity[s] for s in days}, ret,
                         turn, pp, fee_s, pd.Series({s: cash_w[s] for s in days}), 1 - eqf / eqf.cummax(), decisions,
                         fills, events, total.rejections, total.cancellations, total.withheld, total.unknowns,
                         total.warnings, states, len(switch_dec), sw_fees, sum((e.fees for e in fills), Decimal(0)), book)


__all__ = ["CONTINUOUS_VERSION", "SelectionSchedule", "Decision", "ContinuousRun", "select_schedule", "fixed_schedule",
           "expand_decisions", "run_continuous", "CANCELLED_FOR_ACTION", "UNSUPPORTED_ACTION_ADJUSTMENT",
           "DIVIDEND_UNCONFIRMED", "CADENCE_RULE"]
