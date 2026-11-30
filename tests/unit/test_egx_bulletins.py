from datetime import date, datetime
import json
from pathlib import Path
from types import SimpleNamespace

import pymupdf
import pytest

from egxlab.extract.common import ExtractError
from egxlab.ops import egx_bulletins as bulletin


def _add_table(doc, rows, *, title=None):
    page = doc.new_page()
    columns = [30, 245, 400, 470, 535]
    top = 65 if title else 30
    if title:
        page.draw_rect((columns[0], 25, columns[-1], top))
        headline, session_line = title.split(" Companies:")
        page.insert_text((35, 39), headline, fontsize=9)
        page.insert_text((35, 52), "Companies:" + session_line, fontsize=9)
    for row_number, row in enumerate(rows):
        y = top + row_number * 28
        for col, value in enumerate(row):
            x0, x1 = columns[col:col + 2]
            page.draw_rect((x0, y, x1, y + 28))
            page.insert_text((x0 + 3, y + 16), value, fontsize=9)


def _insider_pdf(*, side="Sell"):
    with pymupdf.open() as doc:
        _add_table(
            doc,
            [bulletin._INSIDER_COLUMNS, ["Company A", "Insider", side, "1,000"]],
            title="Trading of Insiders, Major Shareholders & Their Related Parties on Listed "
                  "Companies: Trading Session 24/11/2026",
        )
        _add_table(doc, [["Company A", "Insider", "Sell", "1000"], ["Company B", "Major Shareholder", "Buy", "25"]])
        return doc.tobytes()


def test_insider_keeps_same_company_rows_across_pages():
    report = bulletin.parse_bulletin(_insider_pdf())
    assert report["session_date"] == "2026-11-24"
    assert report["reported_issue_at"] is None
    trades = report["tables"]["insider_trades"]
    assert [(r["pdf_page"], r["shares"], r["side"]) for r in trades] == [
        (1, 1000, "sell"), (2, 1000, "sell"), (2, 25, "buy"),
    ]
    assert all(r["isin"] is None for r in trades)


@pytest.mark.parametrize("raw", [b"<html>download refused</html>", b"%PDF-broken", _insider_pdf(side="Swap")])
def test_reject_unknown_or_invalid_input(raw):
    with pytest.raises(ExtractError):
        bulletin.parse_bulletin(raw)


def test_import_preserves_provenance_and_first_recording(tmp_path: Path):
    pdf = tmp_path / "download.pdf"
    pdf.write_bytes(_insider_pdf())
    output = tmp_path / "staged"
    url = "https://example.test/insider.pdf"
    path, created = bulletin.stage_bulletin(pdf, url, output)
    before = path.read_bytes()
    record = json.loads(before)
    assert created
    assert record["available_at"] is None and record["canonical_admitted"] is False
    assert record["source_url"] == url
    assert datetime.fromisoformat(record["recorded_at"]).tzinfo is not None
    assert bulletin.stage_bulletin(pdf, url, output) == (path, False)
    with pytest.raises(ExtractError, match="existing import disagrees"):
        bulletin.stage_bulletin(pdf, "https://example.test/other.pdf", output)
    assert path.read_bytes() == before and list(output.iterdir()) == [path]


def test_reported_number_units_negative_and_blank():
    assert bulletin._number("(203.0)") == "-203.0"
    assert bulletin._number("-1.72%", percent=True) == "-1.72"
    assert bulletin._number("48,744.01") == "48744.01"
    assert bulletin._number("") is None
    with pytest.raises(ExtractError):
        bulletin._number("48,74.01")


def test_daily_header_does_not_confuse_issue_date_with_session():
    session = date(2026, 11, 1)
    page = SimpleNamespace(
        number=5, get_text=lambda: "4 صفحة2026/11/02 : تاريخ الجلسة\n م04:09:20 2026/11/01 إصدار"
    )
    with pytest.raises(ExtractError, match="session header mismatch on page 6"):
        bulletin._daily_header(page, session)
    page.get_text = lambda: "4 صفحة2026/11/01 : تاريخ الجلسة\n م04:09:20 2026/11/01 إصدار"
    assert bulletin._daily_header(page, session).isoformat() == "2026-11-01T16:09:20+02:00"


def test_numbered_equities_require_every_continuation(monkeypatch):
    header = [""] * 20
    for i, label in bulletin._EQUITY_COLUMNS.items():
        header[i] = label[::-1]
    header[12] = "تغير %"[::-1]
    row = [""] * 20
    row[9:20] = ["1,000", "0.1%", "20,000", "0.2", "20.1", "19.9", "20.2", "20.0", "USD", "شركة", "1"]
    doc = [SimpleNamespace(number=15, get_text=lambda: ""), SimpleNamespace(number=16, get_text=lambda: "")]
    monkeypatch.setattr(bulletin, "_tables", lambda page, width: [(1, [header, row])] if page.number == 15 else [])
    entry = bulletin._equities(doc, 0, 1, "main")[0]
    assert (entry["quote_currency"], entry["turnover_egp"], entry["volume"], entry["close"]) == (
        "USD", "20000", 1000, "20.1",
    )
    with pytest.raises(ExtractError, match="expected exactly one main table"):
        bulletin._equities(doc, 0, 2, "main")


def test_flows_require_unit_and_keep_negative_and_unknown_cells(monkeypatch):
    section_rows = []
    scope_labels = [
        "الأسهم المقيدة شاملة الصفقات", "السندات / أذون", "خارج المقصورة",
        "الأسهم المقيدة شامل الصفقات و السندات والأذون و خارج المقصورة",
    ]
    for label in scope_labels:
        section_rows.append([None] * 9 + [label[::-1]] + [None] * 3)
        section_rows.append(["مؤسسات"[::-1], None, None, None, "أفراد"[::-1]] + [None] * 8)
        headers = [item[::-1] for item in ("صافي شراء", "شراء + بيع", "بيع", "شراء")] * 2
        headers.insert(6, None)
        section_rows.append(headers + [None, None, "الجنسيات"[::-1], None])
        for nationality in ("مصريون", "العرب", "الأجانب", "الإجمالي"):
            section_rows.append(
                ["(2.0)", "6.0", "4.0", "2.0", "3.0", None, None, None, "3.0", None, None, nationality[::-1], None]
            )
    monkeypatch.setattr(bulletin, "_tables", lambda page, width: [(1, section_rows)])
    page = SimpleNamespace(number=5, get_text=lambda: "بالمليون جنيه")
    records = bulletin._flows(page)
    assert len(records) == 32
    assert records[0]["net_buy"] == "-2.0" and records[0]["unit"] == "EGP_million"
    assert records[1]["sell"] is None and records[1]["buy"] == "3.0"
    assert records[16]["market_scope"] == "over_the_counter"
    page.get_text = lambda: "EGP"
    with pytest.raises(ExtractError, match="unit missing"):
        bulletin._flows(page)
