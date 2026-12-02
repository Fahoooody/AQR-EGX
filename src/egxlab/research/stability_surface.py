"""Parameter stability surfaces with vectorbt: the FAST FIRST TIER of the two-tier simulator.

vectorbt fills at the signal bar's close with a proportional fee and knows nothing of EGX daily price limits, T+2
settlement, tick size or participation caps. A surface that looks stable here still has to survive the second tier,
the event-driven ``execution.replay`` with ``execution.egx_rules`` (OWNER_SUPPLIED rules). This module only answers
"is the result a plateau or a cherry-picked spike across the grid?". Research-venv only: ``import vectorbt`` is lazy.
"""
from __future__ import annotations

import itertools
import sys
from typing import Callable, Mapping, Sequence

import numpy as np
import pandas as pd

PLATEAU_TOLERANCE = 0.20


def _vbt():
    try:
        import vectorbt as vbt
    except ValueError:
        # vectorbt 1.0.0 builds a plotly theme with the removed 'scattermapbox' key at import (plotly 7). The theme is
        # cosmetic: blank the template, retry. No numeric path is touched.
        import plotly.graph_objects as go
        for m in [m for m in sys.modules if m.split(".")[0] == "vectorbt"]:
            del sys.modules[m]
        base = go.layout.Template
        go.layout.Template = type("Template", (base,), {"__init__": lambda self, arg=None, **kw: base.__init__(self)})
        try:
            import vectorbt as vbt
        finally:
            go.layout.Template = base
    return vbt


def plateau_score(surface: pd.DataFrame, grid: Mapping[str, Sequence]) -> float:
    """Share of the best point's grid neighbours (+-1 step on any axis, Chebyshev) whose Sharpe is within 20% of it."""
    sharpe = surface["sharpe"]
    best = sharpe.idxmax()
    top = sharpe.loc[best]
    if not np.isfinite(top) or top <= 0:
        return 0.0
    pos = [list(grid[k]).index(v) for k, v in zip(grid, best)]
    near = [tuple(grid[k][p + d] for k, p, d in zip(grid, pos, step))
            for step in itertools.product((-1, 0, 1), repeat=len(pos))
            if any(step) and all(0 <= p + d < len(grid[k]) for k, p, d in zip(grid, pos, step))]
    if not near:
        return 0.0
    return float(np.mean([sharpe.loc[n] >= (1 - PLATEAU_TOLERANCE) * top for n in near]))


def parameter_surface(close: pd.DataFrame, signal_fn: Callable[..., tuple[pd.DataFrame, pd.DataFrame]],
                      grid: Mapping[str, Sequence], *, fees_bps: float, init_cash: float) -> tuple[pd.DataFrame, float]:
    """Run ``signal_fn(close, **params) -> (entries, exits)`` (boolean, close-shaped) over the full grid in one
    ``Portfolio.from_signals`` call. Returns (DataFrame indexed by the grid with total_return, sharpe, max_drawdown,
    trades, each the mean over assets; plateau score)."""
    vbt = _vbt()
    keys = list(grid)
    combos = list(itertools.product(*(grid[k] for k in keys)))
    ent, ext = [], []
    for combo in combos:
        e, x = signal_fn(close, **dict(zip(keys, combo)))
        ent.append(e)
        ext.append(x)
    cols = pd.MultiIndex.from_tuples([(i, a) for i in range(len(combos)) for a in close.columns], names=["combo", "asset"])

    def stack(frames):
        return pd.DataFrame(np.column_stack([f.values for f in frames]), index=close.index, columns=cols).astype(bool)

    wide_close = pd.DataFrame(np.tile(close.values, len(combos)), index=close.index, columns=cols)
    pf = vbt.Portfolio.from_signals(wide_close, entries=stack(ent), exits=stack(ext), fees=fees_bps / 1e4,
                                    init_cash=init_cash, freq="1D")
    stats = pd.DataFrame({"total_return": pf.total_return(), "sharpe": pf.sharpe_ratio(),
                          "max_drawdown": pf.max_drawdown(), "trades": pf.trades.count()})
    out = stats.groupby(level="combo").mean()
    out.index = pd.MultiIndex.from_tuples(combos, names=keys)
    return out, plateau_score(out, grid)


__all__ = ["parameter_surface", "plateau_score"]
