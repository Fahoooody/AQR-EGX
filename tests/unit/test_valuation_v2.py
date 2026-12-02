"""Valuation lab v2 (T-146 B11): residual income, justified P/B, sensitivity grids, lakehouse suggestions."""
from datetime import date, datetime, timezone

import pytest

from egxlab.lakehouse.pit import NoFundamentals
from egxlab.quant import valuation as V
from egxlab.quant.workbench import MethodRefused, validate_params
from tests.unit.investor_lake import fundamentals, make_home, with_fundamentals

UTC = timezone.utc


def _vp(**kw):
    return validate_params(V.SPEC, kw)


def test_version_bumped_and_dcf_unchanged_by_the_grid_refactor():
    assert V.VERSION == "valuation-scenarios/2"
    res = V.run(None, _vp(base_cash_flow=100, growth=0.1, years=2, terminal_growth=0.02, discount_rate=0.12), None, None)
    g = res.artifacts["sensitivity_per_share"]
    assert g.shape == (7, 7) and g.index[3] == 0.12 and g.columns[3] == "g=0.0200"
    assert g.iloc[3, 3] == pytest.approx(res.summary["value_per_share"])


def test_residual_income_closed_form():
    b0, roe, payout, r, g = 100.0, 0.20, 0.5, 0.15, 0.03       # book grows 10% a year: 100, 110, 121
    expected = (b0 + (roe - r) * 100 / 1.15 + (roe - r) * 110 / 1.15 ** 2
                + (roe - r) * 121 / (r - g) / 1.15 ** 2)
    res = V.run(None, _vp(method="residual_income", book_value=b0, roe=roe, payout=payout, years=2,
                          terminal_growth=g, discount_rate=r, shares=10), None, None)
    assert res.summary["equity_value"] == pytest.approx(expected)
    assert res.summary["value_per_share"] == pytest.approx(expected / 10)
    assert res.artifacts["sensitivity_per_share"].shape == (7, 7)


def test_residual_income_with_roe_equal_to_r_is_book_value():
    res = V.run(None, _vp(method="residual_income", book_value=500, roe=0.15, discount_rate=0.15, terminal_growth=0.03,
                          shares=1), None, None)
    assert res.summary["equity_value"] == pytest.approx(500)


def test_justified_pb_closed_form_and_refusals():
    res = V.run(None, _vp(method="justified_pb", roe=0.20, terminal_growth=0.04, discount_rate=0.16, book_value=1000,
                          shares=100), None, None)
    assert res.summary["justified_pb"] == pytest.approx(0.16 / 0.12)
    assert res.summary["value_per_share"] == pytest.approx(0.16 / 0.12 * 10)
    for m in ("justified_pb", "residual_income"):
        with pytest.raises(MethodRefused, match="must exceed"):
            V.run(None, _vp(method=m, discount_rate=0.05, terminal_growth=0.05), None, None)
    # a refused (r <= g) cell of the grid is None, not an error
    g = V.sensitivity_grid(lambda r, gt: V.justified_pb(0.2, gt, r), 0.05, 0.05, 0.01)
    assert g.isna().any().any()


def test_fill_from_lakehouse_refuses_without_a_fundamentals_table(tmp_path):
    home = make_home(tmp_path / "lake", {"EGX1": [(10, 100)]}).home
    with pytest.raises(NoFundamentals, match="no fundamentals table|no row published"):
        V.fill_from_lakehouse(home, "EGX1", datetime(2026, 1, 1, tzinfo=UTC))


def test_fill_from_lakehouse_is_point_in_time_with_sources(tmp_path, monkeypatch):
    home = make_home(tmp_path / "lake", {"EGX1": [(10, 100)]}).home
    a1, a2 = datetime(2025, 3, 1, tzinfo=UTC), datetime(2025, 9, 1, tzinfo=UTC)
    with_fundamentals(monkeypatch, fundamentals([
        ("EGX1", "book_value", 900.0, date(2024, 12, 31), a1), ("EGX1", "book_value", 1000.0, date(2025, 6, 30), a2),
        ("EGX1", "roe", 0.2, date(2025, 6, 30), a2), ("EGX1", "shares_outstanding", 100.0, date(2025, 6, 30), a2)]))
    early = V.fill_from_lakehouse(home, "EGX1", datetime(2025, 4, 1, tzinfo=UTC))
    assert early["inputs"] == {"book_value": 900.0} and "roe" in early["missing"]      # later facts are not visible yet
    late = V.fill_from_lakehouse(home, "EGX1", datetime(2025, 10, 1, tzinfo=UTC))
    assert late["inputs"] == {"book_value": 1000.0, "roe": 0.2, "shares": 100.0}
    assert late["sources"]["book_value"]["fact_id"] == "fact:EGX1:book_value:2025-06-30"
    assert "confirm" in late["status"] and set(late["missing"]) == {"net_debt", "last_dividend"}
    with pytest.raises(MethodRefused, match="no fundamentals for EGX2"):
        V.fill_from_lakehouse(home, "EGX2", datetime(2025, 10, 1, tzinfo=UTC))


def test_sector_scatter_uses_pit_price_and_omits_missing_inputs(tmp_path, monkeypatch):
    home = make_home(tmp_path / "lake", {"A": [(10, 1)] * 3, "B": [(20, 1)] * 3, "C": [(5, 1)] * 3}).home
    av = datetime(2025, 1, 2, tzinfo=UTC)
    d = date(2024, 12, 31)
    with_fundamentals(monkeypatch, fundamentals([
        ("A", "shares_outstanding", 100.0, d, av), ("A", "book_value", 500.0, d, av), ("A", "net_income", 100.0, d, av),
        ("B", "shares_outstanding", 10.0, d, av), ("B", "book_value", 100.0, d, av),            # B: no net income
        ("C", "shares_outstanding", 10.0, d, av), ("C", "book_value", 100.0, d, av), ("C", "net_income", -5.0, d, av)]))
    when = datetime(2025, 2, 1, tzinfo=UTC)
    out = V.sector_scatter(home, when, "pb", "roe")
    assert out["omitted"] == 1                                         # B has no net income -> no ROE
    a, c = out["points"]
    assert (a["isin"], a["pb"], a["roe"], a["market_cap"]) == ("A", pytest.approx(2.0), pytest.approx(0.2), 1000.0)
    assert c["roe"] == pytest.approx(-0.05)
    pe = V.sector_scatter(home, when, "pe", "pb")                      # C: negative earnings -> no P/E; B: none
    assert pe["omitted"] == 2 and [p["isin"] for p in pe["points"]] == ["A"] and pe["points"][0]["pe"] == pytest.approx(10.0)
    # before the fundamentals were published nothing is known: refused, not an empty chart of zeros
    with pytest.raises(NoFundamentals):
        V.sector_scatter(home, datetime(2025, 1, 1, 12, tzinfo=UTC), "pb", "roe")


def test_pit_reader_maps_the_t144_statement_table(tmp_path):
    # the real fundamentals table (T-144): line_item, printed value x unit_multiplier, FY only, consolidated preferred
    from datetime import date, datetime, timezone
    from decimal import Decimal
    import pandas as pd
    from egxlab.lakehouse import Lakehouse
    from egxlab.lakehouse.pit import fundamentals_asof
    lake = Lakehouse.create(tmp_path / "lake")
    av = datetime(2026, 3, 1, tzinfo=timezone.utc)

    def fact(item, value, cons, ptype="FY", check="UNCHECKED"):
        return {"source_id": "S", "isin": "EG1", "ticker": "T", "fiscal_period_end": date(2025, 12, 31), "period_type": ptype,
                "statement": "IS", "line_item": item, "value": Decimal(value), "currency": "EGP", "unit_multiplier": Decimal(1000),
                "consolidated": cons, "document_sha256": "d", "page": 1, "source_label": "x", "extraction_method": "PYMUPDF_TEXT",
                "check_status": check, "source_flags": None, "available_at": av, "observed_at": None}
    rows = [fact("revenue", "5", True), fact("revenue", "4", False), fact("net_income", "9", True, ptype="Q4"),
            fact("total_assets", "7", True, check="IDENTITY_FAILED")]
    lake.append("fundamentals", pd.DataFrame(rows), source_id="S", source_path="p", source_sha256="x", recorded_at=av)
    df = fundamentals_asof(lake.connect(), datetime(2026, 4, 1, tzinfo=timezone.utc))
    assert df[["field", "value"]].astype({"value": float}).values.tolist() == [["revenue", 5000.0]]
