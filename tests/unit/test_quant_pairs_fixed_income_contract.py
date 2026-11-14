"""Contract alignment tests for `egxlab.quant.pairs` and `egxlab.quant.fixed_income`."""
from __future__ import annotations

from datetime import date

import pytest

from egxlab.quant import fixed_income as F
from egxlab.quant import pairs as PR


def _bond() -> F.Bond:
    return F.Bond(
        face=100.0,
        coupon_rate=0.08,
        frequency=2,
        issue=date(2026, 4, 15),
        maturity=date(2031, 4, 15),
        valuation=date(2026, 10, 15),
    )


def test_pairs_spec_exit_and_max_hold_help_match_signal_and_fill_timing():
    params = {p.name: p for p in PR.SPEC.params}
    exit_help = params["exit_z"].help.lower()
    assert "|z| <=" not in exit_help
    assert "signed crossing" in exit_help or ("z <= exit_z" in exit_help and "z >= -exit_z" in exit_help)

    hold_help = params["max_hold"].help.lower()
    assert "signal" in hold_help and "next" in hold_help

    doc = (PR.__doc__ or "").lower()
    lim = " ".join(PR.SPEC.limitations).lower()
    assert "signed crossing" in doc
    assert "max_hold" in lim and "next" in lim


def test_fixed_income_direct_yield_enforces_max_yield_and_grid_skips_overflow():
    b = _bond()
    with pytest.raises(ValueError, match="MAX_YIELD|outside|valid"):
        F.bond_metrics(b, yield_=F.MAX_YIELD + 0.5)
    with pytest.raises(ValueError, match="MAX_YIELD|outside|valid"):
        F.bond_cashflows(b, F.MAX_YIELD + 0.5)

    # Boundary y = 4.95 triggers +25bp step to 5.20 > MAX_YIELD; grid must stay within (-1.0, MAX_YIELD]
    grid = F.price_yield_grid(b, 4.95)
    assert len(grid) > 0
    assert (grid["yield"] <= F.MAX_YIELD + 1e-12).all()
    assert (grid["yield"] > -1.0).all()

    # Boundary yield_ == MAX_YIELD stays allowed
    m = F.bond_metrics(b, yield_=F.MAX_YIELD)
    assert m["yield"] == pytest.approx(F.MAX_YIELD)


def test_fixed_income_doc_and_spec_cover_settlement_and_curve_flat_prefix():
    doc = (F.__doc__ or "").lower()
    assert "settlement_days" in doc and "assumption" in doc
    assert "flat before the first node" in doc
    params = {p.name: p for p in F.SPEC.params}
    assert "flat" in params["curve_zero_rates"].help.lower()
