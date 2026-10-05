"""EGX baseline feature zero_volume_ratio_20 written against Vibe-Trading operators (experiment; mirrors egxlab baseline_v1)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from src.factors.base import ts_mean

__alpha_meta__ = {
    'id': 'egx_zero_volume_ratio_20',
    'theme': ['liquidity'],
    'formula_latex': r'share of zero volume',
    'columns_required': ['volume'],
    'universe': ['equity_eg'],
    'frequency': ['1d'],
    'decay_horizon': 20,
    'min_warmup_bars': 20,
    'notes': 'EGX baseline_v1 mirror; DEMO/FIXTURE data only.',
}


def compute(panel: dict[str, pd.DataFrame]) -> pd.DataFrame:
    return (panel['volume'] == 0).astype(float).rolling(20, min_periods=20).mean()
