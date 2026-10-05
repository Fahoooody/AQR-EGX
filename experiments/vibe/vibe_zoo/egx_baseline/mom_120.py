"""EGX baseline feature mom_120 written against Vibe-Trading operators (experiment; mirrors egxlab baseline_v1)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from src.factors.base import safe_div

__alpha_meta__ = {
    'id': 'egx_mom_120',
    'theme': ['momentum'],
    'formula_latex': r'log(c_t/c_{t-120})',
    'columns_required': ['close'],
    'universe': ['equity_eg'],
    'frequency': ['1d'],
    'decay_horizon': 120,
    'min_warmup_bars': 120,
    'notes': 'EGX baseline_v1 mirror; DEMO/FIXTURE data only.',
}


def compute(panel: dict[str, pd.DataFrame]) -> pd.DataFrame:
    close = panel['close']
    return np.log(safe_div(close, close.shift(120)))
