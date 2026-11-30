"""Stage tables from the supported owner-downloaded EGX bulletin layouts."""

from __future__ import annotations

import argparse
from datetime import date, datetime, timezone
from decimal import Decimal
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from unicodedata import normalize

import pymupdf

from egxlab.extract.common import CAIRO, ExtractError

_SCHEMA = "egx-bulletin-staging/v1"
_INSIDER_TITLE = re.compile(
    r"Trading of Insiders, Major Shareholders & Their Related Parties on Listed "
    r"Companies: Trading Session (\d{2}/\d{2}/\d{4})"
)
_INSIDER_COLUMNS = ["Company Name", "Position", "Transaction", "Volume"]
_POSITIONS = {
    "Insider", "Major Shareholder", "related parties for insider",
    "related parties for Major Shareholder",
}
_NUMBER = re.compile(r"-?(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?")
_INDEX_COLUMNS = ("التغير", "الإغلاق", "أقل قيمة", "أعلى قيمة", "الفتح", "المؤشر")
_TOTAL_COLUMNS = ("عدد العمليات", "حجم التداولات", "القيمة بالجنيه مصرى")
_FLOW_METRICS = ("net_buy", "buy_plus_sell", "sell", "buy")
_FLOW_COLUMNS = ("صافي شراء", "شراء + بيع", "بيع", "شراء")
_FLOW_SCOPES = {
    "الأسهم المقيدة شاملة الصفقات": "listed_equities_including_deals",
    "السندات / أذون": "bonds_and_bills",
    "خارج المقصورة": "over_the_counter",
    "الأسهم المقيدة شامل الصفقات و السندات والأذون و خارج المقصورة": "combined_report_scope",
}
_NATIONALITIES = {
    "مصريون": "egyptian", "العرب": "arab", "عرب": "arab",
    "الأجانب": "foreign", "اجانب": "foreign", "الإجمالي": "total",
}
_DAILY_SESSION = re.compile(r"(\d{4}/\d{2}/\d{2})\s*:\s*تاريخ الجلسة")
_DAILY_CLOCK = re.compile(r"([مص])\s*(\d{2}:\d{2}:\d{2})\s+(\d{4}/\d{2}/\d{2})\s+إصدار")
_EQUITY_COLUMNS = {
    9: "بالورقة حجم التداول", 10: "%", 11: "بالجنيه قيمة التداول",
    13: "إغلاق", 14: "ادني سعر", 15: "اعلي سعر", 16: "فتح",
    17: "العملة", 18: "الورقة المالية", 19: "#",
}


def _text(cell: str | None) -> str:
    return " ".join((cell or "").split())


def _rtl(cell: str | None) -> str:
    # The supported daily report stores Arabic table cells in visual order.
    return _text(normalize("NFKC", (cell or "")[::-1]))


def _number(cell: str | None, *, percent: bool = False) -> str | None:
    value = _text(cell)
    if not value:
        return None
    if percent:
        if not value.endswith("%"):
            raise ExtractError(f"missing percent unit: {value!r}")
        value = value[:-1]
    if value.startswith("(") and value.endswith(")"):
        value = "-" + value[1:-1]
    if not _NUMBER.fullmatch(value):
        raise ExtractError(f"invalid numeric cell: {value!r}")
    return format(Decimal(value.replace(",", "")), "f")


def _quantity(cell: str | None) -> int:
    value = _number(cell)
    if value is None or not value.isdigit():
        raise ExtractError(f"expected an unsigned integer: {cell!r}")
    return int(value)


def _session(cell: str, fmt: str = "%d/%m/%Y") -> date:
    return datetime.strptime(cell.strip(), fmt).date()


def _tables(page: pymupdf.Page, width: int):
    for table_no, table in enumerate(page.find_tables().tables, 1):
        if table.col_count == width:
            yield table_no, table.extract()


def _only(items, section: str):
    matches = list(items)
    if len(matches) != 1:
        raise ExtractError(f"expected exactly one {section} table, found {len(matches)}")
    return matches[0]


def _location(page: pymupdf.Page, table: int, row: int) -> dict:
    return {"pdf_page": page.number + 1, "extracted_table": table, "table_row": row}


def _insiders(doc: pymupdf.Document, table_no: int, first_rows: list[list[str | None]]) -> dict:
    title = _INSIDER_TITLE.fullmatch(_text(first_rows[0][0]))
    if title is None or [_text(v) for v in first_rows[1]] != _INSIDER_COLUMNS:
        raise ExtractError("unrecognized insider heading")
    records = []
    for page in doc:
        number, rows = (table_no, first_rows) if page.number == 0 else _only(
            _tables(page, 4), "insider continuation"
        )
        page_start = len(records)
        for row_no, row in enumerate(rows, 1):
            cells = [_text(v) for v in row]
            if not any(cells) or cells == _INSIDER_COLUMNS or (page.number == 0 and row_no == 1):
                continue
            company, position, side, volume = cells
            if not company or position not in _POSITIONS or side not in {"Buy", "Sell"}:
                raise ExtractError(f"unrecognized insider row on page {page.number + 1}: {cells!r}")
            shares = _quantity(volume)
            if shares == 0:
                raise ExtractError("an insider transaction must report a positive share count")
            records.append({
                **_location(page, number, row_no), "reported_company": company,
                "position": position, "side": side.lower(), "shares": shares, "isin": None,
            })
        if len(records) == page_start:
            raise ExtractError(f"no insider transactions on page {page.number + 1}")
    return {
        "document_type": "insider_trades",
        "session_date": _session(title[1]).isoformat(),
        "reported_issue_at": None,
        "tables": {"insider_trades": records},
    }


def _indexes(page: pymupdf.Page) -> list[dict]:
    table_no, rows = _only(
        ((n, rows) for n, rows in _tables(page, 6)
         if tuple(_rtl(c) for c in rows[0]) == _INDEX_COLUMNS),
        "index",
    )
    records = []
    for row_no, (change, close, low, high, opened, label) in enumerate(rows[1:], 2):
        if not _text(label) or not _text(close):
            raise ExtractError("missing label or close in index row")
        records.append({
            **_location(page, table_no, row_no), "reported_index_label": _text(label),
            "open": _number(opened), "high": _number(high), "low": _number(low),
            "close": _number(close), "change_pct": _number(change, percent=True),
        })
    return records


def _totals(page: pymupdf.Page, session: date) -> list[dict]:
    table_no, rows = _only(
        ((n, rows) for n, rows in _tables(page, 7)
         if len(rows) > 2 and tuple(_rtl(c) for c in rows[1][:3]) == _TOTAL_COLUMNS
         and tuple(_rtl(c) for c in rows[1][3:6]) == _TOTAL_COLUMNS and _rtl(rows[1][6]) == "الأسواق"),
        "market totals",
    )
    previous, current = (_session(_text(rows[0][i])) for i in (0, 3))
    if current != session or previous >= session:
        raise ExtractError("market totals dates do not match the report")
    records = []
    for row_no, row in enumerate(rows[2:], 3):
        if not _text(row[6]):
            raise ExtractError("missing market totals scope label")
        for offset, day in ((0, previous), (3, current)):
            trades, quantity, turnover = row[offset:offset + 3]
            records.append({
                **_location(page, table_no, row_no), "session_date": day.isoformat(),
                "reported_market_label": _text(row[6]), "trade_count": _quantity(trades),
                "reported_quantity": _quantity(quantity), "turnover_egp": _number(turnover),
            })
    return records


def _flows(page: pymupdf.Page) -> list[dict]:
    if "بالمليون جنيه" not in normalize("NFKC", page.get_text()):
        raise ExtractError("investor-flow unit missing")
    table_no, rows = _only(
        ((n, rows) for n, rows in _tables(page, 13)
         if len(rows) >= 7 and _rtl(rows[0][9]) in _FLOW_SCOPES),
        "investor flows",
    )
    # Left to right in the extracted layout: institutions, individuals, nationality.
    metric_columns = (0, 1, 2, 3, 4, 5, 7, 8)
    records = []
    scopes = set()
    if len(rows) % 7:
        raise ExtractError("incomplete investor-flow scope")
    for offset in range(0, len(rows), 7):
        scope = _only(
            (_FLOW_SCOPES[label] for cell in rows[offset]
             if (label := _rtl(cell)) in _FLOW_SCOPES),
            "investor-flow scope label",
        )
        if scope in scopes:
            raise ExtractError("duplicate investor-flow scope")
        scopes.add(scope)
        header = tuple(_rtl(rows[offset + 2][column]) for column in metric_columns)
        if header != _FLOW_COLUMNS * 2 or _rtl(rows[offset + 2][11]) != "الجنسيات":
            raise ExtractError("unexpected investor-flow column labels")
        groups = _rtl(rows[offset + 1][0]), _rtl(rows[offset + 1][4])
        if groups not in {("مؤسسات", "أفراد"), ("أفراد مؤسسات", "")}:
            raise ExtractError("unexpected investor-flow trader groups")
        seen = set()
        for row_no, row in enumerate(rows[offset + 3:offset + 7], offset + 4):
            nationality = _NATIONALITIES.get(_rtl(row[11]))
            if nationality is None or nationality in seen:
                raise ExtractError("unrecognized or duplicate investor nationality")
            seen.add(nationality)
            for category, columns in (("institution", metric_columns[:4]), ("individual", metric_columns[4:])):
                values = {metric: _number(row[column]) for metric, column in zip(_FLOW_METRICS, columns, strict=True)}
                records.append({
                    **_location(page, table_no, row_no), "market_scope": scope,
                    "nationality": nationality, "trader_category": category, "unit": "EGP_million",
                    **values,
                })
    if scopes != set(_FLOW_SCOPES.values()):
        raise ExtractError("missing investor-flow scope")
    return records


def _equities(doc: pymupdf.Document, first_page: int, end_page: int, market: str) -> list[dict]:
    records = []
    for page_no in range(first_page, end_page):
        page = doc[page_no]
        if page_no > first_page and "تاريخ الجلسة" in normalize("NFKC", page.get_text()):
            raise ExtractError(f"unexpected dated title on {market} continuation page {page.number + 1}")
        table_no, rows = _only(
            ((n, rows) for n, rows in _tables(page, 20)
             if all(_rtl(rows[0][i]) == label for i, label in _EQUITY_COLUMNS.items())
             and _rtl(rows[0][12]) in {"التغير %", "تغير %"}),
            market,
        )
        for row_no, row in enumerate(rows[1:], 2):
            rank = _quantity(row[19])
            currency, label = _text(row[17]), _text(row[18])
            if rank != len(records) + 1 or not re.fullmatch(r"[A-Z]{3}", currency) or not label:
                raise ExtractError(f"invalid {market} identity or sequence on page {page.number + 1}")
            records.append({
                **_location(page, table_no, row_no), "market": market, "report_rank": rank,
                "reported_security_label": label, "isin": None, "quote_currency": currency,
                "transaction_scope": "excluding_deals",
                "open": _number(row[16]), "high": _number(row[15]), "low": _number(row[14]),
                "close": _number(row[13]), "change_pct": _number(row[12]),
                "turnover_egp": _number(row[11]), "volume": _quantity(row[9]),
            })
    if not records:
        raise ExtractError(f"empty {market} table")
    return records


def _daily_header(page: pymupdf.Page, session: date) -> datetime:
    first_lines = normalize("NFKC", page.get_text()).splitlines()[:2]
    heading = _DAILY_SESSION.search(first_lines[0]) if first_lines else None
    if heading is None or _session(heading[1], "%Y/%m/%d") != session:
        raise ExtractError(f"daily report session header mismatch on page {page.number + 1}")
    issue = _DAILY_CLOCK.search(first_lines[1]) if len(first_lines) == 2 else None
    if issue is None:
        raise ExtractError(f"missing issue time on page {page.number + 1}")
    return datetime.strptime(
        f"{issue[3]} {issue[2]} " + {"ص": "AM", "م": "PM"}[issue[1]], "%Y/%m/%d %I:%M:%S %p"
    ).replace(tzinfo=CAIRO)


def _daily(doc: pymupdf.Document) -> dict:
    if len(doc) < 17:
        raise ExtractError("unrecognized daily report length")
    session = _session(doc[0].get_text())
    issue_at = _daily_header(doc[2], session)
    for i in (4, 5, 14, 15):
        if _daily_header(doc[i], session).date() != issue_at.date():
            raise ExtractError(f"issue date mismatch on page {i + 1}")
    for i, section in ((14, "سوق الشركات الصغيرة والمتوسطة"), (15, "السوق الرئيسي")):
        heading = normalize("NFKC", doc[i].get_text())
        if section not in heading or "بدون الصفقات" not in heading:
            raise ExtractError(f"missing equity section boundary on page {i + 1}")
    # The special list uses a different layout with sector P/E. Every earlier
    # page in the main equity section must contain a valid continuation table.
    main_end = next((
        i for i in range(16, len(doc))
        if "Sector\nP/E" in doc[i].get_text()
    ), None)
    if main_end is None:
        raise ExtractError("missing end of the main equity section")
    return {
        "document_type": "daily_market_report",
        "session_date": session.isoformat(),
        "reported_issue_at": issue_at.isoformat(),
        "scope_notes": [
            "Investor flows use the four labelled scopes in the left-hand table.",
            "The separate printed ex-deals flows, charts and commentary are outside this import.",
            "Equities use the numbered SME and main market tables. Special lists, debt and fundamentals are outside this import.",
        ],
        "tables": {
            "indices": _indexes(doc[2]),
            "market_totals": _totals(doc[4], session),
            "investor_flows": _flows(doc[5]),
            "equity_trades": _equities(doc, 14, 15, "sme") + _equities(doc, 15, main_end, "main"),
        },
    }


def parse_bulletin(raw: bytes) -> dict:
    if not raw.startswith(b"%PDF-"):
        raise ExtractError("input is not a PDF")
    try:
        with pymupdf.open(stream=raw, filetype="pdf") as doc:
            if doc.is_repaired or doc.is_encrypted or not len(doc):
                raise ExtractError("expected a complete readable PDF")
            first = doc[0].get_text().strip()
            if re.fullmatch(r"\d{2}/\d{2}/\d{4}", first):
                return _daily(doc)
            matches = [(n, rows) for n, rows in _tables(doc[0], 4)
                       if _INSIDER_TITLE.fullmatch(_text(rows[0][0]))]
            return _insiders(doc, *_only(matches, "insider heading"))
    except (pymupdf.FileDataError, IndexError, ValueError) as error:
        if isinstance(error, ExtractError):
            raise
        raise ExtractError(f"unsupported or malformed EGX bulletin: {error}") from error


def stage_bulletin(pdf: Path, source_url: str, output: Path) -> tuple[Path, bool]:
    raw = pdf.read_bytes()
    payload = {
        "schema": _SCHEMA, "document_sha256": sha256(raw).hexdigest(), "document_bytes": len(raw),
        "source_url": source_url, "capture": "owner_supplied_local_pdf",
        "available_at": None, "canonical_admitted": False, "status": "staged_unverified",
        "extractor": f"PyMuPDF {pymupdf.VersionBind}",
        **parse_bulletin(raw),
    }
    # Date and hash separate corrections while preserving the first recording clock.
    name = f"{payload['session_date']}-{payload['document_type']}-{payload['document_sha256']}.json"
    path = output / name
    output.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=output, suffix=".tmp", delete=False, mode="w", encoding="utf-8") as tmp:
        temp_path = Path(tmp.name)
        try:
            json.dump({
                **payload, "recorded_at": datetime.now(timezone.utc).isoformat(), "source_file": pdf.name,
            }, tmp, ensure_ascii=False, indent=2, allow_nan=False)
            tmp.write("\n")
        except BaseException:
            tmp.close()
            temp_path.unlink(missing_ok=True)
            raise
    try:
        if os.name == "nt":
            os.rename(temp_path, path)
        else:
            os.link(temp_path, path)
    except FileExistsError:
        existing = json.loads(path.read_text(encoding="utf-8"))
        if any(existing.get(field) != value for field, value in payload.items()):
            raise ExtractError(f"existing import disagrees with the extraction: {path.name}")
        return path, False
    finally:
        temp_path.unlink(missing_ok=True)
    return path, True


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--source-url", required=True, help="Provenance only. No request is made.")
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        path, created = stage_bulletin(args.pdf, args.source_url, args.output_dir)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(f"{'Imported' if created else 'Already imported'}: {path}")


if __name__ == "__main__":
    main()
