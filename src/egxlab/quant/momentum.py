"""Momentum Strategy Backtester (DR-011, roadmap phase 2).

Two modes, one signal definition (``signal_expr``) in the restricted factor language:

* ``cross_sectional``: the log return over ``lookback`` sessions ending ``skip`` sessions ago; the ``top_k`` highest.
* ``time_series``: the same signal, but only a security whose own signal is positive is held (``min_factor = 0``); an
  unfilled slot stays in cash.
* ``trend_ma``: log(close) - log(mean close over ``lookback``); held only above its moving average (``min_factor = 0``).

**replay** (synthetic or DEMO panels) runs the application's own research runner, unchanged: the shared execution
definition (point-in-time decision inputs at each rebalance session's cutoff, next-eligible-session fills, settled cash,
lots, participation cap, modeled fees from the fee profile), every grid variant recorded as a trial in the quant home's
trial register (``trials.sqlite``), purged chronological walk-forward selection, the protected final holdout read at
most once and counted family-wide, deflated Sharpe with the family's trial count, a 2x cost stress. The equity curve and
trades come from ``simulate_variant`` of the deployable variant; the benchmark is an equal-weight portfolio of every
eligible security through the SAME replay and costs. Spread and slippage ASSUMPTIONS are applied after the replay as a
separate drag on traded notional (the replay itself charges modeled fees only). A synthetic panel is materialised into
a private replay home (DEMO-origin closes, FIXTURE demo rules, fills at the next session's close).

**signal_study** (any panel, the only mode for staged real data, whose execution backtest is DISABLED by the matrix):
no trades; for each rebalance session the signal known at that close is compared with the following ``horizon``-session
return (rank correlation; top-minus-rest spread for the cross-section; hit rate for time-series signals). A forward
window that touches a withheld return or a gap is excluded, never bridged.
"""
from __future__ import annotations

import math
from datetime import date, datetime, time
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
from scipy import stats as sps

from egxlab import contracts as C
from egxlab.contracts import content_hash
from egxlab.db.store import Store
from egxlab.features.spec import field, op
from egxlab.quant.costs import CostAssumptions
from egxlab.quant.panel import PanelRefused, ResearchPanel
from egxlab.quant.workbench import EngineResult, EngineSpec, ParamSpec, register

VERSION = "momentum-backtester/1"
CAIRO = ZoneInfo("Africa/Cairo")
PPY = 252
BENCH_EXPR = op("ts_mean", field("close"), window=1)        # finite for every priced security: ranks nothing, holds all

SPEC = EngineSpec(
    name="momentum", version=VERSION, title="Momentum strategy backtester",
    summary=("Cross-sectional, time-series and moving-average trend momentum: full replay through the lab's own "
             "execution definition and trial register on synthetic or demo data; signal study on any panel."),
    panel_kinds=("synthetic", "demo", "staged"),
    params=(
        ParamSpec("mode", "choice", "replay", "replay (trades, synthetic/demo only) or signal_study (no trades)",
                  choices=("replay", "signal_study")),
        ParamSpec("signal", "choice", "cross_sectional", "which momentum signal",
                  choices=("cross_sectional", "time_series", "trend_ma")),
        ParamSpec("lookback", "int", 120, "signal lookback in sessions", 2, 500),
        ParamSpec("skip", "int", 5, "most recent sessions skipped (not used by trend_ma)", 0, 60),
        ParamSpec("rebalance", "int", 20, "sessions between decisions", 1, 250),
        ParamSpec("top_k", "int", 3, "number of holdings (equal weight; unfilled slots stay in cash)", 1, 50),
        ParamSpec("grid_top_k", "list_float", [], "other top_k values the walk-forward may select between", 1, 50),
        ParamSpec("cash_buffer", "float", 0.02, "share of equity always kept in cash", 0.0, 0.5),
        ParamSpec("min_trade_frac", "float", 0.005, "smallest trade as a share of equity", 0.0, 0.2),
        ParamSpec("min_adv_egp", "float", 0.0, "minimum median traded value (liquidity filter)", 0.0, 1e12),
        ParamSpec("liq_window", "int", 20, "sessions of the liquidity median", 1, 250),
        ParamSpec("fill_price", "choice", "close", "next eligible session's price (open needs OHLC: demo only)",
                  choices=("close", "open")),
        ParamSpec("initial_cash", "float", 1_000_000.0, "starting cash (EGP)", 1_000.0, 1e10),
        ParamSpec("n_folds", "int", 4, "walk-forward folds", 2, 12),
        ParamSpec("min_train", "int", 60, "minimum training sessions of the first fold", 20, 2000),
        ParamSpec("holdout_sessions", "int", 60, "final sessions reserved as the protected holdout (0: none)", 0, 1000),
        ParamSpec("evaluate_holdout", "bool", False, "read the holdout once (counted family-wide; cannot be undone)"),
        ParamSpec("benchmark", "choice", "equal_weight_universe", "benchmark through the same replay",
                  choices=("equal_weight_universe", "none")),
        ParamSpec("horizon", "int", 20, "signal study: forward return horizon in sessions", 1, 250),
    ),
    uses_costs=True, needs_context=True, min_assets=2,
    limitations=(
        "Results are 'after modeled fees' (fee profile); spread and slippage are user ASSUMPTIONS applied as a separate "
        "drag; market impact beyond the participation cap is not modeled.",
        "Replay rules for synthetic panels are FIXTURE demo assumptions (tick 0.01, lot 1, settlement 2 sessions, "
        "participation cap 10%), not verified EGX rules.",
        "Simulated performance on synthetic or demo data says nothing about EGX securities; no investment validation.",
        "Staged real data supports the signal study only: its execution backtest gate is DISABLED.",
    ),
    capability={"backend_complete": "YES", "gui_complete": "YES (quant workbench)", "synthetic_verified": "YES",
                "restricted_historical_tested": "SIGNAL_STUDY_ONLY (replay DISABLED by the execution gate)",
                "production_data_eligible": "NO", "investment_validated": "NO"},
    family="strategy",
    purpose=("Does a cross-sectional or time-series momentum rule earn a return net of modeled costs out of sample, and "
             "is that return distinguishable from the best of the variants tried?"),
    comparable=("oos_sharpe_ann", "oos_max_drawdown"))


def signal_expr(signal: str, lookback: int, skip: int) -> dict[str, Any]:
    close = field("close")
    if signal == "trend_ma":
        return op("sub", op("log", close), op("log", op("ts_mean", close, window=lookback)))
    if skip >= lookback:
        raise ValueError("skip must be smaller than lookback")
    base = op("ts_lag", close, window=skip) if skip else close
    return op("ts_log_return", base, window=lookback - skip)


def bench_expr(expr: dict[str, Any]) -> dict[str, Any]:
    """An always-finite benchmark factor with the SAME lookback as ``expr``, so the benchmark's warm-up and first
    decision are the strategy's."""
    from egxlab.features.spec import lookback

    lb = lookback(expr)
    for w in (lb + 1, lb, lb + 2):
        e = op("ts_mean", field("close"), window=max(1, w))
        if lookback(e) == lb:
            return e
    raise ValueError(f"no benchmark expression with lookback {lb}")


def family_for(panel: ResearchPanel, signal: str) -> str:
    """One trial family per data source and engine, whatever the signal or the panel's length: DSR trial counts and
    holdout reads accumulate across every momentum variant searched on that source."""
    drop = {"n_sessions", "start", "subset", "end", "perturbed_after", "break", "store_digest", "action_masks"}
    key = {k: v for k, v in panel.provenance.items() if k not in drop}
    return f"quant-momentum/{panel.origin}/{content_hash(key)[:12]}"


def floor_for(signal: str) -> float | None:
    return None if signal == "cross_sectional" else 0.0


# ------------------------------------------------------------------------------------------------- replay home
DEMO_RULES = (("rule_quant_settlement_v1", C.RuleType.SETTLEMENT_LAG_SESSIONS, {"sessions": 2}, "EGX"),
              ("rule_quant_tick_v1", C.RuleType.TICK_SIZE, {"bands": [["1000000000", "0.01"]]}, "EGX"),
              ("rule_quant_lot_v1", C.RuleType.LOT_SIZE, {"lot": 1}, "EGX"),
              ("rule_quant_participation_v1", C.RuleType.MAX_PARTICIPATION, {"cap": "0.10"}, "sim"))


def materialise(panel: ResearchPanel, folder: Path) -> Path:
    """Write a synthetic panel once into a private replay home: DEMO-origin securities and close-only bars available at
    each session's close, and FIXTURE demo rules. Re-materialising the same panel is a no-op (keyed by its digest)."""
    from egxlab.identity import master
    from egxlab.marketdata import Bar, put_bars

    if panel.origin != "SYNTHETIC":
        raise ValueError("only synthetic panels are materialised")
    db = folder / f"replay_{panel.digest()[:20]}" / "home.sqlite"
    s = Store.open(db)
    try:
        if s.conn.execute("SELECT COUNT(*) FROM price_bars").fetchone()[0]:
            return db
        first = panel.sessions[0]
        obs = C.SourceObservation(observation_id=f"obs_quant_{panel.digest()[:20]}", origin=C.Origin.DEMO,
                                  source_id="quant:synthetic_panel", source_identity=f"synthetic panel {panel.digest()[:12]}",
                                  fetched_at=datetime(2026, 1, 1, tzinfo=CAIRO), content_hash=panel.digest(),
                                  parser_version="research-panel/1", retention_basis="synthetic, generated locally",
                                  notes="SYNTHETIC panel for a momentum replay; not market data")
        with s.tx():
            s.put_observation(obs)
        for k, sec in enumerate(panel.securities):
            master.add_version(s, C.SecurityVersion(security_id=sec, valid_from=first, ticker=sec, isin=f"ZZSYN{k + 1:07d}",
                                                    name_en=f"Synthetic {sec}", name_ar=f"اصطناعي {sec}", issuer_id=f"ISS-{sec}",
                                                    sector="Synthetic", origin=C.Origin.DEMO,
                                                    observation_id=obs.observation_id))
        vol = panel.volume if panel.volume is not None else panel.close * 0 + 1e5
        for d, row in panel.close.iterrows():
            bars = []
            for sec in panel.securities:
                c = row[sec]
                if not np.isfinite(c):
                    continue
                q = Decimal(str(round(float(c), 2)))
                v = vol.at[d, sec]
                vd = Decimal(int(v)) if np.isfinite(v) else None
                bars.append(Bar(sec, pd.Timestamp(d).date(), None, None, None, q, vd,
                                (q * vd).quantize(Decimal("0.01")) if vd is not None else None, None))
            if bars:
                put_bars(s, bars, obs, available_at=datetime.combine(pd.Timestamp(d).date(), time(15, 30), CAIRO))
        for rid, rt, value, scope in DEMO_RULES:
            s.put(C.MarketRuleVersion(rule_id=rid, rule_type=rt, scope=scope, value=value, effective_from=first,
                                      origin=C.Origin.FIXTURE, notes="quant replay assumption, not a verified EGX rule"))
        return db
    finally:
        s.close()


# ------------------------------------------------------------------------------------------------- metrics
def perf(equity: pd.Series) -> dict[str, float | None]:
    e = equity.dropna().astype(float)
    if len(e) < 2 or e.iloc[0] <= 0:
        return {"total_return": None, "cagr": None, "vol_ann": None, "sharpe_ann": None, "max_drawdown": None}
    r = e.pct_change().dropna()
    years = len(r) / PPY
    sd = float(r.std(ddof=1)) if len(r) > 1 else float("nan")
    dd = float(-(e / e.cummax() - 1).min())          # positive magnitude, as the runner reports it
    tot = float(e.iloc[-1] / e.iloc[0] - 1)
    return {"total_return": tot, "cagr": (1 + tot) ** (1 / years) - 1 if years > 0 and tot > -1 else None,
            "vol_ann": sd * math.sqrt(PPY) if math.isfinite(sd) else None,
            "sharpe_ann": float(r.mean()) / sd * math.sqrt(PPY) if math.isfinite(sd) and sd > 0 else None,
            "max_drawdown": dd}


def _clean(d: dict[str, Any]) -> dict[str, Any]:
    out = {}
    for k, v in d.items():
        if isinstance(v, (float, np.floating)):
            out[k] = float(v) if math.isfinite(float(v)) else None
        elif isinstance(v, np.integer):
            out[k] = int(v)
        elif isinstance(v, np.bool_):
            out[k] = bool(v)
        else:
            out[k] = v
    return out


# ------------------------------------------------------------------------------------------------- replay mode
def _replay(panel: ResearchPanel, p: dict[str, Any], seed: int | None, cost: CostAssumptions,
            ctx: dict[str, Any]) -> EngineResult:
    from egxlab.research import registry as REG
    from egxlab.research import runner as RN

    if panel.origin == "STAGED_RESEARCH":
        raise PanelRefused("execution backtests are DISABLED for staged research data (the matrix's execution_backtest "
                           "gate: no verified tick, lot and settlement rules, no raw OHLC); use mode=signal_study")
    rows, cols = np.nonzero(panel.withheld.to_numpy(dtype=bool))
    masked = {(str(panel.close.columns[c]), pd.Timestamp(panel.close.index[r]).date().isoformat())
              for r, c in zip(rows, cols)}
    if panel.origin == "DEMO":     # the replay's ledger books the recorded DEMO corporate actions itself
        masked -= {(s, d) for s, d in panel.provenance.get("action_masks", [])}
    if masked:
        raise PanelRefused(f"the panel withholds {len(masked)} returns (masks no recorded corporate action explains) that "
                           "a replay cannot account for; use mode=signal_study")
    if p["fill_price"] == "open" and panel.origin != "DEMO":
        raise PanelRefused("fills at the open need OHLC bars; synthetic panels are close-only (use fill_price=close)")
    qhome = ctx["qhome"]
    if panel.origin == "DEMO":
        if ctx.get("demo_store") is None:
            raise PanelRefused("no demo home is available for the replay")
        ro, owned = ctx["demo_store"], False
    else:
        ro, owned = Store.open_readonly(materialise(panel, qhome.folder / "replay_homes")), True
    writer = Store.open(qhome.folder / "trials.sqlite")
    try:
        expr = signal_expr(p["signal"], p["lookback"], p["skip"])
        base = {"top_k": p["top_k"], "rebalance": p["rebalance"], "min_adv_egp": p["min_adv_egp"],
                "liq_window": p["liq_window"], "cash_buffer": p["cash_buffer"], "min_trade_frac": p["min_trade_frac"],
                "price_basis": p["fill_price"]}
        if floor_for(p["signal"]) is not None:
            base["min_factor"] = floor_for(p["signal"])
        grid = [{}] + [{"top_k": int(k)} for k in sorted(set(p["grid_top_k"])) if int(k) != p["top_k"]]
        cfg = {"params": base, "grid": grid, "initial_cash": str(p["initial_cash"]), "origin": "DEMO",
               "knowledge": "available", "allow_rule_origins": ["FIXTURE"], "required_cost_rules": [],
               "n_folds": p["n_folds"], "min_train": p["min_train"], "holdout_sessions": p["holdout_sessions"],
               "evaluate_holdout": p["evaluate_holdout"], "cost_profile": cost.fee_profile, "n_boot": 500}
        family = family_for(panel, p["signal"])
        spec_body = {"expr": expr, "params": base, "grid": grid, "cfg": {k: v for k, v in cfg.items() if k != "params"}}
        hid = "hyp_qm_" + content_hash([family, spec_body])[:20]
        h = C.Hypothesis(hypothesis_id=hid, family=family, title=f"{p['signal']} momentum L{p['lookback']} S{p['skip']}",
                         sources=["quant workbench (owner-run research)"], rationale="momentum backtester experiment",
                         universe="identity.master.universe(LISTED)", inputs=["close", "volume"], formula={"expr": expr},
                         horizon_sessions=p["rebalance"], rebalance=f"every {p['rebalance']} sessions",
                         entry_exit="top_k by signal" + (" above zero" if floor_for(p["signal"]) is not None else ""),
                         costs=cost.fee_profile, constraints="long only, no leverage", benchmark=p["benchmark"],
                         failure_conditions="gates of the default gate spec", trial_budget=50,
                         created_at=datetime(2026, 1, 1, tzinfo=CAIRO), created_by="quant workbench", origin=C.Origin.DEMO)
        if REG.register_hypothesis(writer, h):
            REG.set_status(writer, hid, C.HypothesisStatus.FROZEN, "quant workbench", "frozen for evaluation",
                           C.Origin.DEMO)
        out = RN.run_hypothesis(ro, writer, h, config=cfg, seed=int(seed or 0), code_revision=VERSION)
        if out.selection is None or out.selection.status == C.TrialStatus.ERROR:
            errs = [t.error for t in out.trials if t.error]
            raise RuntimeError("the runner recorded an error: " + (errs[-1][:400] if errs else "; ".join(out.notes[:3])))
        sel = out.selection
        research = sel.split_spec["research"]
        end = date.fromisoformat(research[1])
        deploy = dict(sel.config.get("deployable_params") or {**RN.DEFAULT_PARAMS, **base})
        full = {**RN.DEFAULT_CONFIG, **cfg}
        run = RN.simulate_variant(RN._Context(ro, expr, full), deploy, end)
        eq = run.equity.dropna()
        trades = [{"session": e.event_date.isoformat(), "security": e.security_id,
                   "side": "BUY" if e.event_type == C.LedgerEventType.BUY_FILL else "SELL",
                   "quantity": float(e.quantity), "price": float(e.price), "notional": float(e.quantity * e.price),
                   "fees": float(e.fees)} for e in run.events
                  if e.event_type in (C.LedgerEventType.BUY_FILL, C.LedgerEventType.SELL_FILL)]
        tdf = pd.DataFrame(trades, columns=["session", "security", "side", "quantity", "price", "notional", "fees"])
        drag_bps = cost.spread_bps + cost.slippage_bps
        daily = (tdf.groupby("session")["notional"].sum() * drag_bps / 1e4 if len(tdf)
                 else pd.Series(dtype=float, index=pd.Index([], dtype=object)))     # no trade: no drag (all cash)
        cum_drag = pd.Series([float(daily[daily.index <= d.isoformat()].sum()) for d in eq.index], index=eq.index)
        curves = pd.DataFrame({"strategy_after_modeled_fees": eq.values,
                               "strategy_after_assumed_spread_slippage": (eq - cum_drag).values},
                              index=pd.Index([d.isoformat() for d in eq.index], name="session"))
        bench = None
        if p["benchmark"] == "equal_weight_universe":
            bp = {**deploy, "top_k": len(panel.securities)}
            bp.pop("min_factor", None)
            beq = RN.simulate_variant(RN._Context(ro, bench_expr(expr), full), bp, end).equity.dropna()
            curves["benchmark_equal_weight"] = beq.reindex(eq.index).values
            bench = _clean(perf(beq))
        strat = _clean(perf(eq))
        adj = _clean(perf(eq - cum_drag))
        folds = pd.DataFrame(sel.split_spec.get("folds") or [])
        trials = pd.DataFrame([{"trial_id": t.trial_id, "trial_number": t.trial_number, "stage": t.config.get("stage"),
                                "status": t.status.value, "sharpe": t.metrics.get("sharpe"),
                                "used_holdout": t.used_holdout, "error": (t.error or "")[:200]} for t in out.trials])
        m = sel.metrics
        excess = (strat["total_return"] - bench["total_return"]) if bench and strat["total_return"] is not None \
            and bench["total_return"] is not None else None
        summary = _clean({
            "mode": "replay", "signal": p["signal"], "hypothesis_id": hid, "family": family,
            "selection_trial_id": sel.trial_id, "selection_status": sel.status.value,
            "gates_passed": bool(out.gates) and all(g.passed for g in out.gates),
            "failed_gates": ", ".join(g.name for g in out.gates if not g.passed),
            "research_first_session": research[0], "research_last_session": research[1],
            "oos_sessions": m.get("oos_sessions"), "oos_sharpe_ann": m.get("sharpe_ann"), "oos_net_mean": m.get("net_mean"),
            "oos_net_mean_ci_low": m.get("net_mean_ci_low"), "oos_net_mean_ci_high": m.get("net_mean_ci_high"),
            "oos_max_drawdown": m.get("max_drawdown"), "dsr": m.get("dsr"), "n_trials_family": m.get("n_trials_family"),
            "net_mean_2x_cost": m.get("net_mean_2x_cost"), "holdout_accesses": m.get("holdout_accesses"),
            "holdout_sharpe": m.get("holdout_sharpe"), "holdout_sessions": m.get("holdout_sessions"),
            "deployable_top_k": deploy.get("top_k"), "n_trades": len(tdf),
            "fees_total": float(tdf["fees"].sum()) if len(tdf) else 0.0,
            "assumed_spread_slippage_drag": float(cum_drag.iloc[-1]) if len(cum_drag) else 0.0,
            **{f"backtest_{k}": v for k, v in strat.items()},
            **{f"backtest_after_assumptions_{k}": v for k, v in adj.items()},
            **({f"benchmark_{k}": v for k, v in bench.items()} if bench else {}),
            "excess_total_return_vs_benchmark": excess, "result_basis": "after modeled fees",
            "rules": "FIXTURE demo assumptions",
            "assumptions_not_applied": "impact and cash rate (the replay charges modeled fees only and holds cash at 0)",
            "knowledge_clock": "available (labelled retrospective: generated bars are known at their session's close)"})
        oos = out.oos_returns.dropna()
        oos_df = pd.DataFrame({"oos_net_return": oos.values}, index=pd.Index([d.isoformat() for d in oos.index],
                                                                              name="session"))
        return EngineResult(summary, {"equity_curves": curves, "trades": tdf, "oos_returns": oos_df,
                                      "walk_forward_folds": folds, "trials": trials,
                                      "runner_notes": {"notes": out.notes[:10], "unknown_rules": run.unknowns[:20],
                                                       "warnings": run.warnings[:20]}},
                            ["Walk-forward OOS figures are the concatenated test segments of the per-fold selected variant; "
                             "the equity curve is the deployable variant over the whole research period (in-sample "
                             "included) and is shown for inspection, not as evidence."])
    finally:
        writer.close()
        if owned:
            ro.close()


# ------------------------------------------------------------------------------------------------- signal study
def signal_panel(panel: ResearchPanel, signal: str, lookback: int, skip: int) -> pd.DataFrame:
    """The signal on each session from data up to that session only. Built from usable one-session log returns, so a
    window containing a gap or a withheld return (a level break) is unknown (NaN), never bridged."""
    lr = panel.log_returns()
    if signal == "trend_ma":
        c = panel.close.astype(float)
        whole = lr.notna().astype(float).rolling(lookback - 1, min_periods=lookback - 1).sum() == lookback - 1
        return (np.log(c) - np.log(c.rolling(lookback, min_periods=lookback).mean())).where(whole)
    n = lookback - skip
    return lr.shift(skip).rolling(n, min_periods=n).sum()


def forward_returns(panel: ResearchPanel, h: int) -> pd.DataFrame:
    """Return over (t, t+h] compounded from h usable one-session returns; NaN when any of them is missing or withheld."""
    r = panel.returns()
    lr = np.log1p(r)
    s = lr[::-1].rolling(h, min_periods=h).sum()[::-1].shift(-1)
    return np.expm1(s)


def _study(panel: ResearchPanel, p: dict[str, Any]) -> EngineResult:
    if p["signal"] != "trend_ma" and p["skip"] >= p["lookback"]:
        raise ValueError("skip must be smaller than lookback")
    sig = signal_panel(panel, p["signal"], p["lookback"], p["skip"])
    fwd = forward_returns(panel, p["horizon"])
    rows = []
    for i in range(0, len(sig.index), p["rebalance"]):
        d = sig.index[i]
        s, f = sig.loc[d], fwd.loc[d]
        both = s.notna() & f.notna()
        if both.sum() == 0:
            continue
        rec: dict[str, Any] = {"session": pd.Timestamp(d).date().isoformat(), "n": int(both.sum())}
        if both.sum() >= 3:
            rho = sps.spearmanr(s[both], f[both]).statistic
            rec["rank_ic"] = float(rho) if np.isfinite(rho) else None
            top = s[both].sort_values(ascending=False).index[: min(p["top_k"], int(both.sum()) - 1)]
            rec["top_minus_rest"] = float(f[both][top].mean() - f[both].drop(top).mean())
        if p["signal"] != "cross_sectional":
            pos = s[both] > 0
            rec["hit_rate"] = float(((f[both] > 0) == pos).mean())
            rec["held_fraction"] = float(pos.mean())
            rec["held_mean_fwd"] = float(f[both][pos].mean()) if pos.any() else None
            rec["not_held_mean_fwd"] = float(f[both][~pos].mean()) if (~pos).any() else None
        rows.append(rec)
    df = pd.DataFrame(rows)
    if df.empty:
        raise ValueError("no rebalance session has both a signal and a complete forward window")

    def stat(col: str, null: float = 0.0) -> dict[str, Any]:
        """Mean across rebalance points and its t-statistic against ``null`` (0.5 for a hit rate)."""
        x = df[col].dropna().astype(float) if col in df else pd.Series(dtype=float)
        sd = float(x.std(ddof=1)) if len(x) > 1 else 0.0
        return {f"{col}_mean": float(x.mean()) if len(x) else None,
                f"{col}_t": float((x.mean() - null) / (sd / math.sqrt(len(x)))) if len(x) > 1 and sd > 0 else None,
                f"{col}_n": len(x)}
    summary: dict[str, Any] = {"mode": "signal_study", "signal": p["signal"], "horizon": p["horizon"],
                               "rebalance_points": len(df),
                               "overlap_note": ("forward windows overlap (horizon > rebalance): t-statistics are overstated "
                                                "and not corrected") if p["horizon"] > p["rebalance"] else "non-overlapping"}
    for col in ("rank_ic", "top_minus_rest", "hit_rate", "held_mean_fwd", "not_held_mean_fwd"):
        summary.update(stat(col, 0.5 if col == "hit_rate" else 0.0))
    summary["withheld_returns_in_panel"] = int(panel.withheld.to_numpy(dtype=bool).sum())
    return EngineResult(_clean(summary), {"signal_study": df.set_index("session")},
                        ["A signal study measures association with later returns; it is not a tradable result and "
                         "carries no costs, fills or capacity."])


@register(SPEC)
def run(panel: ResearchPanel, p: dict[str, Any], seed: int | None, cost: CostAssumptions,
        ctx: dict[str, Any]) -> EngineResult:
    if p["mode"] == "signal_study":
        return _study(panel, p)
    return _replay(panel, p, seed, cost, ctx)


__all__ = ["SPEC", "run", "signal_expr", "materialise", "perf", "signal_panel", "forward_returns"]
