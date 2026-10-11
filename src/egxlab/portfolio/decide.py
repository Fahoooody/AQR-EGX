"""Recommendations and capped-equal-weight proposals.

Pure functions. Accounting comes in as plain numbers from the ledger; costs and lot rounding
come in as callables from the rule book. Missing coverage produces ABSTAIN, WATCH or AVOID
with a reason. A Buy or Sell label is never forced.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_DOWN, Decimal
from typing import Callable

from egxlab import contracts as C

CONF_ORDER = {"NONE": 0, "LOW": 1, "MEDIUM": 2, "HIGH": 3}


@dataclass
class Decision:
    action: C.Action
    reason: str
    gross: float | None
    net: float | None
    exit_conditions: list[str] = field(default_factory=list)


def forecast_confidence(n_mature: int, coverage_error: float | None) -> str:
    """Confidence comes from the model's own mature forward record, never from the forecast itself.

    ``n_mature`` is the *effective* number of independent matured outcomes (overlapping windows are
    divided by the horizon by the caller). NONE: no mature forecasts. LOW: fewer than 30, or coverage
    off by more than 10 points. MEDIUM: at least 30 and the coverage error is within 10 points.
    HIGH: at least 100 and within 5 points.
    """
    if n_mature <= 0 or coverage_error is None:
        return "NONE" if n_mature <= 0 else "LOW"
    if n_mature >= 100 and abs(coverage_error) <= 0.05:
        return "HIGH"
    if n_mature >= 30 and abs(coverage_error) <= 0.10:
        return "MEDIUM"
    return "LOW"


def median_return(f: C.ForecastDistribution | None) -> float | None:
    if f is None or f.evidence_status == C.EvidenceStatus.UNSUPPORTED or f.anchor_price is None or "q50" not in f.quantiles:
        return None
    if f.target != C.ForecastTarget.PRICE:
        return None  # total-return targets need declared action assumptions before conversion
    return f.quantiles["q50"] / float(f.anchor_price) - 1.0


def decide(*, held_shares: Decimal, in_target: bool | None, target_qty: Decimal | None, forecast: C.ForecastDistribution | None,
           risk: C.RiskAssessment, confidence: str, profile: C.RiskProfile, round_trip_cost_rate: float | None,
           coverage_flags: list[str], strategy_label: str | None, stale_after: int, events: list[str]) -> Decision:
    held = held_shares > 0
    gross = median_return(forecast)
    # round_trip_cost_rate: modeled fees of buying and selling THIS position size / its notional (fee profile)
    net = None if gross is None or round_trip_cost_rate is None else gross - round_trip_cost_rate
    exits = exit_conditions(held, forecast, strategy_label, profile, stale_after, events)

    hard = [f for f in coverage_flags if f.startswith(("NO_PRICE", "STALE", "IDENTITY", "DELISTED", "SUSPENDED", "QUARANTINE", "NOT_ADMITTED"))]
    if hard:
        why = "required coverage missing: " + ", ".join(hard)
        return Decision(C.Action.ABSTAIN, why + ("; held position — verify manually before acting" if held else ""), gross, net, exits)
    if risk.vetoes:
        if held:
            act = C.Action.REDUCE if any("concentration" in v or "exit would take" in v for v in risk.vetoes) else C.Action.HOLD
            return Decision(act, "risk veto: " + "; ".join(risk.vetoes), gross, net, exits)
        return Decision(C.Action.AVOID, "risk veto: " + "; ".join(risk.vetoes), gross, net, exits)
    if forecast is None or forecast.evidence_status == C.EvidenceStatus.UNSUPPORTED:
        why = "forecast unsupported" + (f" ({forecast.abstain_reason})" if forecast and forecast.abstain_reason else "")
        return Decision(C.Action.ABSTAIN, why + ("; holding context shown, reevaluate manually" if held else ""), gross, net, exits)
    if strategy_label is None or in_target is None:
        if held:
            return Decision(C.Action.HOLD, "no approved strategy version is active; no model-based exit signal. "
                            "Baseline forecasts are shown for information only", gross, net, exits)
        return Decision(C.Action.WATCH, "no approved strategy version is active; baseline forecast only", gross, net, exits)
    if in_target and not held:
        if not profile.allow_new_buys:
            return Decision(C.Action.WATCH, f"profile {profile.profile_id} v{profile.version} disallows new buys", gross, net, exits)
        if CONF_ORDER[confidence] < CONF_ORDER[profile.min_forecast_confidence]:
            return Decision(C.Action.WATCH, f"in {strategy_label} target, but forecast confidence {confidence} is below the "
                            f"profile minimum {profile.min_forecast_confidence}", gross, net, exits)
        if target_qty is not None and target_qty <= 0:
            return Decision(C.Action.WATCH, f"in {strategy_label} target, but no affordable lot within cash/limits", gross, net, exits)
        if net is None:
            return Decision(C.Action.WATCH, f"in {strategy_label} target, but net opportunity after modeled fees is not estimable "
                            "(fee model, trade size or median unavailable)", gross, net, exits)
        if net <= 0:
            return Decision(C.Action.WATCH, f"in {strategy_label} target, but median net opportunity {net:+.2%} ≤ 0 after modeled fees",
                            gross, net, exits)
        return Decision(C.Action.BUY, f"selected by {strategy_label}; median net opportunity {net:+.2%} after modeled fees "
                        "at the primary horizon", gross, net, exits)
    if in_target and held:
        if target_qty is not None and target_qty < held_shares * Decimal("0.8"):
            return Decision(C.Action.REDUCE, f"{strategy_label} target {target_qty} below current {held_shares}", gross, net, exits)
        return Decision(C.Action.HOLD, f"remains in {strategy_label} target", gross, net, exits)
    if held:
        return Decision(C.Action.SELL, f"no longer selected by {strategy_label} at this rebalance", gross, net, exits)
    return Decision(C.Action.WATCH, f"not selected by {strategy_label}", gross, net, exits)


def exit_conditions(held: bool, f: C.ForecastDistribution | None, strategy_label: str | None, profile: C.RiskProfile,
                    stale_after: int, events: list[str]) -> list[str]:
    if not held:
        return []
    out = []
    if f is not None and "q05" in f.quantiles:
        out.append(f"Reevaluate if the close falls below {f.quantiles['q05']:.2f} {('EGP')} — lower bound of the central 90% "
                   f"predictive interval for {f.horizon_sessions} sessions issued {f.anchor_session.isoformat()} ({f.model_id})")
    if strategy_label:
        out.append(f"Sell if the security leaves the {strategy_label} target at the next rebalance")
    out.append(f"Reevaluate if the latest available price is older than {stale_after} session(s)")
    out.append(f"Reduce if estimated exit time exceeds {profile.max_days_to_exit} sessions at {profile.max_participation_adv} of ADV")
    for e in events:
        out.append(f"Reevaluate on event: {e}")
    return out


# ------------------------------------------------------------------ sizing
@dataclass
class SizingInput:
    equity: Decimal                         # holdings at last available close + settled cash + receivables
    available_cash: Decimal | None          # settled, unencumbered cash (None = unknown)
    prices: dict[str, Decimal]              # last available close
    held: dict[str, Decimal]
    adv_shares: dict[str, float]
    targets: list[str]                      # ranked strategy selection, best first
    lot: Callable[[str, Decimal], Decimal]  # round quantity down to a tradable lot
    cost: Callable[[str, str, Decimal, Decimal], Decimal | None]  # (side, sec, qty, price) -> cost or None if unknown


def capped_equal_weight(inp: SizingInput, profile: C.RiskProfile, *, as_of: date, proposal_id: str, method_label: str,
                        origin: C.Origin) -> C.PortfolioProposal:
    blocked: list[str] = []
    applied = [f"max_positions={profile.max_positions}", f"max_weight={profile.max_weight_per_name}",
               f"cash_reserve={profile.cash_reserve_pct}", f"max_participation_adv={profile.max_participation_adv}",
               "long-only, no leverage", "buys funded only by settled cash"]
    chosen = inp.targets[: profile.max_positions]
    investable = inp.equity * (Decimal(1) - profile.cash_reserve_pct)
    w = min(Decimal(1) / Decimal(max(len(chosen), 1)), profile.max_weight_per_name)
    positions: list[C.ProposedPosition] = []
    cash = inp.available_cash
    if cash is None:
        blocked.append("available cash unknown (settlement rule or ledger incomplete): buys blocked")

    # Exits first (they free cash only after settlement, so they do not fund today's buys)
    for sec, q in sorted(inp.held.items()):
        if q > 0 and sec not in chosen:
            px = inp.prices.get(sec)
            c = inp.cost("SELL", sec, q, px) if px else None
            positions.append(C.ProposedPosition(security_id=sec, current_qty=q, target_qty=Decimal(0), est_price=px,
                                                est_value=None if px is None else q * px, est_cost=c,
                                                reason="not in target: exit (proceeds usable after settlement)"))
    for sec in chosen:
        px = inp.prices.get(sec)
        cur = inp.held.get(sec, Decimal(0))
        if px is None or px <= 0:
            blocked.append(f"{sec}: no usable price")
            continue
        tgt = inp.lot(sec, (investable * w / px).quantize(Decimal(1), rounding=ROUND_DOWN))
        delta = tgt - cur
        reason = f"capped equal weight {w:.2%} of investable equity"
        if delta > 0:
            cap = Decimal(str(float(profile.max_participation_adv) * inp.adv_shares.get(sec, 0.0))).quantize(Decimal(1), rounding=ROUND_DOWN)
            if delta > cap:
                delta = inp.lot(sec, cap)
                reason += f"; first-session quantity limited to {profile.max_participation_adv} of ADV"
            if cash is None:
                delta = Decimal(0)
            else:
                cost = inp.cost("BUY", sec, delta, px)
                if cost is None:
                    blocked.append(f"{sec}: transaction cost rule unknown, buy not sized")
                    delta = Decimal(0)
                else:
                    while delta > 0 and delta * px + (inp.cost("BUY", sec, delta, px) or Decimal(0)) > cash:
                        delta = inp.lot(sec, (delta * Decimal("0.95")).quantize(Decimal(1), rounding=ROUND_DOWN))
                        if delta <= 0:
                            break
                    if delta > 0:
                        cash -= delta * px + (inp.cost("BUY", sec, delta, px) or Decimal(0))
                    else:
                        reason += "; insufficient settled cash"
            tgt = cur + max(delta, Decimal(0))
        c = inp.cost("BUY" if tgt >= cur else "SELL", sec, abs(tgt - cur), px) if tgt != cur else Decimal(0)
        positions.append(C.ProposedPosition(security_id=sec, current_qty=cur, target_qty=tgt, est_price=px, est_value=tgt * px,
                                            est_cost=c, reason=reason))
    return C.PortfolioProposal(proposal_id=proposal_id, as_of_session=as_of, profile_id=profile.profile_id,
                               profile_version=profile.version, method=method_label, positions=positions,
                               cash_available=inp.available_cash, cash_reserve=(inp.equity * profile.cash_reserve_pct).quantize(Decimal("0.01")),
                               constraints_applied=applied, blocked=blocked, origin=origin)
