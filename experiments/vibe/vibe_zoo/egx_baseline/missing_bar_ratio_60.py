"""EGX baseline feature missing_bar_ratio_60 written against Vibe-Trading operators (experiment; mirrors egxlab baseline_v1)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from src.factors.base import ts_mean

__alpha_meta__ = {
    'id': 'egx_missing_bar_ratio_60',
    'theme': ['liquidity'],
    'formula_latex': r'share of missing closes',
    'columns_required': ['close'],
    'universe': ['equity_eg'],
    'frequency': ['1d'],
    'decay_horizon': 60,
    'min_warmup_bars': 60,
    'notes': 'EGX baseline_v1 mirror; DEMO/FIXTURE data only.',
}


def compute(panel: dict[str, pd.DataFrame]) -> pd.DataFrame:
    return panel['close'].isna().astype(float).rolling(60, min_periods=60).mean()
