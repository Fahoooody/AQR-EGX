"""EGX baseline feature maxdd_60 written against Vibe-Trading operators (experiment; mirrors egxlab baseline_v1)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from src.factors.base import sliding_window_view

__alpha_meta__ = {
    'id': 'egx_maxdd_60',
    'theme': ['volatility'],
    'formula_latex': r'min_w(c/runmax-1)',
    'columns_required': ['close'],
    'universe': ['equity_eg'],
    'frequency': ['1d'],
    'decay_horizon': 60,
    'min_warmup_bars': 60,
    'notes': 'EGX baseline_v1 mirror; DEMO/FIXTURE data only.',
}


def compute(panel: dict[str, pd.DataFrame]) -> pd.DataFrame:
    # no upstream operator for in-window drawdown: local numpy
    close = panel['close']
    a = close.to_numpy(float)
    out = np.full(a.shape, np.nan)
    for t in range(59, a.shape[0]):
        w = a[t - 59:t + 1]
        dd = (w / np.maximum.accumulate(w, axis=0) - 1).min(axis=0)
        dd[np.isnan(w).any(axis=0)] = np.nan
        out[t] = dd
    return pd.DataFrame(out, index=close.index, columns=close.columns)
