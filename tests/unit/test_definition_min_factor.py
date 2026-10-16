"""The optional ``min_factor`` floor of the shared execution definition (time-series momentum / trend filter): absent,
every definition body, id and ranking is exactly as before; present, only securities whose factor is ABOVE the floor
are eligible, and an unfilled slot stays in cash (targets are still equity / top_k each)."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

import pandas as pd
import pytest

from egxlab.execution import definition as DEF
from egxlab.features.spec import field, op
from egxlab.research.runner import DEFAULT_PARAMS, _check_params

EXPR = op("ts_log_return", field("close"), window=20)
EXEC = {"knowledge": "recorded", "allow_rule_origins": ["REAL"], "required_cost_rules": [], "cost_profile": "owner-flat-egp2",
        "broker": None, "broker_plan": None}


def _inputs(fac: dict[str, float]) -> DEF.DecisionInputs:
    s = pd.Series(fac, dtype=float)
    ones = pd.Series(1.0, index=s.index)
    return DEF.DecisionInputs(date(2026, 1, 4), s, ones * 1e9, ones * 1000, ones * 10, frozenset(s.index))


def test_a_body_without_the_floor_is_byte_for_byte_the_old_body():
    body = DEF.definition(EXPR, DEFAULT_PARAMS, EXEC, "REAL")
    old = {"version": DEF.DEFINITION_VERSION, "expr": EXPR, "params": {k: DEFAULT_PARAMS.get(k) for k in DEF.PARAM_KEYS},
           "execution": {k: EXEC.get(k) for k in DEF.EXECUTION_KEYS}, "origin": "REAL", "universe": DEF.UNIVERSE_RULE,
           "sizing": DEF.SIZING_RULE, "order_lifetime": DEF.LIFETIME_RULE}
    assert body == old and "min_factor" not in body["params"]
    assert DEF.definition_id(body) == DEF.definition_id(old)
    assert "min_factor" not in DEF.definition(EXPR, {**DEFAULT_PARAMS, "min_factor": None}, EXEC, "REAL")["params"]


def test_the_floor_is_part_of_the_identity_when_set():
    a = DEF.definition(EXPR, {**DEFAULT_PARAMS, "min_factor": 0.0}, EXEC, "REAL")
    assert a["params"]["min_factor"] == 0.0
    assert DEF.definition_id(a) != DEF.definition_id(DEF.definition(EXPR, DEFAULT_PARAMS, EXEC, "REAL"))


def test_rank_without_a_floor_is_unchanged_and_with_one_keeps_only_factors_above_it():
    x = _inputs({"A": 0.3, "B": -0.1, "C": 0.0, "D": 0.1})
    p = {**DEFAULT_PARAMS, "top_k": 3}
    assert DEF.rank(x, p) == ["A", "D", "C"]
    assert DEF.rank(x, {**p, "min_factor": 0.0}) == ["A", "D"]          # strictly above: 0.0 is not a positive trend
    assert DEF.rank(x, {**p, "min_factor": 1.0}) == []


def test_unfilled_slots_stay_in_cash():
    orders = DEF.target_orders({}, ["A"], Decimal("1000"), {"A": 10.0}, {**DEFAULT_PARAMS, "top_k": 4, "cash_buffer": 0.0},
                               date(2026, 1, 4))
    assert len(orders) == 1 and orders[0].target_value == Decimal("250.00")


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), "0", True])
def test_a_malformed_floor_is_refused(bad):
    with pytest.raises(ValueError, match="min_factor"):
        _check_params({**DEFAULT_PARAMS, "min_factor": bad})


# ------------------------------------------------- review of ac3f16f (F1, F2, F11): the floor is part of every identity
def test_the_floor_is_part_of_the_walk_forward_strategy_identity(tmp_path):
    from egxlab.db.store import Store
    from egxlab.research import strategy_binding as SB
    from tests import evidence_helpers as EH

    s = Store.open(tmp_path / "h" / "egx.sqlite")
    try:
        h = EH.hypothesis()
        plain = SB.derive(EH.selection_trial(s, h, variants=[{}], selected=[0, 0, 0]))
        floored = SB.derive(EH.selection_trial(s, h, variants=[{"min_factor": 0.0}], selected=[0, 0, 0]))
    finally:
        s.close()
    assert floored["body"]["params"]["min_factor"] == 0.0 and "min_factor" not in plain["body"]["params"]
    assert floored["identity"] != plain["identity"]


def test_projection_matches_the_definition_and_normalises_the_floor():
    p = {**DEFAULT_PARAMS, "min_factor": 0}
    assert DEF.param_projection(p) == DEF.definition(EXPR, p, EXEC, "REAL")["params"]
    assert DEF.param_projection(p)["min_factor"] == 0.0 and isinstance(DEF.param_projection(p)["min_factor"], float)
    a = DEF.definition(EXPR, {**DEFAULT_PARAMS, "min_factor": 0}, EXEC, "REAL")
    b = DEF.definition(EXPR, {**DEFAULT_PARAMS, "min_factor": 0.0}, EXEC, "REAL")
    assert DEF.definition_id(a) == DEF.definition_id(b)
    assert DEF.param_projection(DEFAULT_PARAMS) == {k: DEFAULT_PARAMS.get(k) for k in DEF.PARAM_KEYS}
