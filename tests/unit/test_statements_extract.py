"""Statement extraction (T-144 B5): synthetic PDFs built with pymupdf in tmp_path; no real filings, no network."""
from datetime import date, datetime, timezone
from decimal import Decimal

import pandas as pd
import pymupdf
import pytest

from egxlab.extract import statements as S
from egxlab.lakehouse.fundamentals_labels import LABEL_INDEX, normalise_label

SECS = pd.DataFrame({"isin": ["EG0001", "EG0002"], "ticker": ["ABCD", "WXYZ"], "name": ["Acme Foods S.A.E", "Other Co"]})


def make_pdf(path, pages):
    """pages: list of lists of (x, y, text); the first page is made by the caller's rows."""
    d = pymupdf.open()
    for items in pages:
        pg = d.new_page()
        for x, y, t in items:
            pg.insert_text((x, y), t, fontsize=10, fontname="helv")
    d.save(path)
    return path


def table(rows, y0=140, cols=(300, 420), label_x=60):
    out = []
    for i, (label, *vals) in enumerate(rows):
        out.append((label_x, y0 + 20 * i, label))
        out += [(x, y0 + 20 * i, v) for x, v in zip(cols, vals)]
    return out


def bs_page(assets="1,000", liab="600", eq="400", title="Statement of financial position (EGP in thousands) for the year ended",
            d1="31 December 2023", d2="31 December 2022"):
    return [(60, 60, "Acme Foods S.A.E"), (60, 80, title), (300, 110, d1), (420, 110, d2)] + table(
        [("Total assets", assets, "900"), ("Total liabilities", liab, "500"), ("Total equity", eq, "400"),
         ])


def is_page(rows=(("Net profit for the year", "(150)", "120"), ("Revenue", "7", "6")), title="Income statement (EGP in thousands) for the year ended"):
    return [(60, 80, title), (300, 110, "31 December 2023"), (420, 110, "31 December 2022")] + table(list(rows))


def facts_of(tmp_path, pages, securities=None, **kw):
    return S.extract_statement_facts(make_pdf(tmp_path / "s.pdf", pages, **kw), securities)


def val(df, item, period):
    r = df[(df.line_item == item) & (df.fiscal_period_end == period)]
    return None if r.empty else r.iloc[0]


def test_english_statement_units_negatives_identity_and_assumed_availability(tmp_path):
    df, rep = facts_of(tmp_path, [bs_page(), is_page()], SECS)
    a = val(df, "total_assets", date(2023, 12, 31))
    assert (a.value, a.unit_multiplier, a.period_type, a.statement, a.currency, a.page) == (Decimal(1000), 1000, "FY", "BS", "EGP", 1)
    assert a.check_status == "IDENTITY_CHECKED" and a["isin"] == "EG0001" and a.ticker == "ABCD"
    prior = val(df, "total_assets", date(2022, 12, 31))
    assert prior.value == Decimal(900) and prior.available_at == a.available_at    # T-156: public when this filing was, not a year before
    assert val(df, "net_income", date(2023, 12, 31)).value == Decimal(-150)  # parentheses
    assert val(df, "net_income", date(2023, 12, 31)).check_status == "PERIOD_IDENTITY_CHECKED"
    assert "Total assets" in a.source_label and len(a.document_sha256) == 64
    assert "AVAILABILITY_ASSUMED" in a.source_flags and a.extraction_method == "PYMUPDF_TEXT"
    assert a.available_at == S.assumed_available_at(date(2023, 12, 31), "FY") == datetime(2024, 3, 29, 22, 0, tzinfo=timezone.utc)
    assert rep["identity"]["checked"] == 2 and rep["identity"]["unchecked_groups"] == 0 and rep["company"] == "Acme Foods S.A.E"


def test_identity_failure_is_kept_and_flagged(tmp_path):
    df, rep = facts_of(tmp_path, [bs_page(eq="300")])
    bs = df[(df.statement == "BS") & (df.fiscal_period_end == date(2023, 12, 31))]
    assert set(bs.check_status) == {"IDENTITY_FAILED"} and rep["identity"]["failed"] == 1
    assert df["isin"].isna().all() and "ISIN_UNMATCHED" in df.source_flags.iloc[0]


def test_identity_within_half_percent_passes(tmp_path):
    df, _ = facts_of(tmp_path, [bs_page(assets="1,000", liab="600", eq="396")])  # gap 0.4%
    assert val(df, "total_assets", date(2023, 12, 31)).check_status == "IDENTITY_CHECKED"


def test_thousands_separator_by_space_and_note_column(tmp_path):
    page = [(60, 80, "Balance sheet in EGP for the year ended"), (300, 110, "31 December 2023"), (420, 110, "31 December 2022")] + [
        (60, 140, "Total assets"), (200, 140, "5"), (300, 140, "1 234 567")]
    df, _ = facts_of(tmp_path, [page])
    r = val(df, "total_assets", date(2023, 12, 31))
    assert r.value == Decimal(1234567) and r.unit_multiplier == 1 and "UNIT_FULL_ASSUMED_FROM_CURRENCY_LABEL" in r.source_flags


def test_arabic_label_variants_cover_logical_and_visual_order():
    logical = ["إجمالي", "الأصول"]
    visual = [w[::-1] for w in logical][::-1]  # reversed letters, right-to-left word order (a visual-order text layer)
    for words in (logical, logical[::-1], visual, [w[::-1] for w in logical]):
        assert {LABEL_INDEX.get(normalise_label(c)) for c in S._label_variants(words)} >= {("BS", "total_assets")}
    assert {LABEL_INDEX.get(normalise_label(c)) for c in S._label_variants(["إجمالي", "الخصوم"])} == {None}


def test_arabic_unit_period_and_consolidation_phrases():
    t = S.fold("القوائم المالية المجمعة بالألف جنيه مصري للسنة المنتهية").casefold()
    assert S._UNIT_K.search(t) and not S._UNIT_M.search(t) and S._CCY_EGP.search(t) and S._CONSOL.search(t)
    assert S._PERIOD_RE["FY"].search(t) and not S._PERIOD_RE["Q"].search(t)
    assert S._UNIT_M.search(S.fold("بالمليون جنيه"))


def test_label_normalisation_and_exact_match_only():
    assert normalise_label("إجمالي  الأصول") == normalise_label("اجمالي الاصول") == normalise_label("مجموع الأصول".replace("مجموع", "إجمالي"))
    assert normalise_label("Total Assets:") == "total assets" and normalise_label("الأصولُ") == normalise_label("الاصول")
    assert LABEL_INDEX[normalise_label("TOTAL ASSETS")] == ("BS", "total_assets")
    assert LABEL_INDEX[normalise_label("مجموع الأصول")] == ("BS", "total_assets")
    assert normalise_label("Total assets and more") not in LABEL_INDEX and normalise_label("Total") not in LABEL_INDEX


@pytest.mark.parametrize("text,expected", [("1,234", 1234), ("(1,234)", -1234), ("-5", -5), ("٣٬٥٠٠", 3500), ("١٢٫٥", Decimal("12.5")),
                                           ("42 284", 42284), ("-", None), ("1.234", None), ("abc", None),
                                           ("1,23", None), ("12,5", None), ("1234,567", None), ("1,234,567.5", Decimal("1234567.5")),
                                           ("123-", -123), ("123−", -123), ("١٢٣-", -123), ("(123)", -123)])
def test_parse_number(text, expected):
    assert S.parse_number(text) == (None if expected is None else Decimal(expected))


def test_dates_ambiguous_numeric_dates_are_not_guessed():
    d = {y for _, _, y in S.find_dates("12/31/2025 31/12/2024 2023-06-30 ٣٠ يونيو ٢٠٢٢ March 5, 2021 03/04/2020")}
    assert date(2025, 12, 31) in d and date(2024, 12, 31) in d and date(2023, 6, 30) in d and date(2022, 6, 30) in d
    assert date(2021, 3, 5) in d
    assert [x for _, _, x in S.find_dates("03/04/2020")] == [None]


def test_refusals_are_counted_not_guessed(tmp_path):
    h = (300, 110, "31 December 2023"), (420, 110, "31 December 2022"), (60, 140, "Total assets"), (300, 140, "5")
    no_unit = [(60, 80, "Balance sheet in EGP for the year ended"), *h]
    no_ccy = [(60, 80, "Balance sheet in thousands for the year ended"), *h]
    amb = bs_page(d1="12/11/2023", d2="01/02/2022")
    no_period = [(60, 80, "Balance sheet in EGP thousands"), *h]
    single = [(60, 80, "Balance sheet in EGP thousands for the year ended"), h[0], *h[2:]]
    wrong_kind = bs_page()[:4] + table([("Net profit for the year", "(150)", "120")])
    note_page = [(60, 60, "Notes to the consolidated financial statements"), *bs_page()[1:4], *table([("Total assets", "5", "6")])]
    no_kind = [(60, 80, "Notes in EGP thousands for the year ended"), *h]
    dup = bs_page(d1="31 December 2023", d2="31 December 2023")
    for name, page, key in [("a", no_ccy, "CURRENCY_UNKNOWN"), ("b", amb, "DATE_AMBIGUOUS"), ("c", no_period, "PERIOD_TYPE_UNKNOWN"),
                            ("d", dup, "DUPLICATE_PERIOD_COLUMNS"), ("f", single, "NO_PERIOD_COLUMNS_OR_SINGLE_DATE"),
                            ("g", wrong_kind, "STATEMENT_TYPE_MISMATCH_OR_UNKNOWN"), ("h", no_kind, "STATEMENT_TYPE_MISMATCH_OR_UNKNOWN"),
                            ("i", note_page, "STATEMENT_TYPE_MISMATCH_OR_UNKNOWN")]:
        df, rep = S.extract_statement_facts(make_pdf(tmp_path / f"{name}.pdf", [page]))
        assert df.empty and rep["refused"].get(key, 0) >= 1, (name, rep["refused"])
    df, _ = S.extract_statement_facts(make_pdf(tmp_path / "e.pdf", [no_unit]))
    assert len(df) == 1 and df.unit_multiplier.iloc[0] == 1  # explicit currency label and no scale phrase: flagged, see above


def test_period_type_from_document_and_quarter_months(tmp_path):
    p1 = [(60, 80, "Notes for the year ended"), (60, 100, "x")]
    p2 = [(60, 80, "Balance sheet in EGP"), (300, 110, "31 December 2023"), (420, 110, "31 December 2022"), (60, 140, "Total assets"), (300, 140, "5")]
    df, _ = facts_of(tmp_path, [p1, p2])
    assert set(df.period_type) == {"FY"} and "PERIOD_TYPE_FROM_DOCUMENT" in df.source_flags.iloc[0]
    q = [(60, 80, "Income statement in EGP for the three months ended"), (300, 110, "30 September 2024"), (420, 110, "30 September 2023"), (60, 140, "Revenue"), (300, 140, "7")]
    df, _ = facts_of(tmp_path, [q])
    assert set(df.period_type) == {"Q3"} and "CALENDAR_FY_ASSUMED" in df.source_flags.iloc[0]
    assert S.assumed_available_at(date(2024, 9, 30), "Q3") == datetime(2024, 11, 13, 22, 0, tzinfo=timezone.utc)
    q[1], q[2] = (300, 110, "31 October 2024"), (420, 110, "31 October 2023")
    df, rep = facts_of(tmp_path, [q])
    assert df.empty and rep["refused"]["QUARTER_NEEDS_CALENDAR_MONTH"] == 1


def test_issue_date_on_cover_sets_availability(tmp_path):
    cover = [(60, 60, "Date of issue: 15 March 2024")]
    df, _ = facts_of(tmp_path, [cover, bs_page()])
    a = val(df, "total_assets", date(2023, 12, 31))
    assert a.available_at == datetime(2024, 3, 15, 21, 59, 59, tzinfo=timezone.utc)
    assert not a.source_flags or "AVAILABILITY_ASSUMED" not in a.source_flags
    # an issue date before the period end is not a publication date: the assumed rule is used
    df, _ = facts_of(tmp_path, [[(60, 60, "Date of issue: 15 March 2020")], bs_page()])
    assert "AVAILABILITY_ASSUMED" in val(df, "total_assets", date(2023, 12, 31)).source_flags


def test_image_only_page_is_listed_and_conflicting_duplicates_refused(tmp_path):
    d = pymupdf.open()
    d.new_page()
    d.new_page().insert_text((60, 80), "x")
    pg = d.new_page()
    for x, y, t in bs_page()[:4]:
        pg.insert_text((x, y), t, fontsize=10)
    d.save(tmp_path / "i.pdf")
    _, rep = S.extract_statement_facts(tmp_path / "i.pdf")
    assert rep["image_only_pages"] == [1]
    two = [bs_page(), bs_page(assets="1,001")]
    df, rep = facts_of(tmp_path, two)
    assert val(df, "total_assets", date(2023, 12, 31)) is None and rep["refused"]["CONFLICTING_DUPLICATE"] >= 2
    df, _ = facts_of(tmp_path, [bs_page(), bs_page()])  # the same value on two pages is one fact
    assert len(df[df.line_item == "total_assets"]) == 2  # two periods, one fact each


def test_dataframe_columns_match_lakehouse_table(tmp_path):
    from egxlab.lakehouse.schema import FUNDAMENTALS, NOT_SUPPLIED
    df, _ = facts_of(tmp_path, [bs_page()])
    assert set(df.columns) == {f.name for f in FUNDAMENTALS if f.name not in NOT_SUPPLIED}


def test_identity_failure_propagates_to_every_fact_of_the_period(tmp_path):
    df, _ = facts_of(tmp_path, [bs_page(eq="300"), is_page()], SECS)  # 2023 fails; 2022 (900 = 500 + 400) holds
    assert set(df[df.fiscal_period_end == date(2023, 12, 31)].check_status) == {"IDENTITY_FAILED", "PERIOD_IDENTITY_FAILED"}
    assert val(df, "net_income", date(2023, 12, 31)).check_status == "PERIOD_IDENTITY_FAILED"
    assert val(df, "net_income", date(2022, 12, 31)).check_status == "PERIOD_IDENTITY_CHECKED"
    df, _ = facts_of(tmp_path, [is_page()], SECS)  # no balance sheet: nothing to check against
    assert set(df.check_status) == {"UNCHECKED"}


def test_comparative_column_is_labelled_by_its_own_date(tmp_path):
    bs = bs_page(title="Balance sheet (EGP in thousands) for the three months ended", d1="30 September 2024", d2="31 December 2023")
    df, _ = facts_of(tmp_path, [bs], SECS)
    assert val(df, "total_assets", date(2024, 9, 30)).period_type == "Q3"
    assert val(df, "total_assets", date(2023, 12, 31)).period_type == "FY"


def test_period_end_month_must_fit_the_category(tmp_path):
    h1 = is_page(rows=(("Revenue", "7", "6"),), title="Income statement (EGP in thousands) for the six months ended")
    h1[1], h1[2] = (300, 110, "30 June 2024"), (420, 110, "30 September 2023")
    df, rep = facts_of(tmp_path, [h1])
    assert set(df.period_type) == {"H1"} and set(df.fiscal_period_end) == {date(2024, 6, 30)}
    assert rep["refused"]["PERIOD_END_MONTH_MISMATCH"] == 1
    fy = is_page()  # a June financial year is read from the document's own annual columns, not refused
    fy[1], fy[2] = (300, 110, "30 June 2024"), (420, 110, "30 June 2023")
    df, _ = facts_of(tmp_path, [fy])
    assert set(df.period_type) == {"FY"}


def test_availability_rule_is_reported_and_flagged(tmp_path):
    df, rep = facts_of(tmp_path, [bs_page()], SECS)
    assert "FY 90" in rep["availability_rule"] and "45" in rep["availability_rule"]
    assert df.source_flags.str.contains("AVAILABILITY_ASSUMED").all()
