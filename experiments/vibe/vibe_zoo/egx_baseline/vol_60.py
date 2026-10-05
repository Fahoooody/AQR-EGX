"""EGX baseline feature vol_60 written against Vibe-Trading operators (experiment; mirrors egxlab baseline_v1)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from src.factors.base import safe_div, ts_std

__alpha_meta__ = {
    'id': 'egx_vol_60',
    'theme': ['volatility'],
    'formula_latex': r'std_60(log r)',
    'columns_required': ['close'],
    'universe': ['equity_eg'],
    'frequency': ['1d'],
    'decay_horizon': 61,
    'min_warmup_bars': 61,
    'notes': 'EGX baseline_v1 mirror; DEMO/FIXTURE data only.',
}


def compute(panel: dict[str, pd.DataFrame]) -> pd.DataFrame:
    close = panel['close']
    return ts_std(np.log(safe_div(close, close.shift(1))), 60)
