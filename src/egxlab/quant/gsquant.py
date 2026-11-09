"""GS Quant provider (T-055): Goldman Sachs' open-source gs-quant timeseries analytics on the admitted panel.

Optional package (extra ``gsquant``, pinned to the public release 2.2.5, Apache-2.0). Without it the engine stays
declared and visibly unavailable; the rest of the lab is unaffected. Only the offline, credential-free functions of
``gs_quant.timeseries`` are called, directly and with their own conventions preserved:

* ``returns(close, obs=1, type=...)``: close-to-close returns; the panel's withheld mask is applied on top, so a masked
  or missing session never becomes a usable return (the AQR admission contract, panel.returns()).
* ``volatility(r, w, returns_type=None, annualization_factor=252)``: realized volatility, sample std (N-1), annualized
  and in PERCENT (GS convention). The factor is passed explicitly because EGX holiday gaps make GS's spacing
  auto-detection raise.
* ``max_drawdown(close)``: rolling peak-to-trough drawdown as a NEGATIVE ratio (GS convention), full series, on the
  RAW close path: withheld sessions stay in the price path, so a split or spike can dominate it (disclosed in the
  saved limitations and the provider artifact).
* ``mean`` / ``std`` / ``zscores`` of the masked returns over the rolling window.

GS rolling windows compute from the observations present in the window (their min_periods=0) and drop the ramp-up;
masked/missing returns are excluded, never filled. Provider and installed package version are recorded in the summary,
a ``provider`` artifact and the workbench's ``implementation()`` library versions. No GS session, no network, no
transaction costs (AQR's cost and market-rule contracts are unchanged), no ``gs_quant.backtests`` (upstream issue #375).
"""
from __future__ import annotations

from typing import Any

import pandas as pd

from egxlab.quant.panel import ResearchPanel
from egxlab.quant.workbench import EngineResult, EngineSpec, MethodRefused, ParamSpec, register

try:
    import gs_quant
    from gs_quant.timeseries import Returns, max_drawdown, mean, returns, std, volatility, zscores
except ImportError as e:
    raise ImportError("the GS Quant provider needs the optional package 'gs-quant==2.2.5' "
                      "(install with: uv sync --extra gsquant)") from e

VERSION = "gsquant-provider/1"
PINNED_RELEASE = "2.2.5"
ANNUALIZATION_FACTOR = 252                     # daily sessions; explicit because EGX holiday gaps defeat auto-detection

SPEC = EngineSpec(
    name="gsquant", version=VERSION, title="GS Quant (Goldman Sachs open-source analytics)",
    summary="Returns, realized volatility, max drawdown and rolling mean/std/z-score computed by Goldman Sachs' "
            "gs-quant functions directly on the admitted panel, in GS conventions (volatility: annualized percent; "
            "drawdown: negative ratio). Optional offline package; no credentials, no network.",
    panel_kinds=("synthetic", "demo", "staged"),
    params=(
        ParamSpec("window", "int", 21, "rolling window in sessions (realized volatility and rolling statistics)", 2, 500),
        ParamSpec("returns_type", "choice", "simple", "GS returns type for the close-to-close returns",
                  choices=("simple", "logarithmic")),
    ),
    uses_costs=False, min_assets=1,
    limitations=(
        "GS conventions preserved: realized volatility is annualized percent (sample std x sqrt(252) x 100); max "
        "drawdown is a negative ratio; rolling windows compute from the observations present in the window (GS "
        "min_periods=0) after the ramp-up is dropped. Masked or missing returns are excluded, never filled.",
        "max_drawdown is computed by GS on the RAW close path, including sessions whose returns are withheld "
        "(corporate actions, extreme moves): a split or spike in the raw closes can dominate the reported drawdown. "
        "Returns, volatility and rolling statistics use only unmasked returns; a missing-close session carries the "
        "window's worst drawdown (GS rolling min skips NaN), not an observation of that session.",
        "Wiring, conventions and provenance are verified; Goldman's formulas are not re-derived or benchmarked.",
        "No transaction costs, fees or borrow are applied: AQR's cost assumptions and MarketRuleVersion contracts "
        "are unchanged (Engine Settings work is separate).",
        "Authenticated GS services and the gs_quant.backtests path (upstream issue #375) are not used.",
    ),
    capability={"backend_complete": "YES", "gui_complete": "YES (quant workbench, generic catalogue)",
                "synthetic_verified": "YES (wiring, conventions, provenance; formulas not re-derived)",
                "restricted_historical_tested": "PARTIAL (staged admission exercised on test fixtures only)",
                "production_data_eligible": "NO", "investment_validated": "NO"},
    family="gsquant",
    purpose="What do GS Quant's offline analytics report for the admitted panel, in Goldman's own conventions?",
    inputs=("panel close prices (the panel's price basis, per session)", "withheld-return mask"),
    timing="close-to-close on adjacent panel sessions; no look-ahead; staged histories are historical downloads, "
           "not point-in-time",
    evidence="SYNTHETIC_ONLY",
)


@register(SPEC)
def run(panel: ResearchPanel, p: dict[str, Any], seed: int | None, cost: Any) -> EngineResult:
    w = p["window"]
    sessions = panel.close.index
    if w >= len(sessions):
        raise MethodRefused(f"window {w} must be shorter than the panel's {len(sessions)} sessions")
    rtype = Returns.SIMPLE if p["returns_type"] == "simple" else Returns.LOGARITHMIC
    rets: dict[str, pd.Series] = {}
    vols: dict[str, pd.Series] = {}
    draws: dict[str, pd.Series] = {}
    rmeans: dict[str, pd.Series] = {}
    rstds: dict[str, pd.Series] = {}
    rzs: dict[str, pd.Series] = {}
    for sec in panel.securities:
        close = panel.close[sec].astype(float)
        r = returns(close, obs=1, type=rtype).mask(panel.withheld[sec].astype(bool))
        rets[sec] = r
        vols[sec] = volatility(r, w=w, returns_type=None, annualization_factor=ANNUALIZATION_FACTOR).reindex(sessions)
        draws[sec] = max_drawdown(close).reindex(sessions)
        rmeans[sec] = mean(r, w=w).reindex(sessions)
        rstds[sec] = std(r, w=w).reindex(sessions)
        rzs[sec] = zscores(r, w=w).reindex(sessions)

    def last(s: pd.Series) -> float | None:
        v = s.dropna()
        return float(v.iloc[-1]) if len(v) else None

    rows = [{"security": sec, "usable_returns": int(rets[sec].notna().sum()),
             "realized_vol_ann_pct": last(vols[sec]),
             "max_drawdown": float(draws[sec].min()) if draws[sec].notna().any() else None,
             "rolling_mean": last(rmeans[sec]), "rolling_std": last(rstds[sec]), "rolling_zscore": last(rzs[sec])}
            for sec in panel.securities]
    if all(row["realized_vol_ann_pct"] is None for row in rows):
        raise MethodRefused(f"no security has a usable realized volatility for window {w}: too few unmasked returns")
    per_security = pd.DataFrame(rows).set_index("security")
    summary = {"provider": "GS Quant", "gs_quant_version": gs_quant.__version__,
               "securities": len(panel.securities), "sessions": len(sessions), "window": w,
               "returns_type": p["returns_type"],
               "usable_returns": int(sum(row["usable_returns"] for row in rows)),
               "units": "volatility: annualized percent; drawdown: negative ratio; returns/mean/std: ratio"}
    provider = {"provider": "GS Quant", "package": "gs-quant", "package_version": gs_quant.__version__,
                "pinned_release": PINNED_RELEASE, "version_matches_pin": gs_quant.__version__ == PINNED_RELEASE,
                "annualization_factor": ANNUALIZATION_FACTOR, "gs_session_required": False,
                "functions": {"returns": "gs_quant.timeseries.returns",
                              "realized_volatility": "gs_quant.timeseries.volatility",
                              "max_drawdown": "gs_quant.timeseries.max_drawdown",
                              "rolling_mean": "gs_quant.timeseries.mean", "rolling_std": "gs_quant.timeseries.std",
                              "rolling_zscore": "gs_quant.timeseries.zscores"},
                "conventions": {"volatility": "sample std (N-1) x sqrt(annualization_factor) x 100, percent",
                                "max_drawdown": "rolling peak-to-trough, negative ratio",
                                "max_drawdown_input": "RAW closes, unmasked: withheld sessions (splits, extreme "
                                                      "moves) stay in the price path and can dominate the drawdown",
                                "missing_close_sessions": "the rolling drawdown carries the window's worst value "
                                                          "across a missing-close session (GS min skips NaN)",
                                "rolling_windows": "GS Window(w, w): ramp-up dropped; min_periods=0 within the window",
                                "withheld_returns": "masked to NaN after GS returns(); never filled"}}
    limitations = []
    if gs_quant.__version__ != PINNED_RELEASE:
        limitations.append(f"installed gs-quant {gs_quant.__version__} differs from the pinned release "
                           f"{PINNED_RELEASE}; conventions may differ")
    return EngineResult(summary, {"returns": pd.DataFrame(rets), "realized_vol_ann_pct": pd.DataFrame(vols),
                                  "max_drawdown": pd.DataFrame(draws), "rolling_mean": pd.DataFrame(rmeans),
                                  "rolling_std": pd.DataFrame(rstds), "rolling_zscore": pd.DataFrame(rzs),
                                  "per_security": per_security, "provider": provider}, limitations)


__all__ = ["SPEC", "run", "VERSION", "PINNED_RELEASE", "ANNUALIZATION_FACTOR"]