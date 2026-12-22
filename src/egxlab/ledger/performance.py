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

from bisect import bisect_left
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Mapping, Sequence
from zoneinfo import ZoneInfo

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


def _cash_delta(tr: A.TrackerFill) -> Decimal:
    """Signed cash effect of one journal row, net of fees."""
    side, px, fee = str(tr.side).upper(), _dec(tr.price), _dec(tr.fees)
    notional = Decimal(int(tr.shares or 0)) * px
    if side == "BUY":
        return -(notional + fee)
    if side == "SELL":
        return notional - fee
    if side == "SPLIT":
        return ZERO
    if tr.cash_delta is not None:
        return _dec(tr.cash_delta)
    return -(px + fee) if side == "WITHDRAWAL" else px - fee


def _opening_holdings(sp: A.ScannerPortfolioOut, dated_events: Sequence[tuple[date, int, A.TrackerFill]],
                      ) -> tuple[dict[str, int], dict[str, Decimal], bool]:
    """Undo the journal from today's positions: (shares, cost basis) held before its first entry, and whether the
    saved positions hold at least what the journal says."""
    qty = {t: Decimal(q) for t, q in sp.positions.items()}
    basis = {t: q * _dec(sp.avg_costs.get(t)) for t, q in qty.items()}
    for _ed, _idx, tr in reversed(dated_events):
        side, tkr, q, px = str(tr.side).upper(), str(tr.ticker).strip().upper(), Decimal(int(tr.shares or 0)), _dec(tr.price)
        if side == "BUY":
            qty[tkr] = qty.get(tkr, ZERO) - q
            basis[tkr] = basis.get(tkr, ZERO) + _cash_delta(tr)
        elif side == "SELL":
            qty[tkr] = qty.get(tkr, ZERO) + q
            basis[tkr] = basis.get(tkr, ZERO) + _cash_delta(tr) - _dec(tr.realized_pnl)
        elif side == "SPLIT" and px > ZERO:
            qty[tkr] = qty.get(tkr, ZERO) / px
    shares = {t: int(q.to_integral_value()) for t, q in qty.items()}
    opening = {t: q for t, q in shares.items() if q > 0}
    return opening, {t: basis[t] for t in opening}, all(q >= 0 for q in shares.values())


def reconstruct_tracker_performance(
    *,
    sp: A.ScannerPortfolioOut,
    as_of_date: str,
    dates: Sequence[date],
    closes_by_date: Mapping[date, Mapping[str, Decimal]],
    bm_returns_by_date: Mapping[date, Decimal],
    latest_closes: Mapping[str, Decimal],
) -> tuple[list[A.TrackerEquityPoint], dict[str, object]]:
    """Reconstruct dated NAV curve, TWRR, net contributions, dividends, and explicit performance basis.

    Args:
        sp: Loaded portfolio tracker state and complete journal.
        as_of_date: String ISO date of latest available market snapshot.
        dates: Sorted trading dates in the evaluation window (e.g. recent sessions covering transactions).
        closes_by_date: Market close prices keyed by ``trade_date -> ticker -> Decimal``.
        bm_returns_by_date: Daily benchmark simple returns keyed by ``trade_date -> Decimal``.
        latest_closes: Most recent known close per ticker.
    """
    dated_events: list[tuple[date, int, A.TrackerFill]] = []
    undated_count = 0
    for idx, tr in enumerate(sp.trades):
        ed = _event_date(tr.ts)
        if ed is None:
            undated_count += 1
        else:
            dated_events.append((ed, idx, tr))

    # Check whether we have genuine chronological dated history covering the portfolio
    has_dated_history = len(dated_events) > 0 and undated_count == 0
    sorted_dates = sorted(set(dates))

    if has_dated_history and sorted_dates:
        dated_events.sort(key=lambda x: (x[0], x[1]))
        first_tx_date, last_tx_date = dated_events[0][0], dated_events[-1][0]
        sim_dates = [d for d in sorted_dates if d >= first_tx_date]
        # Events after the last price session still count: they get one closing point at the last known prices.
        after_last_bar = not sim_dates or last_tx_date > sim_dates[-1]
        if after_last_bar:
            sim_dates.append(last_tx_date)

        # An event dated on a day without prices (weekend, holiday) counts on the next session.
        events_by_day: dict[date, list[A.TrackerFill]] = {}
        net_flow_cash = ZERO
        net_contributions = ZERO
        for ed, _idx, tr in dated_events:
            events_by_day.setdefault(sim_dates[bisect_left(sim_dates, ed)], []).append(tr)
            delta = _cash_delta(tr)
            net_flow_cash += delta
            if str(tr.side).upper() in ("DEPOSIT", "WITHDRAWAL"):
                net_contributions += delta

        # Cash and shares the journal does not explain were there before its first entry.
        initial_cash = max(ZERO, _dec(sp.cash_egp) - net_flow_cash)
        cur_pos, cur_basis, reconciled = _opening_holdings(sp, dated_events)
        no_cost = sorted(t for t in cur_pos if cur_basis.get(t, ZERO) <= ZERO)
        for tkr in no_cost:                             # flat at the first known price until that date, so no gain is invented
            px0 = next((closes_by_date[d][tkr] for d in sim_dates if tkr in closes_by_date.get(d, {})), latest_closes.get(tkr, ZERO))
            cur_basis[tkr] = Decimal(cur_pos[tkr]) * px0
        opening_tickers = sorted(cur_pos)
        net_contributions += initial_cash + sum(cur_basis.values(), ZERO)

        cur_cash = initial_cash
        cur_realized = ZERO
        cur_dividends = ZERO
        last_seen_px: dict[str, Decimal] = {}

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
            for tr in events_by_day.get(d_i, []):
                side = str(tr.side).upper()
                tkr = str(tr.ticker).strip().upper()
                q = int(tr.shares or 0)
                px = _dec(tr.price)
                delta = _cash_delta(tr)
                cur_cash += delta
                if side == "BUY":
                    cur_pos[tkr] = cur_pos.get(tkr, 0) + q
                    cur_basis[tkr] = cur_basis.get(tkr, ZERO) - delta
                    last_seen_px.setdefault(tkr, px)
                elif side == "SELL":
                    prev_q = cur_pos.get(tkr, 0)
                    if prev_q > 0 and tkr in cur_basis:
                        removed = cur_basis[tkr] * q / Decimal(prev_q) if q < prev_q else cur_basis[tkr]
                        cur_basis[tkr] = max(ZERO, cur_basis[tkr] - removed)
                        cur_realized += delta - removed
                    cur_pos[tkr] = max(0, prev_q - q)
                    if cur_pos[tkr] == 0:
                        cur_pos.pop(tkr, None)
                        cur_basis.pop(tkr, None)
                    last_seen_px.setdefault(tkr, px)
                elif side in ("DEPOSIT", "WITHDRAWAL"):
                    if delta >= ZERO:
                        day_inflow += delta
                    else:
                        day_outflow += -delta
                elif side == "DIVIDEND":
                    cur_dividends += delta
                elif side == "SPLIT" and cur_pos.get(tkr, 0) > 0 and px > ZERO:
                    cur_pos[tkr] = int((Decimal(cur_pos[tkr]) * px).to_integral_value())
                    if tkr in last_seen_px and tkr not in day_px:
                        last_seen_px[tkr] = last_seen_px[tkr] / px

            pos_val = ZERO
            for tkr_h, q_h in cur_pos.items():
                px_m = (
                    day_px.get(tkr_h)
                    or last_seen_px.get(tkr_h)
                    or (latest_closes.get(tkr_h) if after_last_bar and idx_d == len(sim_dates) - 1 else None)
                    or cur_basis.get(tkr_h, ZERO) / Decimal(q_h)
                )
                pos_val += Decimal(q_h) * px_m

            nav = _q2(cur_cash + pos_val)
            basis_tot = sum(cur_basis.values(), ZERO)
            cum_pnl = _q2((pos_val - basis_tot) + cur_realized + cur_dividends)

            if prev_nav is not None:
                # Start-of-day inflows, end-of-day outflows -> handles full/large withdrawals without distortion
                denom = prev_nav + day_inflow
                if denom > ZERO:
                    twrr_factor *= (nav + day_outflow) / denom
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
        actual = reconciled and not opening_tickers
        note = (
            f"ACTUAL_TRACKED: Reconstructed chronologically from {len(dated_events)} dated events "
            f"since {first_tx_date.isoformat()} using chain-linked TWRR and Decimal accounting."
            if actual else
            f"HYPOTHETICAL_STATIC_HOLDINGS: {len(dated_events)} dated events since {first_tx_date.isoformat()} are replayed, "
            "but the journal does not explain every share held now."
        )
        if opening_tickers:
            note += f" Assumed held since before the first entry: {', '.join(opening_tickers)}."
        if no_cost:
            note += f" No saved cost for {', '.join(no_cost)}: held at the first known price until that date."
        if not reconciled:
            note += " The saved positions hold fewer shares than the journal, so the curve can differ from the saved total."
        if after_last_bar:
            note += f" The last point ({last_tx_date.isoformat()}) uses the last known prices."
        return curve, {
            "performance_basis": "ACTUAL_TRACKED" if actual else "HYPOTHETICAL_STATIC_HOLDINGS",
            "inception_date": first_tx_date.isoformat(),
            "twrr_pct": twrr_pct,
            "dividends_received_egp": float(_q2(cur_dividends)),
            "net_contributions_egp": float(_q2(net_contributions)),
            "methodology_note": note,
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
        "methodology_note": "No tracked positions or dated transactions recorded yet.",
    }


__all__ = ["reconstruct_tracker_performance"]
