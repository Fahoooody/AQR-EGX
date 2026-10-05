"""EGX baseline feature adv_20 written against Vibe-Trading operators (experiment; mirrors egxlab baseline_v1)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from src.factors.base import ts_mean

__alpha_meta__ = {
    'id': 'egx_adv_20',
    'theme': ['liquidity'],
    'formula_latex': r'mean_20(amount)',
    'columns_required': ['amount'],
    'universe': ['equity_eg'],
    'frequency': ['1d'],
    'decay_horizon': 20,
    'min_warmup_bars': 20,
    'notes': 'EGX baseline_v1 mirror; DEMO/FIXTURE data only.',
}


def compute(panel: dict[str, pd.DataFrame]) -> pd.DataFrame:
    return ts_mean(panel['amount'], 20)
