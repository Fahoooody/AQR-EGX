"""Forecasting: transparent baselines (labelled controls) producing ForecastDistribution records."""
from egxlab.forecast.baselines import drift_vol, empirical, no_change, supported_levels

__all__ = ["no_change", "empirical", "drift_vol", "supported_levels"]
