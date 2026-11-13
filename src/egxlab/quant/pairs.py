"""Mean-Reversion Pairs Trading Backtester (DR-011, roadmap phase 3). HYPOTHETICAL research only.

Every short leg is hypothetical: the lab has no verified EGX borrowing, short execution or margin terms, so a result
here is never executable and never reaches the ledger. A run without an explicit borrow-cost assumption is refused.

* **Training only.** The panel's first ``train_fraction`` of sessions is the training window. Every candidate pair is
  screened there and only there: Engle-Granger cointegration (statsmodels ``coint``) on log closes, the hedge ratio and
  intercept by OLS of log(A) on log(B), and the spread's half-life from an AR(1) fit. A pair qualifies with p-value
  <= ``pvalue_max`` and half-life within [``min_half_life``, ``max_half_life``]; the ``max_pairs`` lowest p-values are
  traded. The number of pairs tested is reported and the family is accounted for: Holm-adjusted p-values over every
  tested pair are reported beside the raw ones (selection still uses the raw p-value, a rule the summary records). A
  pair with a withheld return (mask) or a gap in the training window is excluded, with the reason recorded.
* **Half-life, units and uncertainty.** The spread's AR(1) is fitted in discrete form, s_t = c + phi s_{t-1} + e_t, so
  ``phi`` is persistence **per retained session**, not per calendar day. Under an exact OU discretisation at regular
  spacing d, phi = exp(-theta d), theta = -ln(phi)/d, and the half-life is ln(2)/theta. The screen reports the point
  estimate, the OLS standard error of phi, a normal 95% interval transformed monotonically into half-lives, and a
  calendar-day half-life only when session spacing is regular; with missing sessions or a long gap the per-observation
  phi is not a calendar rate and no calendar figure is given. Near a unit root the estimate is ill-conditioned: the
  interval can be unbounded, and selected pairs whose interval leaves the screening band are counted in the summary.
  A half-life describes the fitted spread; it is never position sizing, a borrow assumption or a prediction.
* **Signal.** z = (spread - mean) / sd with the training mean and sd (``zscore = fixed``) or a trailing window of past
  sessions only (``rolling``). Enter when |z| >= ``entry_z`` (short the rich leg, long the cheap leg), exit on a
  signed crossing (``z <= exit_z`` after a ``+z`` entry, or ``z >= -exit_z`` after a ``-z`` entry; includes crosses
  through zero), stop out at |z| >= ``stop_z`` or at the session where ``i - since >= max_hold`` from the fill session.
  No signal on a masked session.
* **Execution.** A signal at session t's close (including ``max_hold``) fills both legs at the NEXT session's close; if
  either leg has no close then, the fill fails (counted) and is retried on the following sessions up to ``max_wait``. Shares are whole numbers;
  value weights follow the hedge ratio (long value N against short value |beta| N, or the reverse).
* **Accounting.** Cash, long value and short liability are marked at each close (a leg without a close is marked at its
  last close and counted); costs per executed leg order are the modeled fee plus assumed spread and slippage; the short
  leg pays the assumed borrow rate for the calendar days held; idle cash earns the assumed cash rate. Equity = cash +
  long value - short liability.
* **Disclosed limits (T-012 measurements, synthetic data).** (1) *Ticker order:* the Engle-Granger test runs in one
  direction only, log(A) on log(B) with A the earlier ticker in column order, so the selection can change with column
  order: among simulated cointegrated pairs that pass in either direction, 24.5 % (26 of 106; phi 0.95, 250 sessions)
  pass in one direction only. A symmetric screen is an open owner decision and is not
  implemented. (2) *Hedge sign:* a non-positive hedge ratio (beta <= 0) is rejected even if the pair is cointegrated.
  (3) *Stale entry:* a pending entry whose fill failed and is retried later fills at the retry session at whatever the
  then-current z is, not at the z that triggered the signal. (4) *Half-life band:* ``min_half_life``/``max_half_life``
  are in half-lives, ln(2)/theta, not P044's characteristic time tau = 1/kappa; P044's 30-session threshold
  corresponds to a half-life of 20.8, so the default maximum of 60 admits tau up to 86.6 (about 2.9 times looser).
  (5) *Calendar conversion:* the calendar-day half-life uses the mean gap, an approximation (about +2.8 % on
  the measured case). (6) *Paper conformance:* conformance of the Engle-Granger screen to P004 is not established
  (statsmodels ``coint`` is used, with its MacKinnon p-values rather than P004's tables; P004 gives no rule for the
  regression direction).
* **Out of sample.** Trading, metrics and the equity curve cover only the test window; stability compares the test
  window's own hedge ratio, cointegration p-value and half-life with the training estimates (diagnostic, not refit).
"""
from __future__ import annotations

import itertools
import math
from collections.abc import Sequence
from datetime import date
from typing import Any

import numpy as np
import pandas as pd

from egxlab.quant.costs import CostAssumptions, CostRefused
from egxlab.quant.momentum import perf
from egxlab.quant.panel import PanelRefused, ResearchPanel
from egxlab.quant.workbench import EngineResult, EngineSpec, ParamSpec, register

VERSION = "pairs-backtester/3"

AR1_MIN_OBS = 10             # below this the AR(1) slope is not worth reporting a half-life for
_REGULAR_GAP_RATIO = 4.0     # max gap / median gap above which session spacing is treated as irregular
_Z95 = 1.959963984540054

SPEC = EngineSpec(
    name="pairs", version=VERSION, title="Mean-reversion pairs backtester (hypothetical shorts)",
    summary=("Training-only cointegration screening and hedge fitting, z-score entries/exits/stops, two-leg accounting "
             "with next-session fills, costs and an explicit borrow assumption; out-of-sample and stability analysis."),
    panel_kinds=("synthetic", "demo", "staged"),
    params=(
        ParamSpec("train_fraction", "float", 0.5, "share of sessions used for screening and fitting", 0.2, 0.8),
        ParamSpec("pvalue_max", "float", 0.05, "Engle-Granger p-value screen (training)", 0.0001, 0.5),
        ParamSpec("min_half_life", "float", 2.0, "minimum spread half-life (sessions, training)", 0.5, 500.0),
        ParamSpec("max_half_life", "float", 60.0, "maximum spread half-life (sessions, training)", 1.0, 1000.0),
        ParamSpec("max_pairs", "int", 3, "pairs traded at most", 1, 20),
        ParamSpec("zscore", "choice", "fixed", "z-score normalisation", choices=("fixed", "rolling")),
        ParamSpec("z_window", "int", 40, "rolling z-score window (past sessions only)", 5, 500),
        ParamSpec("entry_z", "float", 2.0, "enter at |z| >= entry_z", 0.5, 6.0),
        ParamSpec("exit_z", "float", 0.5,
                  "exit on signed crossing: z <= exit_z after +z entry, or z >= -exit_z after -z entry (includes crosses through zero)",
                  0.0, 3.0),
        ParamSpec("stop_z", "float", 4.0, "stop out at |z| >= stop_z", 1.0, 20.0),
        ParamSpec("max_hold", "int", 60,
                  "maximum sessions held before signalling exit at close (filled at the next eligible session)",
                  1, 1000),
        ParamSpec("max_wait", "int", 3, "sessions a failed fill is retried", 0, 20),
        ParamSpec("initial_cash", "float", 1_000_000.0, "starting cash (EGP)", 1_000.0, 1e10),
        ParamSpec("gross_per_pair", "float", 0.5, "long-leg value per pair as a share of initial cash / max_pairs",
                  0.05, 1.0),
        ParamSpec("max_assets_screened", "int", 20, "securities screened at most (pairs grow quadratically)", 2, 40),
    ),
    uses_costs=True, min_assets=2,
    limitations=(
        "HYPOTHETICAL: no verified EGX borrowing, short execution or margin; a short leg is never executable here and "
        "nothing reaches the ledger.",
        "Results are after modeled fees plus the stated spread, slippage, borrow and cash-rate ASSUMPTIONS.",
        "Cointegration p-values are screening scores over the tested family: raw and Holm-adjusted values are reported "
        "(selection uses the raw p), and a p-value is not a probability of profit.",
        "Half-life is an AR(1) point estimate on the training spread: its 95% interval can be wide or unbounded near a "
        "unit root, so a pair inside the band can have an interval outside it (counted in the summary). Calendar-day "
        "half-lives are only reported for regularly spaced sessions and use the mean gap.",
        "Ticker order: the Engle-Granger test runs in one direction only (log A on log B, A the earlier ticker), so "
        "selection can change with column order; on simulated pairs, 24.5% of those passing in either direction pass "
        "in one direction only. A symmetric screen is an open owner decision, not implemented.",
        "A non-positive hedge ratio (beta <= 0) is rejected even if the pair is cointegrated.",
        "A pending entry whose fill failed and is retried later fills at the retry session at the then-current z, "
        "whatever it is by then, not at the signalling z.",
        "The half-life band is in half-lives, ln(2)/theta, not P044's tau = 1/kappa: P044's 30-session threshold is a "
        "half-life of 20.8, and the default maximum of 60 admits tau up to 86.6 (about 2.9 times looser).",
        "The calendar-day half-life uses the mean gap, an approximation (about +2.8% on the measured case).",
        "Conformance of the Engle-Granger screen to P004 is not established (statsmodels coint is used, with MacKinnon "
        "p-values; P004 gives no rule for the regression direction).",
        "Fills at the next session's close cannot prove intraday execution; partial fills are not modeled.",
        "Exit signals use a signed crossing (z <= exit_z after +z entry, z >= -exit_z after -z entry), and max_hold counts "
        "from fill session to exit-signal close before filling at the next eligible session.",
    ),
    capability={"backend_complete": "YES", "gui_complete": "YES (quant workbench)", "synthetic_verified": "YES",
                "restricted_historical_tested": "NOT RUN (needs two SUITABLE_LIMITED histories; shorts hypothetical)",
                "production_data_eligible": "NO", "investment_validated": "NO"},
    family="strategy",
    purpose=('Does a training-screened cointegrated pair revert often enough to pay its costs, and does the fitted relationship hold in the test window?'),
    comparable=("oos_total_return", "oos_vol_ann", "oos_sharpe_ann", "oos_max_drawdown"))


def ar1_diag(spread: np.ndarray, session_dates: Sequence[date] | None = None) -> dict[str, Any]:
    """AR(1) persistence of a spread in per-observation units, with uncertainty and an optional calendar reading.

    The fitted model is the discrete form ``s_t = c + phi s_{t-1} + e_t`` by OLS on levels — the same estimator as
    ``statsmodels.tsa.ar_model.AutoReg(spread, 1, trend="c")`` (the tests check that agreement). ``phi`` is therefore
    **per retained observation**, not per calendar day. Under an exact OU discretisation at constant spacing ``d``,
    ``phi = exp(-theta d)``, so ``theta_per_obs = -ln(phi)`` and ``half_life = ln(2) / theta_per_obs``.

    Calendar figures need ``session_dates``. They are only produced when the spacing is regular
    (``max gap <= 4 * median gap``): with irregular gaps, one per-observation ``phi`` is not ``exp(-theta * mean gap)``
    (Jensen's inequality), so converting through the mean gap would bias the rate and the calendar fields stay ``None``.
    Even when regular, the calendar conversion uses the **mean** gap, which is an approximation whenever gaps differ
    (e.g. weekend gaps): it is linearised, not an irregular-spacing OU fit.

    Uncertainty: the OLS standard error of ``phi``, a normal 95% interval for ``phi`` transformed monotonically into
    half-lives (so it is asymmetric in half-life units), and the delta-method standard error of the half-life. These
    are asymptotic normal approximations and are poor near ``phi = 1``, where a half-life is heavy-tailed.

    ``status`` is one of ``mean_reverting`` (0 < phi < 1), ``no_mean_reversion`` (phi >= 1: unit root or explosive),
    ``oscillatory_or_inadmissible`` (phi <= 0, where ``-ln(phi)`` is not a decay rate), ``degenerate_constant`` (the
    spread never moves, so the slope is unidentified), ``non_finite_input`` or ``insufficient_data``.
    """
    s = np.asarray(spread, dtype=float)
    out: dict[str, Any] = {
        "n_obs": int(len(s)), "status": "insufficient_data", "phi": None, "phi_se": None, "phi_ci95": (None, None),
        "theta_per_obs": None, "half_life": None, "half_life_se": None, "half_life_ci95": (None, None),
        "theta_per_day": None, "half_life_calendar_days": None, "mean_gap_days": None, "max_gap_days": None,
        "spacing_regular": None,
        "note": f"need at least {AR1_MIN_OBS} observations to fit an AR(1) spread"}
    if len(s) < AR1_MIN_OBS:
        return out
    if not np.isfinite(s).all():
        out.update(status="non_finite_input", note="the spread contains a non-finite value; no AR(1) fit is reported")
        return out
    if float(np.ptp(s)) == 0.0:
        out.update(status="degenerate_constant",
                   note="the spread never changes: its AR(1) slope and half-life are unidentified")
        return out
    x, y = s[:-1], np.diff(s)
    X = np.column_stack([np.ones_like(x), x])
    coef, *_ = np.linalg.lstsq(X, y, rcond=None)
    resid = y - X @ coef
    dof = max(len(y) - 2, 1)
    se_g = math.sqrt(max(float(resid @ resid) / dof * np.linalg.inv(X.T @ X)[1, 1], 0.0))
    phi = float(1.0 + coef[1])
    out.update(phi=phi, phi_se=se_g, phi_ci95=(phi - _Z95 * se_g, phi + _Z95 * se_g))
    if session_dates is not None:
        dates = list(session_dates)
        if len(dates) != len(s):
            raise ValueError("session_dates must have one date per spread observation")
        gaps = np.diff(np.array([d.toordinal() for d in dates], dtype=float))
        if (gaps <= 0).any():
            raise ValueError("session_dates must be strictly increasing")
        med, mean, mx = float(np.median(gaps)), float(gaps.mean()), float(gaps.max())
        out.update(mean_gap_days=mean, max_gap_days=mx, spacing_regular=bool(mx <= _REGULAR_GAP_RATIO * med))
    if phi <= 0:
        out.update(status="oscillatory_or_inadmissible",
                   note="the fitted AR coefficient is not positive: the spread alternates sign, so -ln(phi) is not a "
                        "decay rate and no half-life is reported")
        return out
    if phi >= 1:
        out.update(status="no_mean_reversion",
                   note=f"phi {phi:.4f} >= 1: a unit root or an explosive spread; no half-life exists")
        return out
    theta = -math.log(phi)
    hl = math.log(2) / theta
    lo, hi = out["phi_ci95"]
    ci_lo = math.log(2) / -math.log(lo) if lo > 0 else 0.0          # the half-life tends to 0 as phi tends to 0
    ci_hi = math.log(2) / -math.log(hi) if hi < 1 else None         # an interval reaching phi = 1 has no finite upper half-life
    out.update(status="mean_reverting", theta_per_obs=float(theta), half_life=float(hl),
               half_life_se=float(math.log(2) * se_g / (theta ** 2 * phi)), half_life_ci95=(ci_lo, ci_hi))
    if out["spacing_regular"] is True:
        out.update(theta_per_day=float(theta / out["mean_gap_days"]),
                   half_life_calendar_days=float(hl * out["mean_gap_days"]),
                   note="calendar figures convert the per-observation rate through the mean gap (calendar days)")
    elif out["spacing_regular"] is False:
        out["note"] = (f"spacing irregular (max gap {out['max_gap_days']:.0f} vs median gap): the fitted phi is per "
                       "retained observation and a calendar-time theta is not identified from it, so the calendar "
                       "fields are left empty")
    return out


def half_life(spread: np.ndarray) -> float | None:
    """Half-life in observations of an AR(1) spread (point estimate; see :func:`ar1_diag` for uncertainty)."""
    return ar1_diag(spread)["half_life"]


def fit_pair(la: np.ndarray, lb: np.ndarray, session_dates: Sequence[date] | None = None) -> dict[str, Any]:
    """Engle-Granger p-value, OLS hedge ratio (log A on log B), intercept, spread mean/sd and half-life diagnostics."""
    from statsmodels.tsa.stattools import coint

    alpha, beta = np.linalg.lstsq(np.column_stack([np.ones_like(lb), lb]), la, rcond=None)[0]
    spread = la - alpha - beta * lb
    d = ar1_diag(spread, session_dates)
    return {"pvalue": float(coint(la, lb)[1]), "alpha": float(alpha), "beta": float(beta), "mean": float(spread.mean()),
            "sd": float(spread.std(ddof=1)), "half_life": d["half_life"], "half_life_se": d["half_life_se"],
            "half_life_ci95_low": d["half_life_ci95"][0], "half_life_ci95_high": d["half_life_ci95"][1],
            "half_life_status": d["status"], "phi": d["phi"], "phi_se": d["phi_se"],
            "half_life_calendar_days": d["half_life_calendar_days"], "spacing_mean_gap_days": d["mean_gap_days"],
            "spacing_max_gap_days": d["max_gap_days"], "spacing_regular": d["spacing_regular"]}


def _clean_window(panel: ResearchPanel, cols: list[str], rows: slice) -> str | None:
    if panel.close[cols].iloc[rows].isna().any().any():
        return "gap (missing close) in the window"
    if panel.withheld[cols].iloc[rows].to_numpy(dtype=bool).any():
        return "withheld return (event or extreme-move mask) in the window"
    return None


def _half_life_interval_leaves_band(f: dict[str, Any], p: dict[str, Any]) -> bool:
    """True when the 95% interval of the training half-life is not contained in the screening band.

    An open interval (``None`` on either side) is not contained in any finite band either, so it counts as leaving it."""
    lo, hi = f.get("half_life_ci95_low"), f.get("half_life_ci95_high")
    if lo is None or hi is None:
        return True
    return lo < p["min_half_life"] or hi > p["max_half_life"]


def screen(panel: ResearchPanel, p: dict[str, Any], n_train: int) -> pd.DataFrame:
    rows = []
    train = slice(0, n_train)
    for a, b in itertools.combinations(panel.securities[: p["max_assets_screened"]], 2):
        rec: dict[str, Any] = {"pair": f"{a}/{b}", "a": a, "b": b, "selected": False}
        why = _clean_window(panel, [a, b], train)
        if why:
            rows.append({**rec, "reason": why})
            continue
        f = fit_pair(np.log(panel.close[a].iloc[train].to_numpy(float)),
                     np.log(panel.close[b].iloc[train].to_numpy(float)), panel.sessions[train])
        rec.update(f)
        rec["half_life_interval_leaves_band"] = _half_life_interval_leaves_band(f, p)
        hl = f["half_life"]
        if f["pvalue"] > p["pvalue_max"]:
            rec["reason"] = f"p-value {f['pvalue']:.4f} > {p['pvalue_max']}"
        elif hl is None or not p["min_half_life"] <= hl <= p["max_half_life"]:
            rec["reason"] = f"half-life {None if hl is None else round(hl, 2)} outside [{p['min_half_life']}, {p['max_half_life']}]"
        elif not (f["sd"] > 0 and math.isfinite(f["sd"])) or f["beta"] <= 0:
            rec["reason"] = "degenerate spread or non-positive hedge ratio"
        else:
            rec["reason"] = "qualified"
        rows.append(rec)
    df = pd.DataFrame(rows)
    if len(df):
        # family accounting (QRP-001): every pair with an Engle-Granger p-value is one test; Holm-adjust them all and
        # report the adjusted values beside the raw ones. Selection below still uses the raw p-value — that rule is
        # recorded in the summary rather than silently changed.
        from statsmodels.stats.multitest import multipletests

        df["pvalue_holm"] = np.nan
        tested = df["pvalue"].notna()
        if tested.any():
            df.loc[tested, "pvalue_holm"] = multipletests(df.loc[tested, "pvalue"].to_numpy(float), method="holm")[1]
        q = df[df["reason"] == "qualified"].sort_values(["pvalue", "pair"]).head(p["max_pairs"])
        df.loc[q.index, "selected"] = True
        df.loc[q.index, "reason"] = "selected"
    return df


def simulate(panel: ResearchPanel, sel: pd.DataFrame, p: dict[str, Any], cost: CostAssumptions, n_train: int
             ) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    """Trade the selected pairs over the test window (sessions n_train..end) with next-session close fills."""
    close = panel.close.astype(float)
    withheld = panel.withheld.astype(bool)
    sessions = panel.sessions
    budget = p["initial_cash"] / p["max_pairs"] * p["gross_per_pair"]
    cash = float(p["initial_cash"])
    pos: dict[str, dict[str, Any]] = {}       # pair -> {"qa", "qb" (signed shares), "since", "dir"}
    pending: dict[str, dict[str, Any]] = {}   # pair -> {"target": +1 | -1 | 0 (flat), "age", "why"}
    hist = {r["pair"]: r for _, r in sel.iterrows()}
    last_close: dict[str, float] = {}
    for i in range(n_train):                  # marks before the first test close (never traded on)
        for sec in panel.securities:
            if np.isfinite(close.iloc[i][sec]):
                last_close[sec] = float(close.iloc[i][sec])
    trades, curve = [], []
    st = {"failed_fills": 0, "expired_orders": 0, "fees": 0.0, "spread_slippage": 0.0, "borrow": 0.0,
          "cash_interest": 0.0, "marks_at_last_close": 0, "signals_skipped_masked": 0}

    def zscore(pair: str, i: int) -> float | None:
        r = hist[pair]
        pa, pb = close[r["a"]].iloc[i], close[r["b"]].iloc[i]
        if not (np.isfinite(pa) and np.isfinite(pb)):
            return None
        s = math.log(pa) - r["alpha"] - r["beta"] * math.log(pb)
        if p["zscore"] == "fixed":
            return (s - r["mean"]) / r["sd"]
        lo = i - p["z_window"]
        if lo < 0:
            return None
        win = np.log(close[r["a"]].iloc[lo:i].to_numpy(float)) - r["alpha"] - r["beta"] * np.log(
            close[r["b"]].iloc[lo:i].to_numpy(float))
        if np.isnan(win).any() or win.std(ddof=1) <= 0:
            return None
        return (s - win.mean()) / win.std(ddof=1)

    def order(sec: str, qty: float, px: float, d: date, pair: str, why: str) -> None:
        nonlocal cash
        notional = qty * px
        c = cost.order_cost(notional)
        cash -= notional + c["total"]
        st["fees"] += c["fee"]
        st["spread_slippage"] += c["spread"] + c["slippage"]
        trades.append({"session": d.isoformat(), "pair": pair, "security": sec, "side": "BUY" if qty > 0 else "SELL",
                       "quantity": abs(qty), "price": px, "notional": abs(notional), "costs": c["total"], "reason": why})

    prev = sessions[n_train - 1]
    for i in range(n_train, len(sessions)):
        d = sessions[i]
        row = close.iloc[i]
        days = (d - prev).days
        short_val = sum(-q * last_close[sec] for pair, x in pos.items()
                        for sec, q in ((hist[pair]["a"], x["qa"]), (hist[pair]["b"], x["qb"])) if q < 0)
        if short_val:
            b = cost.borrow_cost(short_val, days)
            cash -= b
            st["borrow"] += b
        own = cash - short_val                    # short proceeds earn only the stated rebate (in borrow_cost)
        if own > 0 and cost.cash_rate_annual:
            it = own * cost.cash_rate_annual * days / 365.0
            cash += it
            st["cash_interest"] += it
        for sec in panel.securities:
            if np.isfinite(row[sec]):
                last_close[sec] = float(row[sec])
        # yesterday's signals fill at today's close: both legs or neither
        for pair in list(pending):
            od, r = pending[pair], hist[pair]
            pa, pb = row[r["a"]], row[r["b"]]
            if not (np.isfinite(pa) and np.isfinite(pb)):
                st["failed_fills"] += 1
                od["age"] += 1
                if od["age"] > p["max_wait"]:
                    st["expired_orders"] += 1
                    del pending[pair]
                continue
            cur = pos.pop(pair, None)
            if cur:
                order(r["a"], -cur["qa"], float(pa), d, pair, od["why"])
                order(r["b"], -cur["qb"], float(pb), d, pair, od["why"])
            if od["target"]:
                beta = r["beta"]
                if od["target"] == -1:           # spread cheap: long A (value N), short B (value beta N)
                    qa, qb = math.floor(budget / pa), -math.floor(beta * budget / pb)
                else:                            # spread rich: short A (value N / beta), long B (value N)
                    qa, qb = -math.floor(budget / beta / pa), math.floor(budget / pb)
                if qa and qb:
                    order(r["a"], qa, float(pa), d, pair, od["why"])
                    order(r["b"], qb, float(pb), d, pair, od["why"])
                    pos[pair] = {"qa": qa, "qb": qb, "since": i, "dir": od["target"]}
            del pending[pair]
        # today's signals, known at today's close, filled at the next session
        for pair, r in hist.items():
            if pair in pending:
                continue
            if withheld.iloc[i][r["a"]] or withheld.iloc[i][r["b"]]:
                st["signals_skipped_masked"] += 1
                continue
            z = zscore(pair, i)
            if z is None:
                continue
            cur = pos.get(pair)
            if cur is None:
                if abs(z) >= p["entry_z"] and abs(z) < p["stop_z"]:
                    pending[pair] = {"target": 1 if z > 0 else -1, "age": 0, "why": f"entry z={z:.2f}"}
            elif abs(z) >= p["stop_z"]:
                pending[pair] = {"target": 0, "age": 0, "why": f"stop z={z:.2f}"}
            elif (cur["dir"] == 1 and z <= p["exit_z"]) or (cur["dir"] == -1 and z >= -p["exit_z"]):
                pending[pair] = {"target": 0, "age": 0, "why": f"exit z={z:.2f}"}
            elif i - cur["since"] >= p["max_hold"]:
                pending[pair] = {"target": 0, "age": 0, "why": "max hold"}
        long_v = short_v = 0.0
        for pair, x in pos.items():
            r = hist[pair]
            for sec, q in ((r["a"], x["qa"]), (r["b"], x["qb"])):
                if not np.isfinite(row[sec]):
                    st["marks_at_last_close"] += 1
                if q > 0:
                    long_v += q * last_close[sec]
                else:
                    short_v += -q * last_close[sec]
        curve.append({"session": d.isoformat(), "equity": cash + long_v - short_v, "cash": cash, "long_value": long_v,
                      "short_liability": short_v, "open_pairs": len(pos)})
        prev = d
    tdf = pd.DataFrame(trades, columns=["session", "pair", "security", "side", "quantity", "price", "notional", "costs",
                                        "reason"])
    return tdf, pd.DataFrame(curve).set_index("session"), st


def stability(panel: ResearchPanel, sel: pd.DataFrame, n_train: int) -> pd.DataFrame:
    out = []
    test = slice(n_train, len(panel.sessions))
    for _, r in sel.iterrows():
        rec = {"pair": r["pair"], "train_beta": r["beta"], "train_pvalue": r["pvalue"], "train_half_life": r["half_life"]}
        why = _clean_window(panel, [r["a"], r["b"]], test)
        if why:
            rec["test_note"] = why
        else:
            f = fit_pair(np.log(panel.close[r["a"]].iloc[test].to_numpy(float)),
                         np.log(panel.close[r["b"]].iloc[test].to_numpy(float)), panel.sessions[test])
            rec.update(test_beta=f["beta"], test_pvalue=f["pvalue"], test_half_life=f["half_life"],
                       test_half_life_status=f["half_life_status"], test_phi=f["phi"],
                       beta_change=f["beta"] - r["beta"],
                       # a diagnostic flag, not a trade action: a hedge ratio that moved by more than a quarter of its
                       # training value means the test window is no longer the relationship the screen selected
                       beta_change_flag=abs(f["beta"] - r["beta"]) > 0.25 * abs(r["beta"]),
                       test_note="diagnostic re-estimate on the test window (not used)")
        out.append(rec)
    return pd.DataFrame(out)


@register(SPEC)
def run(panel: ResearchPanel, p: dict[str, Any], seed: int | None, cost: CostAssumptions) -> EngineResult:
    if cost.borrow_bps_annual is None:
        raise CostRefused("pairs trading needs a short leg: state a borrow_bps_annual assumption (hypothetical research; "
                          "no verified EGX borrowing exists)")
    if not p["exit_z"] < p["entry_z"] < p["stop_z"]:
        raise ValueError("thresholds must satisfy exit_z < entry_z < stop_z")
    if p["min_half_life"] >= p["max_half_life"]:
        raise ValueError("min_half_life must be below max_half_life")
    n = len(panel.sessions)
    n_train = int(n * p["train_fraction"])
    if n_train < 60 or n - n_train < 20:
        raise ValueError("need at least 60 training and 20 test sessions")
    scr = screen(panel, p, n_train)
    data_excluded = int(scr["reason"].str.contains("gap|withheld").sum()) if len(scr) else 0
    sel = scr[scr["selected"]] if len(scr) else scr
    tested = scr["pvalue"].notna() if "pvalue" in scr.columns else pd.Series(dtype=bool)
    best_p = float(scr.loc[tested, "pvalue"].min()) if tested.any() else None
    best_holm = float(scr.loc[tested, "pvalue_holm"].min()) if tested.any() else None
    base = {"pairs_tested": int(len(scr)) - data_excluded, "pairs_excluded_data": data_excluded,
            "pairs_selected": int(len(sel)), "train_first_session": panel.sessions[0].isoformat(),
            "train_last_session": panel.sessions[n_train - 1].isoformat(),
            "test_first_session": panel.sessions[n_train].isoformat(), "test_last_session": panel.sessions[-1].isoformat(),
            "multiple_testing": ("Engle–Granger p-values are screening scores: Holm-adjusted p over the tested family is "
                                 "reported and selection still uses the raw p (recorded, not silently changed)"),
            "pair_search_family": f"{int(tested.sum())} pairs tested",
            "best_pair_pvalue": best_p, "best_pair_pvalue_holm": best_holm,
            "pairs_holm_below_0_05": int((scr.loc[tested, "pvalue_holm"] < 0.05).sum()) if tested.any() else 0,
            "selected_half_life_interval_outside_band": int(sel["half_life_interval_leaves_band"].sum()) if len(sel) else 0,
            "status": "HYPOTHETICAL (shorts not executable)"}
    if sel.empty:
        return EngineResult({**base, "note": "no pair passed the training screen; nothing traded"}, {"pair_screen": scr})
    test = slice(n_train, n)
    masked = [r["pair"] for _, r in sel.iterrows()
              if panel.withheld[[r["a"], r["b"]]].iloc[test].to_numpy(dtype=bool).any()]
    if masked:
        raise PanelRefused(f"withheld return (a level break) in the test window of selected pair(s) {masked}: P&L across "
                           "it cannot be booked; use a panel without masks there")
    tdf, cdf, st = simulate(panel, sel, p, cost, n_train)
    per_pair = (tdf.groupby("pair").agg(orders=("security", "count"), costs=("costs", "sum")).reset_index()
                if len(tdf) else pd.DataFrame(columns=["pair", "orders", "costs"]))
    summary = {**base, "selected": ", ".join(sel["pair"]), "n_orders": int(len(tdf)),
               "failed_fills": st["failed_fills"], "expired_orders": st["expired_orders"], "fees_total": st["fees"],
               "spread_slippage_total": st["spread_slippage"], "borrow_total": st["borrow"],
               "cash_interest_total": st["cash_interest"], "marks_at_last_close": st["marks_at_last_close"],
               "signals_skipped_masked": st["signals_skipped_masked"],
               **{f"oos_{k}": v for k, v in perf(cdf["equity"]).items()}, "final_equity": float(cdf["equity"].iloc[-1])}
    return EngineResult(summary, {"pair_screen": scr, "equity_curve": cdf, "trades": tdf, "per_pair": per_pair,
                                  "stability": stability(panel, sel, n_train)})


__all__ = ["SPEC", "run", "fit_pair", "half_life", "ar1_diag", "screen", "simulate", "stability"]
