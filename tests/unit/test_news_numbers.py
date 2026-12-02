"""Numeric reading for document text: both digit systems, signs, stated units, periods and scope.

Every Arabic character here is spelled as a ``\\uXXXX`` escape, and the first test pins each escape to
its Unicode name. A right-to-left string in a terminal is exactly where a wrong code point would go
unnoticed while a test still "passed" for the wrong reason. Synthetic text only; no network, no OCR, no
model calls.
"""
from __future__ import annotations

import unicodedata
from decimal import Decimal

import pytest

from egxlab.newsdoc.numbers import (LIKELY_YEAR_NOTE, classify_digits, detect_period, detect_scope,
                                   detect_unit, first_numbers, normalize_digits, parse_number)
from egxlab.newsdoc.records import DigitScript, ReportScope

ARABIC_ZERO = "\u0660"
EXTENDED_ZERO = "\u06f0"
DEC_MARK = "\u066b"
GRP_MARK = "\u066c"
AR_COMMA = "\u060c"
AR_PERCENT = "\u066a"
MINUS = "\u2212"
MILLION = "\u0645\u0644\u064a\u0648\u0646"
BILLION = "\u0645\u0644\u064a\u0627\u0631"
THOUSAND = "\u0623\u0644\u0641"
EGP_AR = "\u062c\u0646\u064a\u0647"
Q1_AR = "\u0627\u0644\u0631\u0628\u0639 \u0627\u0644\u0623\u0648\u0644"
FY_AR = "\u0627\u0644\u0639\u0627\u0645 \u0627\u0644\u0645\u0627\u0644\u064a"
CONSOLIDATED_AR = "\u0627\u0644\u0645\u062c\u0645\u0639\u0629"
STANDALONE_AR = "\u063a\u064a\u0631 " + CONSOLIDATED_AR
SHARES_AR = "\u0623\u0633\u0647\u0645"


def ar(text: str) -> str:
    """ASCII digits to Arabic-Indic, leaving every other character exactly as it was."""
    return "".join(chr(ord(ARABIC_ZERO) + int(c)) if c.isdigit() else c for c in text)


def read(raw: str, context: str = ""):
    return parse_number(raw, context=context)


def test_the_arabic_escapes_in_this_file_are_the_characters_they_claim():
    named = {AR_PERCENT: "ARABIC PERCENT SIGN", DEC_MARK: "ARABIC DECIMAL SEPARATOR",
             GRP_MARK: "ARABIC THOUSANDS SEPARATOR", AR_COMMA: "ARABIC COMMA", MINUS: "MINUS SIGN",
             ARABIC_ZERO: "ARABIC-INDIC DIGIT ZERO", EXTENDED_ZERO: "EXTENDED ARABIC-INDIC DIGIT ZERO"}
    for ch, name in named.items():
        assert unicodedata.name(ch) == name, (ch, unicodedata.name(ch))
    assert unicodedata.name(MILLION[0]) == "ARABIC LETTER MEEM"
    assert unicodedata.name(FY_AR[0]) == "ARABIC LETTER ALEF"
    assert unicodedata.name(SHARES_AR[0]) == "ARABIC LETTER ALEF WITH HAMZA ABOVE"


def test_both_arabic_digit_systems_and_western_read_the_same_quantity_in_their_own_script():
    assert read("1250").value == read(ar("1250")).value == read("\u06f1\u06f2\u06f5\u06f0").value == Decimal("1250")
    assert read("1250").digit_script is DigitScript.WESTERN
    assert read(ar("1250")).digit_script is DigitScript.ARABIC_INDIC
    assert read("\u06f1\u06f2\u06f5\u06f0").digit_script is DigitScript.ARABIC_INDIC
    assert normalize_digits(ar("1250")) == "1250" and normalize_digits("1250," + AR_PERCENT) == "1250," + AR_PERCENT


def test_a_run_mixing_two_scripts_is_reported_as_mixed_rather_than_as_either():
    mixed = "12" + ar("34")
    assert classify_digits(mixed) is DigitScript.MIXED
    assert read(mixed).digit_script is DigitScript.MIXED
    assert classify_digits("no digits here") is DigitScript.UNKNOWN


@pytest.mark.parametrize("digit", list(ar("0123456789")) + list("\u06f0\u06f1\u06f2\u06f3\u06f4\u06f5\u06f6\u06f7\u06f8\u06f9"))
def test_no_arabic_digit_is_ever_read_as_a_percent_sign(digit: str):
    """Arabic-Indic nine (U+0669) sits one code point from the percent sign (U+066A).

    Matching it as a percent turned every Arabic number ending in 9 into a percentage, so this check
    runs over every digit in both systems instead of only the neighbour.
    """
    r = read(digit * 2)
    assert r.percent is False and r.unit != "%"
    assert r.value == Decimal(normalize_digits(digit * 2))


def test_percent_is_a_unit_of_its_own_and_never_borrows_a_nearby_money_scale():
    for token in ("15%", ar("15") + AR_PERCENT, AR_PERCENT + ar("15")):
        r = read(token, context=MILLION + " " + EGP_AR)
        assert r.percent is True and r.value == Decimal("15") and r.unit == "%", token
        assert r.digit_script is (DigitScript.WESTERN if token == "15%" else DigitScript.ARABIC_INDIC)


def test_thousands_grouping_is_grouping_in_both_scripts_and_with_the_arabic_comma():
    assert read("12,345,678").value == Decimal("12345678") and read("12,345,678").note is None
    assert read("1" + GRP_MARK + ar("000")).value == Decimal("1000")
    assert read("1" + AR_COMMA + ar("000")).value == Decimal("1000")
    assert read(ar("1") + GRP_MARK + ar("234") + GRP_MARK + ar("567")).value == Decimal("1234567")


def test_a_lone_comma_groups_only_before_exactly_three_digits():
    assert read("1,5").value == Decimal("1.5") and read("1,5").note is None
    assert read("12,50").value == Decimal("12.50")
    r = read("1234,567")
    assert r.value == Decimal("1234.567") and r.note and "not one group" in r.note


def test_a_dot_before_three_digits_is_flagged_instead_of_being_resolved_by_convention():
    r = read("1.234")
    assert r.value == Decimal("1.234") and r.note and "could be a fraction or a thousands group" in r.note
    assert read("1.5").note is None
    assert "more than two decimal places" in read("1.2345").note
    assert read("12,345.67").value == Decimal("12345.67") and read("12,345.67").note is None


def test_when_dot_and_comma_appear_together_the_rightmost_marks_the_decimal_point():
    assert read("1" + GRP_MARK + ar("234") + DEC_MARK + ar("56")).value == Decimal("1234.56")
    assert read("1.234,56").value == Decimal("1234.56")
    assert read("1.234,56").note is None, "two mark kinds are not ambiguous, they are positional"


@pytest.mark.parametrize("token", ["250", ar("250")])
def test_parentheses_and_the_typographic_minus_mean_negative_and_a_plus_does_not(token: str):
    assert read("(" + token + ")").sign == "NEGATIVE"
    assert read("(" + token + ")").value == Decimal("-250")
    assert read(MINUS + token).sign == "NEGATIVE" and read(MINUS + token).value == Decimal("-250")
    assert read("-" + token).value == Decimal("-250")
    assert read("+" + token).sign == "POSITIVE" and read("+" + token).value == Decimal("250")


@pytest.mark.parametrize("raw", ["", "abc", ".", "%" + AR_PERCENT])
def test_a_token_we_cannot_read_reports_no_value_and_no_sign(raw: str):
    r = read(raw)
    assert r.value is None
    assert r.sign == "UNKNOWN", "a number this code cannot read has no sign to report"
    assert r.note and "no numeric value" in r.note


def test_units_come_from_the_text_and_an_absent_unit_is_reported_as_absent():
    assert detect_unit("150", "net profit EGP 150 million") == ("EGP millions", "EGP")
    assert detect_unit("150", MILLION + " " + EGP_AR) == ("EGP millions", "EGP")
    assert detect_unit("2", "revenue rose 2 " + BILLION) == ("EGP billions", "EGP")
    assert detect_unit("5", "capital of 5 " + THOUSAND + " " + EGP_AR) == ("EGP thousands", "EGP")
    assert detect_unit("1250", "") == (None, None)
    assert detect_unit("1250", "trading volume was") == (None, None)


def test_a_usd_amount_does_not_become_an_egp_amount_because_a_scale_word_is_nearby():
    assert detect_unit("150", "net profit USD 150 million") == ("USD millions", "USD")
    assert read("150", context="USD 150 million").currency == "USD"
    assert read("150", context="USD 150 million").unit == "USD millions"
    assert read("40", context="a rise of 40").currency is None


def test_share_counts_are_their_own_unit_and_are_not_defaulted_to_pounds():
    assert detect_unit("2000000", SHARES_AR) == ("shares", None)
    assert read("2,000,000", context="issued 2,000,000 shares").unit == "shares"
    assert read("2,000,000", context="issued 2,000,000 shares").currency is None


def test_a_bare_year_in_a_period_phrase_is_flagged_but_never_dropped():
    txt = "announced profit of " + ar("1250") + " " + MILLION + " " + EGP_AR + " in " + Q1_AR + " 2026"
    found = first_numbers(txt)
    assert [str(n.value) for n in found] == ["1250", "2026"], "flagging must not delete the year either"
    assert found[0].unit == "EGP millions" and found[0].note is None
    assert found[1].note == LIKELY_YEAR_NOTE
    assert read("2026").note is None, "a year with no period phrase around it is a plain quantity"


def test_period_labels_are_labels_so_their_digits_never_become_facts():
    txt = "revenue 1,000 EGP and cost 250 EGP in Q1 2026 with 15% growth on 3,000,000 shares"
    assert [n.raw for n in first_numbers(txt)] == ["1,000", "250", "2026", "15%", "3,000,000"]
    assert [n.raw for n in first_numbers("a rise of 3.5% quarter on quarter")] == ["3.5%"]
    assert [n.raw for n in first_numbers("the 1 quarter rule and 1Q 2026")] == ["1", "2026"]
    assert [n.raw for n in first_numbers("EGP150 million")] == ["150"], "never the tail of an amount"
    assert [n.raw for n in first_numbers("2026-2025")] == ["2026", "2025"], "a range is not a negative"


def test_a_period_needs_a_label_and_exactly_one_year_and_says_why_when_it_has_not():
    assert detect_period(Q1_AR + " 2026") == ("2026-Q1", None)
    assert detect_period("the 2026 annual report") == ("2026-FY", None)
    assert detect_period("results for the first half of 2026") == ("2026-H1", None)
    assert detect_period("Q1 2025 compared with Q1 2026")[0] is None
    assert "more than one year" in detect_period("Q1 2025 compared with Q1 2026")[1]
    assert "without a year" in detect_period("results for the first half")[1]
    period, reason = detect_period("revenue in 2026 was higher")
    assert period is None and reason and "the reporting period is not stated" in reason
    assert detect_period("nothing dated here") == (None, None)


def test_a_year_printed_in_arabic_indic_digits_is_still_the_year_of_the_period():
    """The year is folded before it is matched; a filing that prints ٢٠٢٥ names the same date as 2025."""
    assert detect_period(FY_AR + " " + ar("2025")) == ("2025-FY", None)
    txt = "announced profit of " + ar("1250") + " " + MILLION + " " + EGP_AR + " in " + FY_AR + " " + ar("2025")
    found = first_numbers(txt)
    assert [str(n.value) for n in found] == ["1250", "2025"], "the year is flagged as a date, never deleted"
    assert found[0].digit_script is DigitScript.ARABIC_INDIC
    assert found[0].unit == "EGP millions"
    assert found[1].note == LIKELY_YEAR_NOTE
    assert detect_period(Q1_AR + " " + ar("2025") + " vs " + ar("2024"))[0] is None


def test_scope_checks_standalone_first_because_the_negation_contains_the_plain_word():
    assert detect_scope(STANDALONE_AR) is ReportScope.STANDALONE
    assert detect_scope("the non-consolidated parent company accounts") is ReportScope.STANDALONE
    assert detect_scope(CONSOLIDATED_AR) is ReportScope.CONSOLIDATED
    assert detect_scope("consolidated group results") is ReportScope.CONSOLIDATED
    assert detect_scope(STANDALONE_AR + " " + CONSOLIDATED_AR) is ReportScope.STANDALONE
    assert detect_scope("no scope wording at all") is ReportScope.UNKNOWN


def test_a_wrong_scope_or_period_stays_visible_beside_the_value_instead_of_inside_it():
    txt = "standalone results for Q1 2026: net profit EGP 150 million"
    assert detect_scope(txt) is ReportScope.STANDALONE
    assert detect_period(txt) == ("2026-Q1", None)
    profit = [n for n in first_numbers(txt) if n.value == Decimal("150")][0]
    assert (profit.unit, profit.currency, profit.percent, profit.note) == ("EGP millions", "EGP", False, None)


def test_first_numbers_keeps_document_order_context_and_the_limit():
    txt = "cost 250 EGP, revenue 1,000 EGP, then 15% growth and 3,000,000 shares in FY 2026"
    found = first_numbers(txt)
    assert [str(n.value) for n in found] == ["250", "1000", "15", "3000000", "2026"]
    assert found[1].currency == "EGP" and found[3].unit == "shares"
    assert found[-1].note == LIKELY_YEAR_NOTE
    assert len(first_numbers(txt, limit=2)) == 2
    assert all(isinstance(n.value, Decimal) for n in found), "money is never a float here"


def test_full_width_digits_are_folded_before_the_script_is_classified():
    full = "\uff11\uff12\uff15\uff10"
    assert read(full).value == Decimal("1250")
    assert read(full).digit_script is DigitScript.WESTERN, "NFKC folds them to ASCII first"
