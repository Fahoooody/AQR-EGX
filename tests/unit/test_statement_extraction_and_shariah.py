"""Batch 3 A10 tests: billion-unit extraction, period-span verification, and official-filing-first Shariah/quality scoring."""
from datetime import date, datetime, timezone
from decimal import Decimal

import pandas as pd
import pymupdf

from egxlab.extract import statements as S
from egxlab.research.shariah import ShariahRule, assess_fundamental_quality_and_shariah

SECS = pd.DataFrame({"isin": ["EG0001"], "ticker": ["ABCD"], "name": ["Acme Foods S.A.E"]})


def _make_pdf(path, pages):
    doc = pymupdf.open()
    for items in pages:
        pg = doc.new_page()
        for x, y, txt in items:
            pg.insert_text((x, y), txt, fontsize=10, fontname="helv")
    doc.save(path)
    return path


def _tbl(rows, y0=150, cols=(300, 420), lx=60):
    out = []
    for i, (lbl, *vals) in enumerate(rows):
        out.append((lx, y0 + 20 * i, lbl))
        out += [(x, y0 + 20 * i, v) for x, v in zip(cols, vals)]
    return out


def test_billion_units_english_and_mixed_unit_clash_refusal(tmp_path):
    billions_bs = [
        (60, 60, "Acme Foods S.A.E"),
        (60, 80, "Statement of financial position (EGP in billions) for the year ended"),
        (300, 110, "31 December 2025"),
        (420, 110, "31 December 2024"),
    ] + _tbl([("Total assets", "12.5", "10.0"), ("Total liabilities", "7.5", "6.0"), ("Total equity", "5.0", "4.0")])

    df, rep = S.extract_statement_facts(_make_pdf(tmp_path / "billions.pdf", [billions_bs]), SECS)
    assert rep["facts"] == 6
    a = df[(df.line_item == "total_assets") & (df.fiscal_period_end == date(2025, 12, 31))].iloc[0]
    assert a.value == Decimal("12.5")
    assert a.unit_multiplier == 10**9
    assert a.check_status == "IDENTITY_CHECKED"

    clash_bs = [
        (60, 60, "Acme Foods S.A.E"),
        (60, 80, "Balance sheet (EGP in thousands and in billions) for the year ended"),
        (300, 110, "31 December 2025"),
        (420, 110, "31 December 2024"),
    ] + _tbl([("Total assets", "100", "90")])
    df_clash, rep_clash = S.extract_statement_facts(_make_pdf(tmp_path / "clash.pdf", [clash_bs]), SECS)
    assert df_clash.empty
    assert rep_clash["refused"].get("UNIT_UNKNOWN", 0) >= 1


def test_verify_reporting_period_and_span_mismatch_refusal(tmp_path):
    ok_fy, msg_fy = S.verify_reporting_period("FY", date(2025, 1, 1), date(2025, 12, 31))
    assert ok_fy is True and msg_fy is None

    ok_q1, _ = S.verify_reporting_period("Q1", date(2025, 1, 1), date(2025, 3, 31))
    assert ok_q1 is True

    bad, reason = S.verify_reporting_period("Q1", date(2025, 1, 1), date(2025, 6, 30))
    assert bad is False and reason and "PERIOD_SPAN_MISMATCH" in reason

    unk_ok, unk_reason = S.verify_reporting_period("BOGUS", date(2025, 1, 1), date(2025, 12, 31))
    assert unk_ok is False and unk_reason and "PERIOD_TYPE_UNKNOWN" in unk_reason

    # Statement claims "three months" (Q1) yet header explicitly prints "from 1 January 2025 to 30 June 2025" (6 months)!
    mismatch_is = [
        (60, 60, "Acme Foods S.A.E"),
        (60, 80, "Income statement (EGP in thousands) three months"),
        (60, 100, "from 1 January 2025 to 30 June 2025"),
        (300, 120, "30 June 2025"),
        (420, 120, "30 June 2024"),
    ] + _tbl([("Revenue", "500", "400"), ("Net profit for the period", "50", "40")])
    df_m, rep_m = S.extract_statement_facts(_make_pdf(tmp_path / "mismatch.pdf", [mismatch_is]), SECS)
    assert df_m.empty or date(2025, 6, 30) not in set(df_m["fiscal_period_end"])
    assert rep_m["refused"].get("PERIOD_SPAN_MISMATCH", 0) >= 1


def test_shariah_and_quality_scoring_prioritizes_official_filings_over_tv_proxy():
    kt = datetime(2026, 6, 1, tzinfo=timezone.utc)
    avail = datetime(2026, 4, 15, tzinfo=timezone.utc)
    def _f(item, val, stmt):
        return {
            "source_id": "F",
            "isin": "EG0001",
            "ticker": "ABCD",
            "fiscal_period_end": date(2025, 12, 31),
            "period_type": "FY",
            "statement": stmt,
            "line_item": item,
            "value": Decimal(str(val)),
            "currency": "EGP",
            "unit_multiplier": 1000,
            "consolidated": True,
            "document_sha256": "d" * 64,
            "page": 1,
            "source_label": item,
            "extraction_method": "PYMUPDF_TEXT",
            "check_status": "IDENTITY_CHECKED" if stmt == "BS" else "PERIOD_IDENTITY_CHECKED",
            "source_flags": None,
            "available_at": avail,
            "observed_at": None,
        }

    official_df = pd.DataFrame([
        _f("revenue", 1000, "IS"),
        _f("net_income", 120, "IS"),
        _f("interest_income", 10, "IS"),
        _f("total_assets", 2000, "BS"),
        _f("total_liabilities", 800, "BS"),
        _f("total_equity", 1200, "BS"),
        _f("cash_and_equivalents", 200, "BS"),
        _f("short_term_investments", 50, "BS"),
        _f("interest_bearing_debt_short", 150, "BS"),
        _f("interest_bearing_debt_long", 150, "BS"),
        _f("total_debt", 300, "BS"),
    ])

    res_official = assess_fundamental_quality_and_shariah(
        "EG0001",
        "ABCD",
        kt,
        official_facts=official_df,
        tv_proxy={"market_cap_basic": 1e9, "total_debt": 9e8, "sector": "Commercial Banks"},  # noisy TV proxy must NOT override official facts!
        close={"value": Decimal("100"), "trade_date": "2026-05-28", "tier": "A"},
        shares={"value": Decimal("100000"), "available_at": avail},
        sector="Consumer Staples",
        rule=ShariahRule(),
    )
    assert res_official["data_provenance_tier"] == "OFFICIAL_FILING"
    assert res_official["admits_financial_figures"] is True
    assert res_official["proxy_only"] is False
    assert res_official["quality_score"] == 100.0
    assert res_official["shariah_status"] == "COMPLIANT"

    # Without official facts, vendor TV proxy is strictly marked VENDOR_TV_PROXY / admits_financial_figures=False
    res_proxy = assess_fundamental_quality_and_shariah(
        "EG0001",
        "ABCD",
        kt,
        official_facts=pd.DataFrame(),
        tv_proxy={"market_cap_basic": 1e9, "total_debt": 1e8, "cash_n_short_term_invest_fq": 1e8, "sector": "Food"},
    )
    assert res_proxy["data_provenance_tier"] == "VENDOR_TV_PROXY"
    assert res_proxy["admits_financial_figures"] is False
    assert res_proxy["proxy_only"] is True
    assert res_proxy["shariah_status"] == "COMPLIANT_PROXY"

    res_empty = assess_fundamental_quality_and_shariah("EG0001", "ABCD", kt, official_facts=pd.DataFrame(), tv_proxy=None)
    assert res_empty["data_provenance_tier"] == "INCOMPLETE_RESEARCH_PROXY"
    assert res_empty["quality_score"] == 0.0
    assert res_empty["shariah_status"] == "UNSCREENED"

    # Banks / financials carrying TV sector='Finance', industry='Regional Banks' must be flagged NON_COMPLIANT_PROXY
    res_bank = assess_fundamental_quality_and_shariah(
        "EG0001",
        "COMI",
        kt,
        official_facts=pd.DataFrame(),
        tv_proxy={"sector": "Finance", "industry": "Regional Banks", "market_cap_basic": 1e9, "total_debt": 5e7, "cash_n_short_term_invest_fq": 2e7},
    )
    assert res_bank["data_provenance_tier"] == "VENDOR_TV_PROXY"
    assert res_bank["shariah_status"] == "NON_COMPLIANT_PROXY"
    assert "SECTOR_NON_COMPLIANT_PROXY" in res_bank["shariah_reasons"]

    # Unchecked, USD, assumption-flagged, or stale >18mo official rows must NOT receive OFFICIAL_FILING or admits_financial_figures=True
    bad_official = pd.DataFrame([
        {**_f("revenue", 1000, "IS"), "currency": "USD"},
        {**_f("total_assets", 2000, "BS"), "check_status": "UNCHECKED"},
        {**_f("total_liabilities", 800, "BS"), "source_flags": "UNIT_FULL_ASSUMED_FROM_CURRENCY_LABEL"},
        {**_f("total_equity", 1200, "BS"), "fiscal_period_end": date(2020, 12, 31)},
    ])
    res_unverified = assess_fundamental_quality_and_shariah("EG0001", "ABCD", kt, official_facts=bad_official, tv_proxy=None)
    assert res_unverified["data_provenance_tier"] == "INCOMPLETE_RESEARCH_PROXY"
    assert res_unverified["admits_financial_figures"] is False
    assert res_unverified["quality_score"] == 0.0
    assert "UNVERIFIED_OR_STALE_OFFICIAL_FACTS" in res_unverified["shariah_reasons"]


def test_arabic_billion_units_and_arabic_period_spans(tmp_path):
    assert S._UNIT_B.search(S.fold("القوائم المالية بالمليار جنيه للسنة المنتهية").casefold())
    assert S._UNIT_B.search(S.fold("مليار جنيه").casefold())
    # Arabic span "من ١ يناير ٢٠٢٥ إلى ٣٠ يونيو ٢٠٢٥" paired with Q1 violates span verification
    spans = S._page_explicit_period_spans([
        [(60.0, 180.0, "للفترة من ١ يناير ٢٠٢٥ إلى ٣٠ يونيو ٢٠٢٥")],
    ])
    assert spans == [(date(2025, 1, 1), date(2025, 6, 30))]
    ok_span, err_span = S.verify_reporting_period("Q1", *spans[0])
    assert ok_span is False and "PERIOD_SPAN_MISMATCH" in str(err_span)

    # Complete interim span followed by comparative period headers must NOT synthesize spurious 1-year span
    valid_h1 = [
        (60, 60, "Acme Foods S.A.E"),
        (60, 80, "Income statement (EGP in thousands) six months"),
        (60, 95, "For the period from 1 January 2025 to 30 June 2025"),
        (300, 115, "30 June 2024"),
        (420, 115, "30 June 2025"),
    ] + _tbl([("Revenue", "400", "500"), ("Net profit", "40", "50")])
    df_h1, rep_h1 = S.extract_statement_facts(_make_pdf(tmp_path / "valid_h1.pdf", [valid_h1]), SECS)
    assert rep_h1["facts"] == 4
    assert rep_h1["refused"].get("PERIOD_SPAN_MISMATCH", 0) == 0

    # Arabic 'الـ' sector prefix + Financials/Finance/Diversified Financials fail proxy screen (while Real Estate Developer passes)
    for bad_sec in ({"sector": "Financials"}, {"sector": "Finance"}, {"sector": "Diversified Financials"}, {"sector": "البنوك"}):
        res_s = assess_fundamental_quality_and_shariah(
            "EG0001", "FINX", datetime(2026, 6, 1, tzinfo=timezone.utc),
            official_facts=pd.DataFrame(),
            tv_proxy={**bad_sec, "market_cap_basic": 1e9, "total_debt": 1e7, "cash_n_short_term_invest_fq": 1e7},
        )
        assert res_s["shariah_status"] == "NON_COMPLIANT_PROXY", bad_sec
