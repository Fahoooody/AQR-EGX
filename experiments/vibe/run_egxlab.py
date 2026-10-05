"""Expected results (hand arithmetic) and Path B results (egxlab features + egxlab replay) for the comparison.

    uv run python experiments/vibe/run_egxlab.py <out.json>

Features: baseline_v1 expressions evaluated by egxlab.features on the demo fixture panel (saved as CSV for compare.py).
Scenarios: expected values come from the arithmetic written here; Path B actuals from egxlab.execution.replay.simulate.
"""
import json
import sys
from datetime import date
from decimal import Decimal as Dec
from pathlib import Path

import pandas as pd

from egxlab import contracts as C
from egxlab.execution.replay import Order, ReplayParams, simulate
from egxlab.execution.rules import RuleBook
from egxlab.features import baseline_feature_set, evaluate
from egxlab.ledger.book import SettlementPolicy, derive_corporate_action_events, rebuild

HERE = Path(__file__).parent
FIX = HERE / "fixtures"
R, T = C.RuleType, C.LedgerEventType
REC = __import__("datetime").datetime(2026, 3, 1, 12, tzinfo=__import__("datetime").timezone.utc)
FEATURES = ["mom_20", "mom_60", "mom_120", "mom_120_skip5", "rev_5", "vol_20", "vol_60", "adv_20", "maxdd_60",
            "missing_bar_ratio_60", "zero_volume_ratio_20"]


def panels(df: pd.DataFrame) -> dict[str, pd.DataFrame]:
    df = df.copy(); df["session"] = pd.to_datetime(df["session"]).dt.date
    return {f: df.pivot(index="session", columns="security_id", values=f).sort_index()
            for f in ("open", "high", "low", "close", "volume", "value_traded")}


def features_part(out_dir: Path) -> None:
    p = panels(pd.read_csv(FIX / "demo_bars.csv"))
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, expr in baseline_feature_set().features.items():
        evaluate(expr, p).to_csv(out_dir / f"{name}.csv")


# ------------------------------------------------------------------------ scenarios
def rule(rid, rt, value):
    return C.MarketRuleVersion(rule_id=rid, rule_type=rt, scope="sim", value=value, effective_from=date(2020, 1, 1), origin=C.Origin.FIXTURE)


def rulebook() -> RuleBook:
    r = json.loads((FIX / "hand_rules.json").read_text())
    rs = [rule("c", R.COMMISSION, r["commission"]), rule("x", R.EXCHANGE_FEE, r["exchange_fee"]), rule("t", R.TAX, r["tax"]),
          rule("l", R.LOT_SIZE, {"lot": r["lot"]}), rule("k", R.TICK_SIZE, {"bands": [[None, "0.01"]]}),
          rule("s", R.SETTLEMENT_LAG_SESSIONS, {"sessions": r["settlement_lag_sessions"]}),
          rule("m", R.MAX_PARTICIPATION, {"cap": r["max_participation"]})]
    return RuleBook(rs, allow_origins={C.Origin.FIXTURE})


def ev(i, typ, day, **kw):
    return C.LedgerEvent(event_id=i, lane=C.Lane.PAPER, account_id="paper", event_type=typ, event_date=day, recorded_at=REC,
                         origin=C.Origin.FIXTURE, **kw)


def fill_dict(f: C.LedgerEvent) -> dict:
    return {"session": f.event_date.isoformat(), "security_id": f.security_id, "side": f.event_type.value, "qty": str(f.quantity),
            "price": str(f.price), "fees": str(f.fees), "settlement_date": None if f.settlement_date is None else f.settlement_date.isoformat()}


def scenarios() -> dict:
    bars = pd.read_csv(FIX / "hand_bars.csv")
    sess = sorted(bars["session"].unique())
    S = [date.fromisoformat(s) for s in sess]
    b = bars.copy(); b["session"] = pd.to_datetime(b["session"])
    frame = b[["security_id", "session", "open", "high", "low", "close", "volume", "value_traded"]]
    op = lambda sec, i: Dec(str(bars[(bars.security_id == sec) & (bars.session == sess[i])]["open"].iloc[0]))
    rb = rulebook(); pol = SettlementPolicy.from_rulebook(rb, S)
    P = ReplayParams(participation_cap=Dec("0.1"), origin=C.Origin.FIXTURE, recorded_at=REC)
    sc = json.loads((FIX / "scenarios.json").read_text())
    out: dict = {"sessions": sess}

    def book(events, as_of): return rebuild(events, as_of, pol)

    # S1 --------------------------------------------------------------
    dep = lambda amt: [ev("dep", T.CASH_DEPOSIT, S[0], amount=Dec(amt))]
    res = simulate([Order("o", "HFA", "BUY", S[2], target_value=Dec("50000"))], frame, rb, book(dep(100000), S[0]), P)
    out["S1_next_session_fill"] = {"expected": {"fill_session": sess[3], "price_basis": "open", "price": str(op("HFA", 3)), "fills_on_signal_session": 0},
                                   "path_b": {"fills": [fill_dict(f) for f in res.fills]}}
    # S2 --------------------------------------------------------------
    res = simulate([Order("o", "HFB", "BUY", S[5], target_value=Dec("50000"))], frame, rb, book(dep(100000), S[0]), P)
    out["S2_suspension_skip"] = {"expected": {"fill_session": sess[8], "price": str(op("HFB", 8)), "no_fill_on": [sess[6], sess[7]]},
                                 "path_b": {"fills": [fill_dict(f) for f in res.fills], "notes": res.notes}}
    # S3 --------------------------------------------------------------
    res = simulate([Order("o", "HFA", "BUY", S[9], target_value=Dec("1000"))], frame, rb, book(dep(100000), S[0]), P)
    f = res.fills[0]; n = f.quantity * f.price
    exp_fee = (max(n * Dec("0.0015"), Dec(5)) + n * Dec("0.0002")).quantize(Dec("0.01"))
    out["S3_commission_minimum"] = {"expected": {"fee_formula": "max(0.0015*notional, 5.00) + 0.0002*notional (buy tax 0)", "fee_given_path_b_fill": str(exp_fee),
                                                 "commission_is_minimum": bool(n * Dec("0.0015") < 5), "notional": str(n)},
                                    "path_b": {"fills": [fill_dict(f)]}}
    # S4 --------------------------------------------------------------
    cash0 = Dec("30000")
    r1 = simulate([Order("b1", "HFA", "BUY", S[0], target_value=Dec("27000"))], frame, rb, book(dep(30000), S[0]), P)
    q1 = r1.fills[0].quantity
    ev1 = dep(30000) + r1.fills
    r2 = simulate([Order("s", "HFA", "SELL", S[3], quantity=q1), Order("b2", "HFC", "BUY", S[3], target_value=Dec("27000"))],
                  frame, rb, book(ev1, S[3]), P)
    settled = cash0 - r1.fills[0].quantity * r1.fills[0].price - r1.fills[0].fees      # sale proceeds not yet settled on the buy session
    pc = op("HFC", 4)
    qmax = max(q for q in range(0, 5000) if q * pc + max(Dec(q) * pc * Dec("0.0015"), Dec(5)) + Dec(q) * pc * Dec("0.0002") <= settled)
    out["S4_settled_cash_only"] = {"expected": {"buy_session": sess[4], "settled_cash_before_sale_settles": str(settled), "max_hfc_qty_affordable": qmax,
                                                "unfunded_buy_must_not_fill": True},
                                   "path_b": {"first_buy": [fill_dict(f) for f in r1.fills], "second": [fill_dict(f) for f in r2.fills],
                                              "rejections": [[o.order_id, why] for o, why in r2.rejections]}}
    # S5 --------------------------------------------------------------
    r = simulate([Order("b", "HFC", "BUY", S[4], target_value=Dec("90000"))], frame, rb, book(dep(100000), S[0]), P)
    q = r.fills[0].quantity
    ca = [C.CorporateAction(action_id="ca_hfc_split", security_id="HFC", action_type=C.CorporateActionType.STOCK_SPLIT, origin=C.Origin.FIXTURE,
                            ex_date=S[8], ratio_new=Dec(2), ratio_old=Dec(1))]
    base = dep(100000) + r.fills
    der = derive_corporate_action_events(ca, base, C.Lane.PAPER, "paper", allow_origins={C.Origin.FIXTURE}, recorded_at=REC)
    after = rebuild(base + der, S[8], pol)
    cl = lambda sec, i: Dec(str(bars[(bars.security_id == sec) & (bars.session == sess[i])]["close"].iloc[0]))
    cash = rebuild(base, S[7], pol).cash_settled
    # expected equity ratio ex-date close / previous close: shares double, raw price roughly halves
    exp_ratio = float((2 * q * cl("HFC", 8) + cash) / (q * cl("HFC", 7) + cash))
    out["S5_split"] = {"expected": {"shares_after_ex_date": format(2 * q, "f"), "equity_ratio_ex_date_close_over_prev_close": exp_ratio,
                                    "equity_must_not_halve": True, "hfc_qty_bought": format(q, "f")},
                       "path_b": {"shares_after_ex_date": str(after.shares.get("HFC")), "derived_events": [e.event_type.value for e in der],
                                  "equity_ratio": float(after.equity({"HFC": cl("HFC", 8)}) / (q * cl("HFC", 7) + cash))}}
    out["scenario_defs"] = sc
    return out


if __name__ == "__main__":
    out_path = Path(sys.argv[1])
    features_part(out_path.parent / "pathb_features")
    out_path.write_text(json.dumps(scenarios(), indent=1, default=str))
    print("wrote", out_path)
