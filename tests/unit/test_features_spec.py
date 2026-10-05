"""Spec validation for the restricted factor interface (no arbitrary code, bounded windows)."""
import pytest

from egxlab.features import (FIELDS, OPS, SpecError, baseline_feature_set, const, evaluate, expr_from_formula,
                             field, lookback, op, validate_expr)


def test_valid_expression_and_lookback():
    e = op("ts_log_return", op("ts_lag", field("close"), window=5), window=115)
    validate_expr(e)
    assert lookback(e) == 120
    assert lookback(op("ts_std", op("ts_log_return", field("close"), window=1), window=20)) == 20
    assert lookback(op("ts_mean", field("volume"), window=20)) == 19


@pytest.mark.parametrize("bad, msg", [
    (op("os_system", field("close")), "unknown operator"),
    ({"op": "__import__", "args": [field("close")]}, "unknown operator"),
    ({"field": "vwap"}, "unknown field"),
    ({"field": "close", "extra": 1}, "exactly one of"),
    (op("ts_mean", field("close"), window=0), "window"),
    (op("ts_mean", field("close"), window=10_000), "window"),
    (op("ts_std", field("close"), window=1), "window"),
    (op("ts_mean", field("close"), window=True), "integer"),
    (op("ts_mean", field("close"), window=2.5), "integer"),
    ({"op": "ts_mean", "args": [field("close")]}, "integer"),
    ({"op": "add", "args": [field("close"), field("open")], "window": 3}, "unexpected keys"),
    ({"op": "add", "args": [field("close")]}, "exactly 2"),
    (op("cs_rank", const(3)), "panels"),
    (const(3), "at least one field"),
    (op("add", const(1), const(2)), "at least one field"),
    ({"const": float("inf")}, "finite"),
    ({"const": True}, "finite"),
    ("close", "object"),
    ({"op": "ts_mean", "args": [{"field": "close"}], "window": 20, "code": "1+1"}, "unexpected keys"),
])
def test_rejects(bad, msg):
    with pytest.raises(SpecError, match=msg):
        validate_expr(bad)


def test_rejects_too_deep_and_too_large_lookback():
    e = field("close")
    for _ in range(9):
        e = op("abs", e)
    with pytest.raises(SpecError, match="deeper"):
        validate_expr(e)
    big = field("close")
    for _ in range(3):
        big = op("ts_mean", big, window=200)
    with pytest.raises(SpecError, match="lookback"):
        validate_expr(big)


def test_evaluate_validates_before_touching_data():
    with pytest.raises(SpecError):
        evaluate({"op": "exec", "args": []}, {})


def test_formula_wrapper_and_whitelist_has_no_code_operators():
    e = op("cs_rank", op("ts_mean", field("close"), window=5))
    assert expr_from_formula({"expr": e}) == e
    for bad in ({}, {"expr": e, "code": "x"}, {"expression": e}):
        with pytest.raises(SpecError):
            expr_from_formula(bad)
    assert set(FIELDS) == {"open", "high", "low", "close", "volume", "value_traded"}
    assert not any(n in OPS for n in ("eval", "exec", "apply", "lambda", "shift", "ts_lead", "ref"))


def test_baseline_set_is_valid_and_complete():
    fs = baseline_feature_set()
    assert set(fs.features) == {"mom_20", "mom_60", "mom_120", "mom_120_skip5", "rev_5", "vol_20", "vol_60",
                                "adv_20", "maxdd_60", "missing_bar_ratio_60", "zero_volume_ratio_20"}
    assert fs.max_lookback == 120 and not fs.uses_cross_section
    assert fs.spec_hash == baseline_feature_set().spec_hash
