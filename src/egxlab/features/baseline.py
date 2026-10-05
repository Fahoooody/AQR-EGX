"""Feature sets: a named, versioned bundle of validated expressions."""
from __future__ import annotations

from dataclasses import dataclass

from egxlab.contracts import content_hash
from egxlab.features.spec import field, lookback, op, uses_cross_section, validate_expr

BASELINE_NAME = "baseline_v1"
BASELINE_VERSION = "1.0.0"


@dataclass(frozen=True)
class FeatureSet:
    name: str
    version: str
    features: dict[str, dict]            # feature name -> expression tree

    def __post_init__(self) -> None:
        if not self.features:
            raise ValueError("feature set is empty")
        for k, e in self.features.items():
            try:
                validate_expr(e)
            except ValueError as exc:
                raise type(exc)(f"feature {k!r}: {exc}") from exc

    @property
    def spec_hash(self) -> str:
        return content_hash({"name": self.name, "version": self.version, "features": self.features})

    @property
    def max_lookback(self) -> int:
        return max(lookback(e) for e in self.features.values())

    @property
    def uses_cross_section(self) -> bool:
        return any(uses_cross_section(e) for e in self.features.values())


def baseline_feature_set() -> FeatureSet:
    """Transparent baseline features. All values are unitless/daily-session based; no annualisation.

    * mom_N            log(close_t / close_{t-N}), N in 20/60/120
    * mom_120_skip5    log(close_{t-5} / close_{t-120}) (skips the latest 5 sessions)
    * rev_5            -log(close_t / close_{t-5})
    * vol_N            sample std of 1-session log returns over N sessions (N = 20, 60)
    * adv_20           mean value_traded over 20 sessions (needs value_traded in every session)
    * maxdd_60         worst peak-to-trough drop of close inside the last 60 sessions (<= 0)
    * missing_bar_ratio_60   share of the last 60 panel sessions with no close
    * zero_volume_ratio_20   share of the last 20 panel sessions with volume == 0
    """
    close, volume = field("close"), field("volume")
    ret1 = op("ts_log_return", close, window=1)
    f = {
        "mom_20": op("ts_log_return", close, window=20),
        "mom_60": op("ts_log_return", close, window=60),
        "mom_120": op("ts_log_return", close, window=120),
        "mom_120_skip5": op("ts_log_return", op("ts_lag", close, window=5), window=115),
        "rev_5": op("neg", op("ts_log_return", close, window=5)),
        "vol_20": op("ts_std", ret1, window=20),
        "vol_60": op("ts_std", ret1, window=60),
        "adv_20": op("ts_mean", field("value_traded"), window=20),
        "maxdd_60": op("ts_max_drawdown", close, window=60),
        "missing_bar_ratio_60": op("ts_nan_ratio", close, window=60),
        "zero_volume_ratio_20": op("ts_zero_ratio", volume, window=20),
    }
    return FeatureSet(BASELINE_NAME, BASELINE_VERSION, f)
