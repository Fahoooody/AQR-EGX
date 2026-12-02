"""Compare fixed research portfolios on one competition window net of modeled costs."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from math import isfinite
from typing import Any

from egxlab.contracts import Origin
from egxlab.db.store import Store
from egxlab.execution import definition as DEF
from egxlab.marketdata import bars_asof
from egxlab.research import continuous as CR
from egxlab.research.runner import DEFAULT_CONFIG


@dataclass(frozen=True)
class Candidate:
    label: str
    expr: dict
    params: Mapping[str, Any]


@dataclass(frozen=True)
class Standing:
    candidate: str
    rank: int | None
    terminal_nav: Decimal | None
    net_return_pct: Decimal | None
    fees_egp: Decimal | None
    schedule_hash: str | None
    withheld: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class Rehearsal:
    origin: str
    sessions: tuple[date, ...]
    initial_nav: Decimal
    cost_multiplier: float
    standings: tuple[Standing, ...]


def rehearse(
    store_ro: Store,
    config: Mapping[str, Any],
    candidates: Sequence[Candidate],
    sessions: Sequence[date],
    *,
    cost_multiplier: float = 1.0,
) -> Rehearsal:
    """Replay frozen candidates from idle cash at the first close to the last close.

    The caller supplies all evaluation sessions, inclusive. Results are research
    mark-to-market, before any hypothetical terminal liquidation. A REAL source
    origin alone does not certify a calendar, prices, or a live asset's tradability.
    """
    window = tuple(sessions)
    if len(window) < 2 or tuple(sorted(set(window))) != window:
        raise ValueError("supply at least two unique, increasing evaluation sessions")
    if not isfinite(cost_multiplier) or cost_multiplier <= 0:
        raise ValueError("cost multiplier must be finite and positive")
    labels = [candidate.label for candidate in candidates]
    if not labels or any(not label.strip() for label in labels) or len(set(labels + ["Idle cash"])) != len(labels) + 1:
        raise ValueError("supply unique, nonblank candidate names distinct from Idle cash")
    cfg = {**DEFAULT_CONFIG, **config}
    start_cash = Decimal(str(cfg["initial_cash"]))
    if not start_cash.is_finite() or start_cash <= 0:
        raise ValueError("initial cash must be finite and positive")

    origin = Origin(cfg["origin"])
    bars = bars_asof(store_ro, knowledge=cfg["knowledge"], origins=[origin], start=window[0], end=window[-1])
    observed = tuple(sorted(set(bars["session"])))
    if observed != window:
        missing = ", ".join(map(str, sorted(set(window) - set(observed)))) or "none"
        omitted = ", ".join(map(str, sorted(set(observed) - set(window)))) or "none"
        reason = f"Evaluation window differs from observed sessions (missing bars: {missing}; omitted dates: {omitted})"
        standings = tuple(Standing(label, None, None, None, None, None, (reason,)) for label in ["Idle cash", *labels])
        return Rehearsal(origin.value, window, start_cash, cost_multiplier, standings)

    ranked: list[tuple[Decimal, str, Decimal, str | None, tuple[str, ...]]] = [
        (start_cash, "Idle cash", Decimal(0), None, ()),
    ]
    withheld: list[Standing] = []
    for candidate in candidates:
        cadence = candidate.params.get("rebalance")
        if type(cadence) is not int or cadence < 1:
            raise ValueError(f"{candidate.label}: rebalance must be a positive integer")
        body = DEF.definition(candidate.expr, candidate.params, cfg, cfg["origin"])
        decisions = CR.expand_decisions((body,), window, [(window[0], 0)], window[-1])
        schedule = CR.SelectionSchedule((body,), decisions, window[-1], CR.FIXED_RULE)
        run = CR.run_continuous(store_ro, cfg, schedule, cost_multiplier)
        warnings = tuple(run.unknowns + run.warnings)
        reasons = list(run.withheld)
        if tuple(run.sessions) != window:
            reasons.append("Replay sessions differ from the declared evaluation window")
        if run.equity.get(window[0]) != start_cash:
            reasons.append("Opening NAV differs from the declared starting cash")
        terminal = run.equity.get(window[-1])
        if terminal is None or not terminal.is_finite():
            reasons.append("Terminal NAV is unavailable")
        if any(warning.startswith(f"{window[-1]}: held ") for warning in run.warnings):
            reasons.append("A position has no observed close on the scoring date")
        if reasons:
            withheld.append(Standing(candidate.label, None, None, None, None, run.schedule_hash, tuple(reasons), warnings))
        else:
            assert terminal is not None
            ranked.append((terminal, candidate.label, run.fees_total, run.schedule_hash, warnings))

    # Starting NAV is identical, so the exact ending values establish rank and ties.
    standings: list[Standing] = []
    previous_nav = None
    rank = 0
    for position, (terminal, label, fees, schedule_hash, warnings) in enumerate(
        sorted(ranked, key=lambda row: (row[0].copy_negate(), row[1])), start=1
    ):
        if terminal != previous_nav:
            rank = position
        pct = (terminal - start_cash) * Decimal(100) / start_cash
        standings.append(Standing(label, rank, terminal, pct, fees, schedule_hash, warnings=warnings))
        previous_nav = terminal
    standings.extend(withheld)
    return Rehearsal(origin.value, window, start_cash, cost_multiplier, tuple(standings))
