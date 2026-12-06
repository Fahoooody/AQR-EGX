"""Historical portfolio performance reconstruction with Decimal precision & TWRR (Audit A08).

Reconstructs chronological daily holdings, cash balance, cash flows, dividends, and corporate actions
from dated portfolio tracker events and lakehouse snapshots. Clearly distinguishes:
- ``ACTUAL_TRACKED``: Performance reconstructed strictly from dated fills/cash-flows/corporate-actions
  starting at the earliest transaction date (never retroactively backcasting unowned history).
- ``HYPOTHETICAL_STATIC_HOLDINGS``: Marked curve when static positions exist without any dated
  transaction journal, explicitly flagged as hypothetical.
- ``EMPTY``: No positions or dated transactions recorded yet.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Mapping, Sequence
from zoneinfo import ZoneInfo

import pandas as pd

from egxlab.api import contracts as A

CAIRO_TZ = ZoneInfo("Africa/Cairo")
ZERO = Decimal("0")
ONE = Decimal("1")
HUNDRED = Decimal("100")
Q2 = Decimal("0.01")
Q4 = Decimal("0.0001")


def _q2(d: Decimal) -> Decimal:
    return d.quantize(Q2, rounding=ROUND_HALF_UP)


def _dec(v: object) -> Decimal:
    if v is None:
        return ZERO
    return v if isinstance(v, Decimal) else Decimal(str(v))


def _event_date(ts_str: str | None) -> date | None:
    if not ts_str or not str(ts_str).strip():
        return None
    s = str(ts_str).strip()
    try:
        if len(s) == 10 and s[4] == "-" and s[7] == "-":
            return date.fromisoformat(s)
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is not None:
            return dt.astimezone(CAIRO_TZ).date()
        return dt.date()
    except ValueError:
        return None


def reconstruct_tracker_performance(
    *,
    sp: A.ScannerPortfolioOut,
    as_of_date: str,
    dates: Sequence[date],
    closes_by_date: Mapping[date, Mapping[str, Decimal]],
    bm_returns_by_date: Mapping[date, Decimal],
    latest_closes: Mapping[str, Decimal],
    corporate_actions: Sequence[Mapping[str, object]] = (),
) -> tuple[list[A.TrackerEquityPoint], dict[str, object]]:
    """Reconstruct dated NAV curve, TWRR, net contributions, dividends, and explicit performance basis.

    Args:
        sp: Loaded portfolio tracker state and complete journal.
        as_of_date: String ISO date of latest available market snapshot.
        dates: Sorted trading dates in the evaluation window (e.g. recent sessions covering transactions).
        closes_by_date: Market close prices keyed by ``trade_date -> ticker -> Decimal``.
        bm_returns_by_date: Daily benchmark simple returns keyed by ``trade_date -> Decimal``.
        latest_closes: Most recent known close per ticker.
        corporate_actions: Optional dated corporate action events (``{"date", "ticker", "kind", "factor" | "cash_per_share"}``).
    """
    dated_events: list[tuple[date, int, A.TrackerFill]] = []
    undated_count = 0
    for idx, tr in enumerate(sp.trades):
        ed = _event_date(tr.ts)
        if ed is None:
            undated_count += 1
        else:
            dated_events.append((ed, idx, tr))

    ca_applied: list[str] = []
    # Check whether we have genuine chronological dated history covering the portfolio
    has_dated_history = len(dated_events) > 0 and undated_count == 0
    sorted_dates = sorted(set(dates))

    if has_dated_history and sorted_dates:
        dated_events.sort(key=lambda x: (x[0], x[1]))
        first_tx_date = dated_events[0][0]
        sim_dates = [d for d in sorted_dates if d >= first_tx_date]
        synthetic_inception_point = False
        if not sim_dates:
            sim_dates = [first_tx_date]
            synthetic_inception_point = True

        # Compute net cash flow ledger impact backward from current cash or forward from initial events.
        # Determine starting cash before first_tx_date by inferring residual cash after applying all dated events:
        sim_pos: dict[str, int] = {}
        sim_cost_basis: dict[str, Decimal] = {}
        net_flow_cash = ZERO
        net_contributions = ZERO
        dividends_received = ZERO
        realized_acc = ZERO
        events_by_day: dict[date, list[A.TrackerFill]] = {}

        for ed, _idx, tr in dated_events:
            events_by_day.setdefault(ed, []).append(tr)
            side = str(tr.side).upper()
            tkr = str(tr.ticker).strip().upper()
            q = Decimal(int(tr.shares or 0))
            px = _dec(tr.price)
            fee = _dec(tr.fees)
            if side == "BUY":
                delta = -(q * px + fee)
                net_flow_cash += delta
                prev_q = sim_pos.get(tkr, 0)
                prev_b = sim_cost_basis.get(tkr, ZERO)
                sim_pos[tkr] = prev_q + int(q)
                sim_cost_basis[tkr] = prev_b + (q * px + fee)
            elif side == "SELL":
                delta = q * px - fee
                net_flow_cash += delta
                prev_q = sim_pos.get(tkr, 0)
                if prev_q > 0 and tkr in sim_cost_basis:
                    removed = sim_cost_basis[tkr] * q / Decimal(prev_q) if int(q) < prev_q else sim_cost_basis[tkr]
                    sim_cost_basis[tkr] = max(ZERO, sim_cost_basis[tkr] - removed)
                    realized_acc += delta - removed
                new_q = max(0, prev_q - int(q))
                if new_q > 0:
                    sim_pos[tkr] = new_q
                else:
                    sim_pos.pop(tkr, None)
                    sim_cost_basis.pop(tkr, None)
            elif side == "DEPOSIT":
                delta = _dec(tr.cash_delta if tr.cash_delta is not None else px - fee)
                net_flow_cash += delta
                net_contributions += delta
            elif side == "WITHDRAWAL":
                delta = _dec(tr.cash_delta if tr.cash_delta is not None else -(px + fee))
                net_flow_cash += delta
                net_contributions += delta
            elif side == "DIVIDEND":
                delta = _dec(tr.cash_delta if tr.cash_delta is not None else px - fee)
                net_flow_cash += delta
                dividends_received += delta
            elif side == "SPLIT":
                prev_q = sim_pos.get(tkr, 0)
                if prev_q > 0 and px > ZERO:
                    sim_pos[tkr] = int((Decimal(prev_q) * px).to_integral_value())

        # Any cash required before the first SELL/DIVIDEND/WITHDRAWAL or remaining from initial cash funding
        initial_cash = max(ZERO, _dec(sp.cash_egp) - net_flow_cash)
        net_contributions += initial_cash

        # Build CA map by date (only dates where not already represented cleanly in trades)
        ca_by_day: dict[date, list[Mapping[str, object]]] = {}
        existing_ca_keys = {(ed, str(tr.ticker).upper(), str(tr.side).upper()) for ed, _, tr in dated_events}
        for ca in corporate_actions:
            cd_raw = ca.get("date") or ca.get("ex_date")
            cd = cd_raw if isinstance(cd_raw, date) else _event_date(str(cd_raw or ""))
            if cd is not None and cd >= first_tx_date:
                ca_by_day.setdefault(cd, []).append(ca)

        cur_pos: dict[str, int] = {}
        cur_basis: dict[str, Decimal] = {}
        cur_cash = initial_cash
        cur_realized = ZERO
        cur_dividends = ZERO
        last_seen_px: dict[str, Decimal] = {}

        # Consume any pre-sim_dates[0] events first
        for ed, list_evs in sorted(events_by_day.items()):
            if ed < sim_dates[0]:
                for tr in list_evs:
                    side = str(tr.side).upper()
                    tkr = str(tr.ticker).strip().upper()
                    q = Decimal(int(tr.shares or 0))
                    px = _dec(tr.price)
                    fee = _dec(tr.fees)
                    if side == "BUY":
                        cur_cash -= q * px + fee
                        cur_pos[tkr] = cur_pos.get(tkr, 0) + int(q)
                        cur_basis[tkr] = cur_basis.get(tkr, ZERO) + (q * px + fee)
                        last_seen_px[tkr] = px
                    elif side == "SELL":
                        cur_cash += q * px - fee
                        prev_q = cur_pos.get(tkr, 0)
                        if prev_q > 0 and tkr in cur_basis:
                            removed = cur_basis[tkr] * q / Decimal(prev_q) if int(q) < prev_q else cur_basis[tkr]
                            cur_basis[tkr] = max(ZERO, cur_basis[tkr] - removed)
                            cur_realized += (q * px - fee) - removed
                        cur_pos[tkr] = max(0, prev_q - int(q))
                        if cur_pos[tkr] == 0:
                            cur_pos.pop(tkr, None)
                            cur_basis.pop(tkr, None)
                        last_seen_px[tkr] = px
                    elif side == "DEPOSIT":
                        cur_cash += _dec(tr.cash_delta if tr.cash_delta is not None else px - fee)
                    elif side == "WITHDRAWAL":
                        cur_cash += _dec(tr.cash_delta if tr.cash_delta is not None else -(px + fee))
                    elif side == "DIVIDEND":
                        d_amt = _dec(tr.cash_delta if tr.cash_delta is not None else px - fee)
                        cur_cash += d_amt
                        cur_dividends += d_amt
                    elif side == "SPLIT" and cur_pos.get(tkr, 0) > 0 and px > ZERO:
                        cur_pos[tkr] = int((Decimal(cur_pos[tkr]) * px).to_integral_value())
                        if tkr in last_seen_px:
                            last_seen_px[tkr] = last_seen_px[tkr] / px

        curve: list[A.TrackerEquityPoint] = []
        twrr_factor = ONE
        prev_nav: Decimal | None = None
        bm_factor = ONE
        bm_base_nav: Decimal | None = None

        for idx_d, d_i in enumerate(sim_dates):
            day_px = closes_by_date.get(d_i, {})
            for t_k, p_v in day_px.items():
                if p_v > ZERO:
                    last_seen_px[t_k] = p_v

            day_inflow = ZERO
            day_outflow = ZERO
            # Note: events occurring AFTER synthetic_inception_point (not applicable since d_i == first_tx_date,
            # except when future events exist after first_tx_date beyond snapshot window, skip future events)
            for tr in events_by_day.get(d_i, []):
                side = str(tr.side).upper()
                tkr = str(tr.ticker).strip().upper()
                q = Decimal(int(tr.shares or 0))
                px = _dec(tr.price)
                fee = _dec(tr.fees)
                if side == "BUY":
                    cur_cash -= q * px + fee
                    cur_pos[tkr] = cur_pos.get(tkr, 0) + int(q)
                    cur_basis[tkr] = cur_basis.get(tkr, ZERO) + (q * px + fee)
                    last_seen_px.setdefault(tkr, px)
                elif side == "SELL":
                    cur_cash += q * px - fee
                    prev_q = cur_pos.get(tkr, 0)
                    if prev_q > 0 and tkr in cur_basis:
                        removed = cur_basis[tkr] * q / Decimal(prev_q) if int(q) < prev_q else cur_basis[tkr]
                        cur_basis[tkr] = max(ZERO, cur_basis[tkr] - removed)
                        cur_realized += (q * px - fee) - removed
                    cur_pos[tkr] = max(0, prev_q - int(q))
                    if cur_pos[tkr] == 0:
                        cur_pos.pop(tkr, None)
                        cur_basis.pop(tkr, None)
                    last_seen_px.setdefault(tkr, px)
                elif side == "DEPOSIT":
                    cf = _dec(tr.cash_delta if tr.cash_delta is not None else px - fee)
                    cur_cash += cf
                    if cf >= ZERO:
                        day_inflow += cf
                    else:
                        day_outflow += -cf
                elif side == "WITHDRAWAL":
                    cf = _dec(tr.cash_delta if tr.cash_delta is not None else -(px + fee))
                    cur_cash += cf
                    if cf <= ZERO:
                        day_outflow += -cf
                    else:
                        day_inflow += cf
                elif side == "DIVIDEND":
                    d_amt = _dec(tr.cash_delta if tr.cash_delta is not None else px - fee)
                    cur_cash += d_amt
                    cur_dividends += d_amt
                elif side == "SPLIT" and cur_pos.get(tkr, 0) > 0 and px > ZERO:
                    cur_pos[tkr] = int((Decimal(cur_pos[tkr]) * px).to_integral_value())
                    if tkr in last_seen_px and tkr not in day_px:
                        last_seen_px[tkr] = last_seen_px[tkr] / px

            for ca in ca_by_day.get(d_i, []):
                tkr_ca = str(ca.get("ticker") or "").strip().upper()
                kind_ca = str(ca.get("kind") or "").strip().upper()
                held_q = cur_pos.get(tkr_ca, 0)
                if held_q <= 0:
                    continue
                if kind_ca == "DIVIDEND" and (d_i, tkr_ca, "DIVIDEND") not in existing_ca_keys:
                    cps = _dec(ca.get("cash_per_share"))
                    if cps > ZERO:
                        d_amt = _q2(Decimal(held_q) * cps)
                        cur_cash += d_amt
                        cur_dividends += d_amt
                        ca_applied.append(f"{d_i.isoformat()} {tkr_ca} DIV +{d_amt}")
                elif kind_ca == "SPLIT" and (d_i, tkr_ca, "SPLIT") not in existing_ca_keys:
                    fac = _dec(ca.get("factor"))
                    if fac > ZERO:
                        new_q = int((Decimal(held_q) * fac).to_integral_value())
                        if new_q > 0:
                            cur_pos[tkr_ca] = new_q
                            if tkr_ca in last_seen_px and tkr_ca not in day_px:
                                last_seen_px[tkr_ca] = last_seen_px[tkr_ca] / fac
                            ca_applied.append(f"{d_i.isoformat()} {tkr_ca} SPLIT x{fac}")

            pos_val = ZERO
            for tkr_h, q_h in cur_pos.items():
                if q_h <= 0:
                    continue
                px_m = (
                    day_px.get(tkr_h)
                    or last_seen_px.get(tkr_h)
                    or (latest_closes.get(tkr_h) if synthetic_inception_point else None)
                    or (cur_basis[tkr_h] / Decimal(q_h) if tkr_h in cur_basis and q_h > 0 else ZERO)
                )
                pos_val += Decimal(q_h) * px_m

            nav = _q2(cur_cash + pos_val)
            basis_tot = sum(cur_basis.values(), ZERO)
            cum_pnl = _q2((pos_val - basis_tot) + cur_realized + cur_dividends)

            if prev_nav is not None:
                # Start-of-day inflows, end-of-day outflows -> handles full/large withdrawals without distortion
                denom = prev_nav + day_inflow
                if denom > ZERO:
                    r_sub = ((nav + day_outflow) / denom) - ONE
                    twrr_factor *= (ONE + r_sub)
            prev_nav = nav

            if idx_d > 0:
                bm_factor *= (ONE + bm_returns_by_date.get(d_i, ZERO))
            if bm_base_nav is None:
                bm_base_nav = max(nav, ONE)
            bm_idx = _q2(bm_base_nav * bm_factor)

            curve.append(A.TrackerEquityPoint(
                date=d_i.isoformat(),
                nav_egp=float(nav),
                cum_pnl_egp=float(cum_pnl),
                bm_indexed_egp=float(bm_idx),
            ))

        twrr_pct = float(_q2((twrr_factor - ONE) * HUNDRED)) if len(curve) >= 2 else 0.0
        return curve, {
            "performance_basis": "ACTUAL_TRACKED",
            "inception_date": first_tx_date.isoformat(),
            "twrr_pct": twrr_pct,
            "dividends_received_egp": float(_q2(cur_dividends)),
            "net_contributions_egp": float(_q2(net_contributions)),
            "corporate_actions_applied": ca_applied,
            "methodology_note": (
                f"ACTUAL_TRACKED: Reconstructed chronologically from {len(dated_events)} dated events "
                f"since {first_tx_date.isoformat()} using chain-linked TWRR and Decimal accounting."
            ),
        }

    # Hypothetical static-holdings fallback when positions were entered directly without dated transactions
    held_tkrs = {t: q for t, q in sp.positions.items() if q > 0}
    if held_tkrs and sorted_dates:
        tail = sorted_dates[-60:]
        cost_basis_tot = sum(
            Decimal(q) * (_dec(sp.avg_costs[t]) if t in sp.avg_costs else latest_closes.get(t, ZERO))
            for t, q in held_tkrs.items()
        )
        curve = []
        nav0: Decimal | None = None
        bm_factor = ONE
        last_static_px: dict[str, Decimal] = {}
        for idx_d, d_i in enumerate(tail):
            day_px = closes_by_date.get(d_i, {})
            for t_k, p_v in day_px.items():
                if p_v > ZERO:
                    last_static_px[t_k] = p_v
            pos_val = ZERO
            for t, q in held_tkrs.items():
                px = day_px.get(t) or last_static_px.get(t) or _dec(sp.avg_costs.get(t)) or latest_closes.get(t, ZERO)
                if px > ZERO:
                    pos_val += Decimal(q) * px
            nav = _q2(_dec(sp.cash_egp) + pos_val)
            if nav0 is None:
                nav0 = max(nav, ONE)
            if idx_d > 0:
                bm_factor *= (ONE + bm_returns_by_date.get(d_i, ZERO))
            curve.append(A.TrackerEquityPoint(
                date=d_i.isoformat(),
                nav_egp=float(nav),
                cum_pnl_egp=float(_q2(pos_val - cost_basis_tot + _dec(sp.realized_pnl_egp))),
                bm_indexed_egp=float(_q2(nav0 * bm_factor)),
            ))
        twrr_pct = float(_q2(((Decimal(str(curve[-1].nav_egp)) / Decimal(str(curve[0].nav_egp))) - ONE) * HUNDRED)) if len(curve) >= 2 and curve[0].nav_egp > 0 else 0.0
        return curve, {
            "performance_basis": "HYPOTHETICAL_STATIC_HOLDINGS",
            "inception_date": tail[0].isoformat(),
            "twrr_pct": twrr_pct,
            "dividends_received_egp": sp.dividends_received_egp,
            "net_contributions_egp": round(curve[0].nav_egp, 2) if curve else 0.0,
            "corporate_actions_applied": [],
            "methodology_note": (
                "HYPOTHETICAL_STATIC_HOLDINGS: No dated fill journal exists; curve simulates holding current static positions over recent market sessions and must NOT be treated as actual realized history."
            ),
        }

    return [], {
        "performance_basis": "EMPTY",
        "inception_date": None,
        "twrr_pct": None,
        "dividends_received_egp": sp.dividends_received_egp,
        "net_contributions_egp": 0.0,
        "corporate_actions_applied": [],
        "methodology_note": "No tracked positions or dated transactions recorded yet.",
    }


__all__ = ["reconstruct_tracker_performance"]
