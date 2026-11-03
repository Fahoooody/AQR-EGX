"""Numeric reading for extracted document text: digits, sign, unit, period and reporting scope.

Nothing here decides whether a number is true - it only reports what the text says and what script it
says it in. A wrong scope or period can pass every arithmetic identity in the codebase, so both are
carried as separate, visible fields rather than folded into the value. A separator that could be read
two ways is reported with a note instead of silently resolved by a convention, and a bare year sitting
in a period phrase is flagged rather than dropped.

A check that depends on one exact code point names it in the test as an escape, because a terminal
that renders right-to-left text in visual order is exactly where a misread character would otherwise
go unnoticed. Scales are script-neutral: the currency comes from the same text, so a USD amount
never becomes an EGP amount because a neighbouring table was labelled in pounds.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, replace
from decimal import Decimal, InvalidOperation

from egxlab.newsdoc.records import DigitScript, ReportScope

ARABIC_INDIC = "\u0660\u0661\u0662\u0663\u0664\u0665\u0666\u0667\u0668\u0669"
EXTENDED_ARABIC_INDIC = "\u06f0\u06f1\u06f2\u06f3\u06f4\u06f5\u06f6\u06f7\u06f8\u06f9"
WESTERN = "0123456789"
ARABIC_DECIMAL = "\u066b"
ARABIC_THOUSANDS = "\u066c"
ARABIC_COMMA = "\u060c"
ARABIC_PERCENT = "\u066a"
MINUS = "\u2212"
NBSP = "\u00a0"
NNBSP = "\u202f"

_DIGITS = r"0-9٠-٩۰-۹"
_SEPS = r".,،٫٬" + NBSP + NNBSP
_NUM = re.compile(r"(?<!\d)[-+\u2212]?\(?[" + _DIGITS + r"][" + _DIGITS + _SEPS + r"]*\)?%?")
_PERCENT = re.compile(r"[%\u066a]")

# Scales are script-neutral: the currency comes from the same text, so "USD 150 million" never becomes
# an EGP amount because a table happened to be labelled in pounds.
_AR_UNITS = [
    (re.compile(r"مليارات?|مليار", re.I), "billions"),
    (re.compile(r"ملايين?|مليون", re.I), "millions"),
    (re.compile(r"ألف|الف", re.I), "thousands"),
]
_EN_UNITS = [
    (re.compile(r"\bbillions?\b|\bbn\b", re.I), "billions"),
    (re.compile(r"\bmillion(s)?\b|\bm\b", re.I), "millions"),
    (re.compile(r"\bthousands?\b|\bk\b", re.I), "thousands"),
]
_CURRENCY = [
    (re.compile(r"ج\.?م|جنيه|جنيهات", re.I), "EGP"),
    (re.compile(r"\bEGP\b|E£|\bLE\b|\bpounds?\b", re.I), "EGP"),
    (re.compile(r"\bUSD\b|\bUS\$\b|U\.S\. dollars?|دولار", re.I), "USD"),
]
_SHARES = re.compile(r"سهم|أسهم|اسهم|\bshares?\b", re.I)

_PERIOD_LABELS = [
    (re.compile(r"الربع\s*الأول|الربع\s*الاول|\bQ1\b|\b1Q\b", re.I), "Q1"),
    (re.compile(r"الربع\s*الثاني|\bQ2\b|\b2Q\b", re.I), "Q2"),
    (re.compile(r"الربع\s*الثالث|\bQ3\b|\b3Q\b", re.I), "Q3"),
    (re.compile(r"الربع\s*الرابع|\bQ4\b|\b4Q\b", re.I), "Q4"),
    (re.compile(r"النصف\s*الأول|النصف\s*الاول|\bH1\b|first half", re.I), "H1"),
    (re.compile(r"النصف\s*الثاني|\bH2\b|second half", re.I), "H2"),
    (re.compile(r"السنة المالية|السنوية|العام\s*المالي|\bFY\b|full[- ]year|\bannual\b", re.I), "FY"),
]
_YEARS = re.compile(r"(?:19|20)\d{2}")
_STANDALONE = re.compile(
    r"غير\s*المجمعة|غير\s*المجمعه|القوائم\s*المستقلة|المستقلة|الشركة\s*الأم|"
    r"standalone|non[- ]consolidated|parent[- ]only|company\s*only", re.I)
_CONSOLIDATED = re.compile(r"المجمعة|المجمعه|المجموعة|consolidat|group\s*results", re.I)

LIKELY_YEAR_NOTE = ("reads as a calendar year in the same phrase as a period label, not as an amount; "
                    "confirm before using it as a fact")
_BARE_YEAR = re.compile(r"(?:19|20)\d{2}")
_Q_BEFORE = re.compile(r"(?:^|[^A-Za-z])[QqHh]$")
_Q_AFTER = re.compile(r"^[QqHh](?![A-Za-z])")


def _is_period_label_digit(left: str, right: str) -> bool:
    """True for the digit inside "Q1", "1Q" or "H2", which is a period label, not a quantity.

    Only a letter glued to the digit counts, so "1Q 2026" still yields 2026, "of 3.5% quarter" keeps
    its percentage, and "EGP150 million" keeps its whole amount rather than the tail of it.
    """
    return bool(_Q_BEFORE.search(left) or _Q_AFTER.match(right))


@dataclass(frozen=True)
class NumberReading:
    raw: str
    value: Decimal | None
    sign: str                     # POSITIVE / NEGATIVE / UNKNOWN
    digit_script: DigitScript
    unit: str | None              # what the text says, e.g. "EGP millions"; None when unstated
    currency: str | None
    percent: bool
    note: str | None = None       # why a value could not be read, or why it is ambiguous
    span: tuple[int, int] | None = None   # offsets in the text it was read from; None for a bare token


def classify_digits(text: str) -> DigitScript:
    seen = set()
    for ch in text:
        if ch in WESTERN:
            seen.add(DigitScript.WESTERN)
        elif ch in ARABIC_INDIC or ch in EXTENDED_ARABIC_INDIC:
            seen.add(DigitScript.ARABIC_INDIC)
    if not seen:
        return DigitScript.UNKNOWN
    if len(seen) > 1:
        return DigitScript.MIXED
    return next(iter(seen))


def normalize_digits(text: str) -> str:
    """Fold both Arabic digit systems to ASCII. Other characters are left exactly as they were."""
    out = []
    for ch in text:
        i = ARABIC_INDIC.find(ch)
        if i >= 0:
            out.append(WESTERN[i])
            continue
        i = EXTENDED_ARABIC_INDIC.find(ch)
        out.append(WESTERN[i] if i >= 0 else ch)
    return "".join(out)


def _grouped(parts: list[str]) -> bool:
    """True when every part after the first is a full thousands group of exactly three digits."""
    return len(parts) > 1 and all(parts) and all(len(p) == 3 for p in parts[1:])


def _clean_parts(body: str) -> tuple[str, str, str, str | None]:
    """Split one numeric token into (sign, integer part, fraction part, note), reading marks by shape.

    Both digit systems are folded first. Then a token carrying both kinds of mark uses the rightmost
    mark as the decimal one; a lone comma followed by exactly three digits is thousands grouping, while
    a lone dot followed by exactly three digits is read as a fraction but flagged, because a dotted
    three-digit group is a thousands mark in some layouts; anything else that groups in threes is
    thousands too.
    """
    core = body.strip()
    sign = ""
    if core[:1] in {"-", "+", MINUS}:
        sign = "-" if core[0] != "+" else ""
        core = core[1:]
    core = (core.replace(ARABIC_DECIMAL, ".").replace(ARABIC_THOUSANDS, ",")
            .replace(ARABIC_COMMA, ",").replace(NBSP, "").replace(NNBSP, ""))
    digits = re.sub(r"[^\d.,]", "", core)
    if not any(c.isdigit() for c in digits):
        return sign, "", "", "no digits"
    marks = [i for i, c in enumerate(digits) if c in ".,"]
    if not marks:
        return sign, digits, "", None

    dec = marks[-1]
    head, tail, mark_char = digits[:dec], digits[dec + 1:], digits[dec]

    if len({digits[i] for i in marks}) > 1:
        return sign, head.replace(",", "").replace(".", "") or "0", tail, None

    if len(marks) > 1:
        parts = digits.split(mark_char)
        if _grouped(parts) or all(len(p) == 3 for p in parts[1:]):
            return sign, digits.replace(mark_char, ""), "", None
        return sign, head.replace(",", "").replace(".", "") or "0", tail, \
            "does not group in threes; the last mark was read as the decimal one"

    if len(tail) != 3:
        return sign, head or "0", tail, ("no digits after the mark" if not tail else None)

    if mark_char == ",":
        if 1 <= len(head) <= 3:
            return sign, head + tail, "", None
        return sign, head, tail, \
            "a comma before three digits was read as a fraction because the part before it is not one group"
    return sign, head, tail, "could be a fraction or a thousands group; read as a fraction, review before use"


def looks_like_year(token: str, context: str) -> bool:
    """A bare four-digit year sitting in the same phrase as a period label is a date, not an amount.

    Both digit systems count. A filing that prints its year in Arabic-Indic digits names the same date,
    and a rule that reads only ASCII years would let it pass as an amount.
    """
    if not _BARE_YEAR.fullmatch(normalize_digits(token)):
        return False
    return any(rx.search(context) for rx, _ in _PERIOD_LABELS)


def parse_number(raw: str, *, context: str = "") -> NumberReading:
    """Read one numeric token as printed. Ambiguity is reported, never resolved by a silent convention."""
    token = unicodedata.normalize("NFKC", (raw or "").strip()).replace(NBSP, "").replace(NNBSP, "")
    script = classify_digits(token)
    percent = bool(_PERCENT.search(token))
    wrapped = token.startswith("(") and token.endswith(")")
    body = normalize_digits(token).replace("%", "").replace(ARABIC_PERCENT, "").strip().strip("()")
    sign_char, int_part, frac, reason = _clean_parts(body)
    note = None
    value: Decimal | None = None
    if not int_part and not frac:
        note = f"no numeric value in {raw!r} ({reason})"
    else:
        text = f"{int_part}.{frac}" if frac else int_part
        try:
            value = Decimal(text)
        except InvalidOperation:
            value, note = None, f"no unambiguous numeric value in {raw!r}"
    if value is None:
        sign = "UNKNOWN"
    elif sign_char == "-" or wrapped:
        sign, value = "NEGATIVE", -abs(value)
    else:
        sign = "POSITIVE"
    if value is not None and reason:
        note = f"{raw!r}: {reason}"
    if value is not None and len(frac) > 2 and not note:
        note = f"more than two decimal places in {raw!r}; kept as printed, review before use"
    if value is not None and looks_like_year(token, f"{token} {context}"):
        note = LIKELY_YEAR_NOTE
    unit, currency = detect_unit(token, context)
    window = f"{token} {context}"
    if unit is None and _SHARES.search(window):
        unit = "shares"
    return NumberReading(raw=raw, value=value, sign=sign, digit_script=script, unit=unit,
                         currency=currency, percent=percent, note=note)


def _unit_window(token: str, context: str) -> tuple[str, int, int]:
    """Put the number where it really sits.

    ``first_numbers`` hands over a slice that already contains the token, so that slice is used as it
    came: flattening it into "number then context" would place the text *before* the number after it
    and make a currency label from the previous column look nearer than the word beside the figure.
    """
    text = context or ""
    if token and token in text:
        at = text.rfind(token)
        return text, at, at + len(token)
    padded = f"{token} {text}"
    return padded, 0, len(token)


def _cue_ranks(window: str, begin: int, finish: int) -> dict:
    """Each cue kind with the gap in characters between it and the number, whichever side it is on."""
    ranks = {}

    def record(kind: str, distance: int, label: str) -> None:
        if kind not in ranks or distance < ranks[kind][0]:
            ranks[kind] = (distance, label)

    def scan(rx, label_of) -> None:
        for m in rx.finditer(window):
            if m.start() < finish and m.end() > begin:
                continue                                    # the match is the number itself
            gap = m.start() - finish if m.start() >= finish else begin - m.end()
            record(*label_of(m, gap))

    for rx, label in _CURRENCY:
        scan(rx, lambda m, gap, lab=label: ("currency", gap, lab))
    for rx, label in _AR_UNITS + _EN_UNITS:
        scan(rx, lambda m, gap, lab=label: ("scale", gap, lab))
    scan(_SHARES, lambda m, gap: ("shares", gap, "shares"))
    return ranks


def detect_unit(token: str, context: str = "") -> tuple[str | None, str | None]:
    """The unit as stated, by whichever cue sits closest to the number. Absence is reported as absence.

    Percent is checked first and is a unit of its own: a percentage is never a money amount, and
    borrowing a scale from the sentence around it would misstate it. Beyond that, proximity decides -
    a row reading "3,000,000 shares" is not a sum of pounds because the column to its left was labelled
    EGP. A scale with no currency cue nearer than anything else is reported in EGP, the currency these
    filings are denominated in, so the assumption shows up in the unit string instead of the value.
    """
    window, begin, finish = _unit_window(token, context)
    ranks = _cue_ranks(window, begin, finish)
    currency = ranks["currency"][1] if "currency" in ranks else None
    if _PERCENT.search(token):
        return "%", currency
    scale = ranks["scale"][1] if "scale" in ranks else None
    shares = "shares" in ranks
    if scale is not None and (not shares or ranks["scale"][0] <= ranks["shares"][0]):
        return f"{currency or 'EGP'} {scale}", currency or "EGP"
    if shares and (currency is None or ranks["shares"][0] <= ranks["currency"][0]):
        return "shares", None
    if currency is not None:
        return currency, currency
    return None, None


def detect_period(text: str) -> tuple[str | None, str | None]:
    """A period label plus the reason it is or is not usable: a bare year is not a period.

    Years are found after folding both Arabic digit systems, so "العام المالي ٢٠٢٥" yields the same
    "2025-FY" as the Western printing. The label itself is matched in the text as printed.
    """
    label = next((name for rx, name in _PERIOD_LABELS if rx.search(text)), None)
    distinct = sorted(set(_YEARS.findall(normalize_digits(text))))
    if label and len(distinct) == 1:
        return f"{distinct[0]}-{label}", None
    if label and len(distinct) > 1:
        return None, f"period {label} stated with more than one year in the same text ({', '.join(distinct)})"
    if label:
        return None, f"period {label} stated without a year in the same text"
    if len(distinct) == 1:
        return None, f"only a year appears ({distinct[0]}); the reporting period is not stated"
    return None, None


def detect_scope(text: str) -> ReportScope:
    """CONSOLIDATED or STANDALONE. Standalone is tested first because the negated phrase contains the plain one."""
    if _STANDALONE.search(text):
        return ReportScope.STANDALONE
    if _CONSOLIDATED.search(text):
        return ReportScope.CONSOLIDATED
    return ReportScope.UNKNOWN


def first_numbers(text: str, *, limit: int | None = 20, context_window: int = 60) -> list[NumberReading]:
    """Every quantity token in document order, each read with the text around it as context.

    ``limit=None`` returns all of them, which is what a caller that must report a denominator needs.

    Digits inside a quarter or half label are left to ``detect_period``; reading "1" out of "Q1" as a
    quantity is how a table row turns into a phantom fact. A money figure glued to its currency symbol
    ("EGP150 million") is still read whole, which is why the label is excluded by its neighbours rather
    than by a rule about what may precede a number.
    """
    out = []
    for m in _NUM.finditer(text):
        if _is_period_label_digit(text[max(0, m.start() - 3):m.start()], text[m.end():m.end() + 3]):
            continue
        ctx = text[max(0, m.start() - context_window):min(len(text), m.end() + context_window)]
        out.append(replace(parse_number(m.group(0), context=ctx), span=(m.start(), m.end())))
        if limit is not None and len(out) == limit:
            break
    return out
