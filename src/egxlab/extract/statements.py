"""Deterministic financial-statement extraction from a PDF text layer (PyMuPDF words) into `fundamentals` rows.
No model reads or computes a number. Rows are rebuilt from word coordinates; the label must match the bilingual dictionary
exactly (egxlab.lakehouse.fundamentals_labels); period columns come from dates printed in a header row on the same page;
the unit multiplier and currency come from the page (or the one value the whole document uses). Anything that cannot be
read unambiguously is refused and counted in the report, never guessed: ambiguous dd/mm vs mm/dd dates, duplicate period
columns or a single date column, a label whose statement kind differs from the page's titled statement (cash-flow
adjustment lines are not income-statement facts), unknown unit/currency/period type, clashing cells, conflicting duplicates. Pages without a text layer are listed as
IMAGE_ONLY_PAGE (no OCR). Docling's table model needs a model download, so it is not used (extraction_method is always
PYMUPDF_TEXT). `value` is the printed figure; EGP = value * unit_multiplier."""
from __future__ import annotations

import hashlib
import re
from collections import Counter
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

import pandas as pd
import pymupdf

from egxlab.extract.common import end_of_day_cairo
from egxlab.lakehouse.fundamentals_labels import LABEL_INDEX, fold, normalise_label
from egxlab.staging.core import CAIRO

SOURCE_ID = "FILING_PDF_PYMUPDF"
METHOD = "PYMUPDF_TEXT"
AVAILABILITY_DAYS = {"FY": 90}  # EGX filing deadlines: annual 90 days, every other period 45 days after period end
AVAILABILITY_DAYS_OTHER = 45
AVAILABILITY_RULE = (f"issue date on the cover when it is on/after period end, else period end + FY {AVAILABILITY_DAYS['FY']} days / "
                     f"any other period {AVAILABILITY_DAYS_OTHER} days (flag AVAILABILITY_ASSUMED), 00:00 Africa/Cairo")
IDENTITY_TOLERANCE = Decimal("0.005")
COLUMNS = ["source_id", "isin", "ticker", "fiscal_period_end", "period_type", "statement", "line_item", "value", "currency",
           "unit_multiplier", "consolidated", "document_sha256", "page", "source_label", "extraction_method", "check_status",
           "source_flags", "available_at", "observed_at"]

_DIG = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_NUM = re.compile(r"^\(?[-−]?\d[\d,.٬٫،]*[-−]?\)?$")
_GROUP = re.compile(r"^\d{3}\)?$")
_MONTHS = {m: i for i, names in enumerate([
    "january jan يناير", "february feb فبراير", "march mar مارس", "april apr ابريل", "may مايو", "june jun يونيو يونيه",
    "july jul يوليو يوليه", "august aug اغسطس", "september sep sept سبتمبر", "october oct اكتوبر", "november nov نوفمبر",
    "december dec ديسمبر"], 1) for m in names.split()}
_MON = "|".join(sorted(_MONTHS, key=len, reverse=True))
_DATE_PATTERNS = [  # (regex, how to read the groups); applied in this order, overlaps with an earlier hit are dropped
    (re.compile(rf"(\d{{1,2}})\s*({_MON})\.?,?\s*(\d{{4}})"), "dmy"),
    (re.compile(rf"({_MON})\.?\s*(\d{{1,2}})(?:st|nd|rd|th)?,?\s*(\d{{4}})"), "mdy"),
    (re.compile(rf"(\d{{4}})\s*({_MON})\s*(\d{{1,2}})"), "ymd"),
    (re.compile(r"(\d{4})[/.\-](\d{1,2})[/.\-](\d{1,2})"), "ymd_num"),
    (re.compile(r"(?<!\d)(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})"), "num"),
]
_UNIT_K = re.compile(fold(r"in thousands?|thousands? of|\(thousands?\)|\(000'?s?\)|['’]000|\b(?:egp|l\.?e\.?)\s*000|بالالف|بالاف|الف جنيه"))
_UNIT_M = re.compile(fold(r"in millions?|millions? of|\(millions?\)|بالمليون|مليون جنيه"))
_UNIT_B = re.compile(fold(r"in billions?|billions? of|\(billions?\)|بالمليار|مليار جنيه"))
_CCY_EGP = re.compile(r"\begp\b|\bl\.\s?e\b|egyptian pound|جنيه")
_CCY_OTHER = re.compile(r"\busd\b|us dollar|u\.s\. dollar|دولار")
_CONSOL = re.compile(fold(r"consolidated|المجمعه|المجمعة|المجمع\b"))
_SEPARATE = re.compile(fold(r"standalone|stand-alone|separate financial|المستقله|المستقلة|المنفصله|المنفصلة"))
_PERIOD_PHRASES = {  # period category -> phrases (folded when compiled)
    "FY": r"year ended|for the year|financial year|annual|للسنه الماليه|السنه المنتهيه|للسنه المنتهيه|سنويه|عن السنه",
    "H1": r"six months|6 months|سته اشهر|ستة أشهر",
    "9M": r"nine months|9 months|تسعه اشهر|تسعة أشهر",
    "Q": r"three months|3 months|ثلاثه اشهر|ثلاثة أشهر",
}
_PERIOD_RE = {k: re.compile(fold(v)) for k, v in _PERIOD_PHRASES.items()}
_STATEMENT_TITLES = {  # a page is a statement page only when exactly one of these kinds is named in its text
    "BS": r"balance sheet|financial position|المركز المالي|الميزانيه",
    "IS": r"income statement|statement of income|profit or loss|comprehensive income|قائمه الدخل|الارباح او الخسائر",
    "CF": r"cash flows?|التدفقات النقديه",
}
_STATEMENT_RE = {k: re.compile(fold(v)) for k, v in _STATEMENT_TITLES.items()}
_NOTES_PAGE = re.compile(fold(r"notes to the|notes to consolidated|notes to separate|الايضاحات المتممه|ايضاحات متممه|الايضاحات الماليه"))
_ISSUE = re.compile(fold(r"date of issue|تاريخ الاصدار|تاريخ الإصدار"))
_NAME_DROP = re.compile(r"\bs\s?a\s?e\b")


def parse_number(text: str) -> Decimal | None:
    """Printed figure -> Decimal. Parentheses, a leading or trailing minus are negative; Arabic-Indic digits and , ٬ ، space
    are thousands separators and must make groups of 3 ('1,23', '12,5' are refused); ٫ is the decimal point. Anything else
    (dashes, '1.234' that could be either, letters) is None."""
    s = text.translate(_DIG).replace(" ", "")
    neg = s.startswith("(") or s[:1] in "-−" or s.rstrip(")")[-1:] in "-−"
    s = s.strip("()-−").replace("٬", ",").replace("،", ",").replace("٫", ".")
    if "," in s and not re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", s):
        return None
    s = s.replace(",", "")
    if not re.fullmatch(r"\d+(\.\d+)?", s) or re.fullmatch(r"\d{1,3}\.\d{3}", text.translate(_DIG).strip("()-− ")):
        return None
    try:
        v = Decimal(s)
    except InvalidOperation:
        return None
    return -v if neg else v


def find_dates(text: str) -> list[tuple[int, int, date | None]]:
    """(start, end, date) for each calendar date in `text`; date is None when dd/mm vs mm/dd cannot be told apart."""
    t, hits = fold(text.translate(_DIG)).casefold(), []
    for rx, kind in _DATE_PATTERNS:
        for m in rx.finditer(t):
            if any(m.start() < e and s < m.end() for s, e, _ in hits):
                continue
            g = m.groups()
            try:
                if kind == "dmy":
                    d = date(int(g[2]), _MONTHS[g[1]], int(g[0]))
                elif kind == "mdy":
                    d = date(int(g[2]), _MONTHS[g[0]], int(g[1]))
                elif kind == "ymd":
                    d = date(int(g[0]), _MONTHS[g[1]], int(g[2]))
                elif kind == "ymd_num":
                    d = date(int(g[0]), int(g[1]), int(g[2]))
                else:
                    a, b, y = int(g[0]), int(g[1]), int(g[2])
                    d = date(y, b, a) if a > 12 else date(y, a, b) if b > 12 else None
                    if d is None and a == b:
                        d = date(y, a, b)
            except ValueError:
                continue
            hits.append((m.start(), m.end(), d))
    return sorted(hits)


def assumed_available_at(period_end: date, period_type: str) -> datetime:
    days = AVAILABILITY_DAYS.get(period_type, AVAILABILITY_DAYS_OTHER)
    return datetime.combine(period_end + timedelta(days=days), time(0, 0), CAIRO).astimezone(timezone.utc)


def _name_key(s: str) -> str:
    return " ".join(_NAME_DROP.sub(" ", re.sub(r"[^\w\s]", " ", fold(s).casefold())).split())


def _label_variants(words: list[str]) -> set[str]:
    """Reading order left-to-right and right-to-left, each also with the letters of every word reversed (a visual-order
    text layer). Matching stays exact against the dictionary, so extra variants cannot produce a fuzzy hit."""
    return {" ".join(w) for w in (words, words[::-1])} | {" ".join(x[::-1] for x in w) for w in (words, words[::-1])}


def _rows(words) -> list[list[tuple[float, float, str]]]:
    rows: list[list] = []
    for x0, y0, x1, y1, t, *_ in sorted(words, key=lambda w: ((w[1] + w[3]) / 2, w[0])):
        ym = (y0 + y1) / 2
        if rows and abs(rows[-1][0] - ym) <= 3:
            rows[-1][1].append((x0, x1, t))
        else:
            rows.append([ym, [(x0, x1, t)]])
    return [sorted(r[1]) for r in rows]


def _tokens(row) -> list[list]:
    """[x0, x1, raw, translated] with '(' + number and 3-digit thousands groups (tight gap) merged into one token."""
    toks: list[list] = []
    for x0, x1, t in row:
        s = t.translate(_DIG)
        if toks and toks[-1][3] == "(" and _NUM.match("(" + s):
            p = toks.pop()
            toks.append([p[0], x1, p[2] + t, "(" + s])
        elif toks and _NUM.match(toks[-1][3]) and _GROUP.match(s) and x0 - toks[-1][1] < 3.5 and not toks[-1][3].endswith(")"):
            p = toks[-1]
            toks[-1] = [p[0], x1, p[2] + " " + t, p[3] + s]
        else:
            toks.append([x0, x1, t, s])
    return toks


_PERIOD_SPAN_DAYS: dict[str, tuple[int, int]] = {
    "Q1": (75, 105),
    "Q2": (75, 105),
    "Q3": (75, 105),
    "Q4": (75, 105),
    "H1": (165, 195),
    "9M": (255, 290),
    "FY": (345, 380),
}
_SPAN_RE = re.compile(fold(r"(?:from|للفتره من|من)\s+.+?\s+(?:to|ended|حتى|الى)\s+"))


def verify_reporting_period(period_type: str, period_start: date, period_end: date) -> tuple[bool, str | None]:
    """Verify explicit [period_start, period_end] duration matches the declared ``period_type``."""
    if period_end < period_start:
        return False, "PERIOD_SPAN_MISMATCH:inverted"
    days = (period_end - period_start).days + 1
    pt = str(period_type or "").strip().upper()
    bounds = _PERIOD_SPAN_DAYS.get(pt)
    if bounds is None:
        return False, f"PERIOD_TYPE_UNKNOWN:{period_type!r}"
    lo, hi = bounds
    if not (lo <= days <= hi):
        return False, f"PERIOD_SPAN_MISMATCH:{period_type}={days}d_outside_{lo}..{hi}"
    return True, None


def _page_explicit_period_spans(rows) -> list[tuple[date, date]]:
    spans: list[tuple[date, date]] = []
    texts = [" ".join(w[2] for w in r) for r in rows]
    for idx, txt in enumerate(texts):
        low = fold(txt.translate(_DIG)).casefold()
        if not _SPAN_RE.search(low):
            continue
        ds = [d for _, _, d in find_dates(txt) if d is not None]
        if len(ds) >= 2 and len(ds) % 2 == 0:
            for j in range(0, len(ds), 2):
                if ds[j] < ds[j + 1] and (ds[j], ds[j + 1]) not in spans:
                    spans.append((ds[j], ds[j + 1]))
        elif idx + 1 < len(texts):
            # Fallback for a span whose end date wraps onto the immediately following row
            combined = f"{txt} {texts[idx + 1]}"
            ds_comb = [d for _, _, d in find_dates(combined) if d is not None]
            if len(ds_comb) >= 2 and ds_comb[0] < ds_comb[1] and (ds_comb[0], ds_comb[1]) not in spans:
                spans.append((ds_comb[0], ds_comb[1]))
    return spans


def extract_statement_facts(pdf_path, securities: pd.DataFrame | None = None) -> tuple[pd.DataFrame, dict]:
    """-> (facts with exactly the `fundamentals` data columns, report). `securities` (isin, ticker, name) matches the company."""
    path = Path(pdf_path)
    raw = path.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    observed = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)
    refused: Counter = Counter()
    report = {"document": path.name, "sha256": sha, "pages": 0, "image_only_pages": [], "garbled_pages": [], "company": None,
              "isin": None, "periods": [], "facts": 0, "identity": {}, "refused": {},
              "availability_rule": AVAILABILITY_RULE}
    pages = []  # per page: dict(page, rows, text, unit, ccy, cats, cons)
    with pymupdf.open(stream=raw, filetype="pdf") as doc:
        report["pages"] = len(doc)
        for i, pg in enumerate(doc, 1):
            words = pg.get_text("words")
            joined = " ".join(w[4] for w in words)
            if not joined.strip():
                report["image_only_pages"].append(i)
                continue
            if sum(c == "�" or (ord(c) < 32 and c not in "\t\n\r") for c in joined) > 0.1 * len(joined):
                report["garbled_pages"].append(i)
                continue
            pages.append({"page": i, "rows": _rows(words), "text": fold(joined.translate(_DIG)).casefold()})
    for p in pages:
        t = p["text"]
        k, m, b = bool(_UNIT_K.search(t)), bool(_UNIT_M.search(t)), bool(_UNIT_B.search(t))
        unit_hits = int(k) + int(m) + int(b)
        p["unit"] = 1000 if k and unit_hits == 1 else 10**6 if m and unit_hits == 1 else 10**9 if b and unit_hits == 1 else None
        p["unit_clash"] = unit_hits > 1
        p["spans"] = _page_explicit_period_spans(p["rows"])
        p["ccy"] = "EGP" if _CCY_EGP.search(t) and not _CCY_OTHER.search(t) else None
        cats = {c for c, rx in _PERIOD_RE.items() if rx.search(t)}
        p["cats"] = cats
        c, s = bool(_CONSOL.search(t)), bool(_SEPARATE.search(t))
        kinds = [k for k, rx in _STATEMENT_RE.items() if rx.search(t)]
        p["kind"] = kinds[0] if len(kinds) == 1 and not _NOTES_PAGE.search(t) else None  # note tables are not statements
        p["cons"] = True if c and not s else False if s and not c else None
    doc_units = {p["unit"] for p in pages if p["unit"]}
    doc_cats = {c for p in pages for c in p["cats"]}
    issue = _issue_date(pages[:3])
    isin, ticker, company = _company(pages[:5], securities)
    report.update(company=company, isin=isin)
    facts = []
    for p in pages:
        unit, unit_flag = p["unit"], ""
        if unit is None and not p["unit_clash"]:
            if not doc_units:
                unit, unit_flag = 1, "UNIT_FULL_ASSUMED_FROM_CURRENCY_LABEL"
            elif len(doc_units) == 1:
                unit, unit_flag = next(iter(doc_units)), "UNIT_FROM_DOCUMENT"
        cat = next(iter(p["cats"])) if len(p["cats"]) == 1 else None
        cat_flag = ""
        if not p["cats"] and len(doc_cats) == 1:
            cat, cat_flag = next(iter(doc_cats)), "PERIOD_TYPE_FROM_DOCUMENT"
        header = None
        for row in (_tokens(r) for r in p["rows"]):
            text = " ".join(t[2] for t in row)
            dates = find_dates(text)
            nums = [(t, parse_number(t[3])) for t in row if _NUM.match(t[3])]
            label_words = [t[2] for t in row if not _NUM.match(t[3]) and re.search(r"[^\W\d_]", t[3])]
            hit = {LABEL_INDEX.get(normalise_label(c)) for c in _label_variants(label_words)} - {None}
            if dates and not hit:
                header = _header(row, dates)
                if header is None:
                    refused["DATE_AMBIGUOUS"] += 1
                continue
            if dates or not label_words or not nums or len(hit) != 1:
                continue
            statement, item = hit.pop()
            if p["kind"] != statement:
                refused["STATEMENT_TYPE_MISMATCH_OR_UNKNOWN"] += 1
            elif header is None or len(header) < 2:
                refused["NO_PERIOD_COLUMNS_OR_SINGLE_DATE"] += 1
            elif p["ccy"] is None:
                refused["CURRENCY_UNKNOWN"] += 1
            elif unit is None:
                refused["UNIT_UNKNOWN"] += 1
            elif cat is None:
                refused["PERIOD_TYPE_UNKNOWN"] += 1
            elif len({d for _, d in header}) < len(header):
                refused["DUPLICATE_PERIOD_COLUMNS"] += 1
            else:
                cells = _assign(nums, header)
                if cells is None:
                    refused["COLUMN_CLASH_OR_UNREAD_CELL"] += 1
                for d, (tok, v) in (cells or {}).items():
                    facts.append({"fiscal_period_end": d, "cat": cat, "main": max(hd for _, hd in header), "statement": statement,
                                  "line_item": item, "value": v, "unit_multiplier": unit, "consolidated": p["cons"],
                                  "page": p["page"], "source_label": text, "page_spans": p.get("spans") or [],
                                  "flags": [f for f in (unit_flag, cat_flag) if f]})
    main_end = max((f["main"] for f in facts), default=None)
    main_types = {f["period_type"] for f in _label_periods([dict(f) for f in facts if f["fiscal_period_end"] == main_end], Counter())}
    facts = _label_periods(facts, refused)
    facts = _verify_fact_spans(facts, refused)
    facts = _dedupe(facts, refused)
    _identity(facts, report)
    # Every column became public when this filing did, so the filing's own latest period dates them all: a prior-year
    # comparative printed here was not readable (from this document) a year earlier.
    issued = bool(issue and main_end and issue >= main_end)
    assumed = max((assumed_available_at(main_end, t) for t in main_types or {"FY"}), default=None) if main_end else None
    out = []
    for f in facts:
        flags = list(f.pop("flags"))
        avail = end_of_day_cairo(issue).astimezone(timezone.utc) if issued else assumed
        if not issued:
            flags.append("AVAILABILITY_ASSUMED")
        out.append({"source_id": SOURCE_ID, "isin": isin, "ticker": ticker, "currency": "EGP", "document_sha256": sha,
                    "extraction_method": METHOD, "available_at": avail, "observed_at": observed,
                    "source_flags": ",".join(flags + ([] if isin else ["ISIN_UNMATCHED"])) or None, **f})
    df = pd.DataFrame(out, columns=COLUMNS)
    report.update(facts=len(df), refused=dict(refused),
                  periods=sorted({f"{r.fiscal_period_end}/{r.period_type}" for r in df.itertuples()}))
    return df, report


def _header(row, dates):
    """[(x_center, date)] for one header row; None if any date in it is ambiguous (dd/mm vs mm/dd)."""
    if any(d is None for _, _, d in dates):
        return None
    out, pos = [], 0
    spans = []
    for x0, x1, raw, _ in row:
        n = len(fold(raw.translate(_DIG)))
        spans.append((pos, pos + n, (x0 + x1) / 2))
        pos += n + 1
    for a, b, d in dates:
        xs = [c for s, e, c in spans if s < b and a < e]
        out.append((sum(xs) / len(xs), d))
    return out


def _assign(nums, header):
    """date -> (token, value) by nearest header column within half the column spacing (cells outside are note references or
    other columns and are ignored); two cells on one column, or an unreadable cell inside a column, -> None."""
    cells = {}
    xs = sorted(x for x, _ in header)
    tol = min(b - a for a, b in zip(xs, xs[1:])) / 2
    for tok, v in nums:
        x = (tok[0] + tok[1]) / 2
        xd, d = min(((abs(x - hx), hd) for hx, hd in header), key=lambda z: z[0])
        if xd > tol:
            continue
        if v is None or d in cells:
            return None
        cells[d] = (tok, v)
    return cells or None


_PTYPE_BY_MONTHS_AFTER_FY_START = {"Q": {3: "Q1", 6: "Q2", 9: "Q3", 12: "Q4"}, "H1": {6: "H1"}, "9M": {9: "9M"}, "FY": {12: "FY"}}


def _label_periods(facts, refused):
    """period_type from each column's own date. The financial-year-end month is the document's own (its annual columns), else
    December (CALENDAR_FY_ASSUMED). A balance-sheet column other than the page's main date that falls on a year end is `FY`
    (the comparative balance). Q1/H1/9M/FY must end in the month their category implies, else the fact is refused and counted."""
    fy_dates = [f["fiscal_period_end"] for f in facts if f["cat"] == "FY"]
    fy_month, assumed = (max(fy_dates).month, False) if fy_dates else (12, True)
    out = []
    for f in facts:
        cat, d, main = f.pop("cat"), f["fiscal_period_end"], f.pop("main")
        rel = (d.month - fy_month) % 12 or 12  # months after the year end; 12 = the year end itself
        ptype = "FY" if f["statement"] == "BS" and d != main and rel == 12 else _PTYPE_BY_MONTHS_AFTER_FY_START[cat].get(rel)
        if ptype is None:
            refused["QUARTER_NEEDS_CALENDAR_MONTH" if cat == "Q" else "PERIOD_END_MONTH_MISMATCH"] += 1
            continue
        f["period_type"] = ptype
        f["flags"] = f["flags"] + (["CALENDAR_FY_ASSUMED"] if assumed and cat != "FY" else [])
        out.append(f)
    return out


def _verify_fact_spans(facts, refused):
    out = []
    for f in facts:
        spans = f.pop("page_spans", None) or []
        pend = f["fiscal_period_end"]
        matching = [sp for sp in spans if sp[1] == pend]
        if matching and any(not verify_reporting_period(f["period_type"], sp[0], sp[1])[0] for sp in matching):
            refused["PERIOD_SPAN_MISMATCH"] += 1
            continue
        out.append(f)
    return out


def _dedupe(facts, refused):
    groups: dict[tuple, list] = {}
    for f in facts:
        groups.setdefault((f["fiscal_period_end"], f["period_type"], f["consolidated"], f["line_item"]), []).append(f)
    out = []
    for g in groups.values():
        if len({f["value"] * f["unit_multiplier"] for f in g}) > 1:
            refused["CONFLICTING_DUPLICATE"] += len(g)
        else:
            out.append(min(g, key=lambda f: f["page"]))
    return sorted(out, key=lambda f: (f["fiscal_period_end"], f["period_type"], f["page"], f["line_item"]))


def _identity(facts, report):
    """assets = liabilities + equity within 0.5% of assets, per (period end, consolidated): the balance sheet facts are stamped
    IDENTITY_CHECKED/FAILED and every other fact of that period and scope PERIOD_IDENTITY_CHECKED/FAILED. No balance sheet
    to test -> UNCHECKED."""
    groups: dict[tuple, dict] = {}
    for f in facts:
        if f["statement"] == "BS":
            groups.setdefault((f["fiscal_period_end"], f["consolidated"]), {})[f["line_item"]] = f["value"] * f["unit_multiplier"]
    status = {}
    for k, v in groups.items():
        if {"total_assets", "total_liabilities", "total_equity"} <= v.keys():
            gap = abs(v["total_assets"] - (v["total_liabilities"] + v["total_equity"]))
            status[k] = "IDENTITY_CHECKED" if v["total_assets"] != 0 and gap <= IDENTITY_TOLERANCE * abs(v["total_assets"]) else "IDENTITY_FAILED"
    for f in facts:
        st = status.get((f["fiscal_period_end"], f["consolidated"]))
        f["check_status"] = "UNCHECKED" if st is None else st if f["statement"] == "BS" else "PERIOD_" + st
    report["identity"] = {"checked": sum(s == "IDENTITY_CHECKED" for s in status.values()),
                          "failed": sum(s == "IDENTITY_FAILED" for s in status.values()), "unchecked_groups": len(groups) - len(status)}


def _issue_date(pages) -> date | None:
    for p in pages:
        for row in p["rows"]:
            text = " ".join(w[2] for w in row)
            m = _ISSUE.search(fold(text).casefold())
            if m:
                ds = [d for _, _, d in find_dates(text) if d]
                if ds:
                    return ds[0]
    return None


def _company(pages, securities):
    """Company by exact normalised-name match of a first-pages row against the security master (one ISIN only)."""
    if securities is None:
        return None, None, None
    names = securities.dropna(subset=["name", "isin"]).assign(k=lambda x: x["name"].map(_name_key))
    found = set()
    for p in pages:
        for row in p["rows"]:
            k = _name_key(" ".join(w[2] for w in row))
            if k:
                found.update(names.loc[names["k"] == k, "isin"])
    if len(found) != 1:
        return None, None, None
    r = names[names["isin"] == next(iter(found))].iloc[0]
    return r["isin"], r.get("ticker"), r["name"]
