"""Restricted declarative factor specification (no arbitrary code).

An expression is a JSON tree built from three node shapes only::

    {"field": "close"}                                   # a bar field
    {"const": 5}                                         # a finite number
    {"op": "ts_mean", "args": [<node>], "window": 20}    # a whitelisted operator

``Hypothesis.formula`` carries ``{"expr": <node>}`` (see :func:`expr_from_formula`).
Nothing here is ever ``eval``-ed; unknown operators, fields, keys or out-of-range windows
raise :class:`SpecError` before any data is touched.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

FIELDS: tuple[str, ...] = ("open", "high", "low", "close", "volume", "value_traded")
MAX_WINDOW = 260
MAX_DEPTH = 8
MAX_NODES = 64
MAX_LOOKBACK = 520


class SpecError(ValueError):
    """The factor specification is not valid under the restricted interface."""


@dataclass(frozen=True)
class OpDef:
    name: str
    arity: int
    kind: str            # "elem" | "ts" | "cs"
    min_window: int = 0  # ts only
    lag: int = 0         # extra rows of history beyond the arguments: 0 = window-1, 1 = window (shift-based)
    doc: str = ""

    def extra_lookback(self, window: int | None) -> int:
        if self.kind != "ts":
            return 0
        assert window is not None
        return window - (1 - self.lag)


_OPS = [
    # element-wise
    OpDef("log", 1, "elem", doc="natural log; NaN where x <= 0"),
    OpDef("abs", 1, "elem"),
    OpDef("neg", 1, "elem"),
    OpDef("add", 2, "elem"), OpDef("sub", 2, "elem"), OpDef("mul", 2, "elem"),
    OpDef("div", 2, "elem", doc="NaN where the denominator is 0"),
    # time series (window = number of sessions of the panel, never calendar days)
    OpDef("ts_mean", 1, "ts", 1), OpDef("ts_sum", 1, "ts", 1),
    OpDef("ts_std", 1, "ts", 2, doc="sample std, ddof=1"),
    OpDef("ts_max", 1, "ts", 1), OpDef("ts_min", 1, "ts", 1),
    OpDef("ts_rank", 1, "ts", 1, doc="percentile rank of the last value inside the window"),
    OpDef("ts_corr", 2, "ts", 2),
    OpDef("ts_delta", 1, "ts", 1, lag=1, doc="x - x[t-window]"),
    OpDef("ts_lag", 1, "ts", 1, lag=1, doc="x[t-window]"),
    OpDef("ts_return", 1, "ts", 1, lag=1, doc="x/x[t-window] - 1"),
    OpDef("ts_log_return", 1, "ts", 1, lag=1, doc="log(x/x[t-window])"),
    OpDef("ts_max_drawdown", 1, "ts", 2, doc="min over the window of x / running-max(x) - 1 (<= 0)"),
    OpDef("ts_nan_ratio", 1, "ts", 1, doc="share of the window's sessions where x is missing"),
    OpDef("ts_zero_ratio", 1, "ts", 1, doc="share of the window's sessions where x == 0"),
    # cross-section (same session only)
    OpDef("cs_rank", 1, "cs", doc="percentile rank across securities within one session"),
    OpDef("cs_zscore", 1, "cs", doc="z-score across securities within one session (ddof=1)"),
]
OPS: dict[str, OpDef] = {o.name: o for o in _OPS}


def _is_int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def validate_expr(node: Any) -> None:
    """Raise :class:`SpecError` unless ``node`` is a valid expression returning a panel (not a scalar)."""
    count = [0]
    is_frame = _check(node, 1, count)
    if not is_frame:
        raise SpecError("expression must depend on at least one field (a constant is not a factor)")
    if lookback(node) > MAX_LOOKBACK:
        raise SpecError(f"total lookback {lookback(node)} exceeds {MAX_LOOKBACK} sessions")


def _check(node: Any, depth: int, count: list[int]) -> bool:
    """Validate recursively; returns True if the node evaluates to a panel, False for a scalar."""
    count[0] += 1
    if count[0] > MAX_NODES:
        raise SpecError(f"expression has more than {MAX_NODES} nodes")
    if depth > MAX_DEPTH:
        raise SpecError(f"expression deeper than {MAX_DEPTH}")
    if not isinstance(node, dict):
        raise SpecError(f"node must be an object, got {type(node).__name__}")
    keys = set(node)
    if keys == {"field"}:
        if node["field"] not in FIELDS:
            raise SpecError(f"unknown field {node['field']!r}; allowed: {', '.join(FIELDS)}")
        return True
    if keys == {"const"}:
        c = node["const"]
        if isinstance(c, bool) or not isinstance(c, (int, float)) or not math.isfinite(c):
            raise SpecError(f"const must be a finite number, got {c!r}")
        return False
    if "op" not in keys:
        raise SpecError(f"node must have exactly one of field/const/op: keys={sorted(keys)}")
    name = node["op"]
    if not isinstance(name, str) or name not in OPS:
        raise SpecError(f"unknown operator {name!r}")
    d = OPS[name]
    allowed = {"op", "args"} | ({"window"} if d.kind == "ts" else set())
    if keys - allowed:
        raise SpecError(f"{name}: unexpected keys {sorted(keys - allowed)}")
    args = node.get("args")
    if not isinstance(args, list) or len(args) != d.arity:
        raise SpecError(f"{name} takes exactly {d.arity} argument(s)")
    if d.kind == "ts":
        w = node.get("window")
        if not _is_int(w):
            raise SpecError(f"{name}: window must be an integer")
        if not d.min_window <= w <= MAX_WINDOW:
            raise SpecError(f"{name}: window {w} outside [{d.min_window}, {MAX_WINDOW}]")
    frames = [_check(a, depth + 1, count) for a in args]
    if d.kind in ("ts", "cs") and not all(frames):
        raise SpecError(f"{name}: arguments must be panels, not constants")
    return any(frames)


def lookback(node: dict) -> int:
    """Rows of history before the as-of row that the expression reads (0 = the as-of row only)."""
    if "op" not in node:
        return 0
    d = OPS[node["op"]]
    inner = max((lookback(a) for a in node["args"]), default=0)
    return inner + d.extra_lookback(node.get("window"))


def uses_cross_section(node: dict) -> bool:
    if "op" not in node:
        return False
    return OPS[node["op"]].kind == "cs" or any(uses_cross_section(a) for a in node["args"])


def expr_from_formula(formula: dict[str, Any]) -> dict:
    """Extract and validate the expression carried by ``Hypothesis.formula`` (``{"expr": node}``)."""
    if not isinstance(formula, dict) or set(formula) - {"expr", "notes"} or "expr" not in formula:
        raise SpecError("formula must be {'expr': <node>} (optionally with 'notes')")
    validate_expr(formula["expr"])
    return formula["expr"]


# ----------------------------------------------------------------------- builders
def field(name: str) -> dict:
    return {"field": name}


def const(v: float) -> dict:
    return {"const": v}


def op(name: str, *args: dict, window: int | None = None) -> dict:
    node: dict[str, Any] = {"op": name, "args": list(args)}
    if window is not None:
        node["window"] = window
    return node
