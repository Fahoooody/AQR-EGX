"""Evaluator for validated expressions on a sessions x securities panel.

Rolling / cross-sectional primitives come from the vendored Vibe-Trading operators
(``third_party/vibe_trading/base.py``, MIT, see PROVENANCE.md); the remaining operators
are thin local equivalents. Policy for every operator: NaN propagates, a window that
contains a missing value is NaN (``min_periods == window``), nothing is forward-filled,
and +/-inf is converted to NaN.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import numpy as np
import pandas as pd

from egxlab.features.spec import OPS, SpecError, validate_expr


def _load_vendor() -> ModuleType:
    name = "egxlab_vendor_vibe_base"
    if name in sys.modules:
        return sys.modules[name]
    path = Path(__file__).resolve().parents[3] / "third_party" / "vibe_trading" / "base.py"
    if not path.exists():
        raise ImportError(f"vendored Vibe-Trading operators not found at {path}")
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    sys.modules[name] = mod  # dataclass(slots=True) in the vendored file needs this
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


V = _load_vendor()


def _clean(x):
    return x.replace([np.inf, -np.inf], np.nan) if isinstance(x, pd.DataFrame) else x


def _log(x: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame(np.log(x.where(x > 0).to_numpy(dtype=float)), index=x.index, columns=x.columns)


def _div(a, b):
    if not isinstance(b, pd.DataFrame):
        if b == 0:
            return a * np.nan
        return _clean(a / b)
    return _clean(a / b.where(b != 0))


def _ts_max_drawdown(x: pd.DataFrame, n: int) -> pd.DataFrame:
    arr = x.to_numpy(dtype=float)
    out = np.full(arr.shape, np.nan)
    for t in range(n - 1, arr.shape[0]):
        w = arr[t - n + 1: t + 1]
        run = np.maximum.accumulate(w, axis=0)
        with np.errstate(divide="ignore", invalid="ignore"):
            dd = (w / run - 1.0).min(axis=0)
        bad = np.isnan(w).any(axis=0) | (run <= 0).any(axis=0)
        dd[bad] = np.nan
        out[t] = dd
    return pd.DataFrame(out, index=x.index, columns=x.columns)


def _roll(x: pd.DataFrame, n: int):
    return x.rolling(window=n, min_periods=n)


def _ts_log_return(x: pd.DataFrame, n: int) -> pd.DataFrame:
    return _log(_div(x, x.shift(n)))


_TS = {
    "ts_mean": lambda x, n: V.ts_mean(x, n),
    "ts_std": lambda x, n: V.ts_std(x, n),
    "ts_max": lambda x, n: V.ts_max(x, n),
    "ts_min": lambda x, n: V.ts_min(x, n),
    "ts_rank": lambda x, n: V.ts_rank(x, n),
    "ts_delta": lambda x, n: V.delta(x, n),
    "ts_sum": lambda x, n: _roll(x, n).sum(),
    "ts_lag": lambda x, n: x.shift(n),
    "ts_return": lambda x, n: _div(x, x.shift(n)) - 1.0,
    "ts_log_return": _ts_log_return,
    "ts_max_drawdown": _ts_max_drawdown,
    "ts_nan_ratio": lambda x, n: _roll(x.isna().astype(float), n).mean(),
    "ts_zero_ratio": lambda x, n: _roll((x == 0).astype(float), n).mean(),
}
_ELEM = {
    "log": _log,
    "abs": lambda x: x.abs(),
    "neg": lambda x: -x,
    "add": lambda a, b: a + b,
    "sub": lambda a, b: a - b,
    "mul": lambda a, b: a * b,
    "div": _div,
}
_CS = {"cs_rank": V.rank, "cs_zscore": V.zscore}


def evaluate(node: dict, panels: dict[str, pd.DataFrame], *, _validated: bool = False) -> pd.DataFrame:
    """Evaluate ``node`` over ``panels`` (field -> sessions x securities DataFrame, shared index/columns)."""
    if not _validated:
        validate_expr(node)
    out = _ev(node, panels)
    return _clean(out)


def _ev(node: dict, panels: dict[str, pd.DataFrame]):
    if "field" in node:
        if node["field"] not in panels:
            raise SpecError(f"field {node['field']!r} not present in panel")
        return panels[node["field"]]
    if "const" in node:
        return float(node["const"])
    name = node["op"]
    d = OPS[name]
    args = [_ev(a, panels) for a in node["args"]]
    if d.kind == "elem":
        return _clean(_ELEM[name](*args))
    if d.kind == "cs":
        return _clean(_CS[name](*args))
    n = node["window"]
    if name == "ts_corr":
        return _clean(V.ts_corr(args[0], args[1], n))
    return _clean(_TS[name](args[0], n))
