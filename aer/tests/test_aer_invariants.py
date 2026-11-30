from __future__ import annotations

import ast
from datetime import date, datetime, timezone
from decimal import Decimal
import json
from pathlib import Path
from types import SimpleNamespace

import duckdb
import pandas as pd
import pytest

from app import terminal
from pipeline import hydrogen_brain, radar, refinery, sync


class _FakeInteractions:
    def __init__(self, output_text: str) -> None:
        self.output_text = output_text
        self.calls: list[dict] = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(id="int_test_1", output_text=self.output_text)


class _FakeClient:
    def __init__(self, output_text: str) -> None:
        self.interactions = _FakeInteractions(output_text)


def test_refinery_decimal_piastres_guard_and_cairo_dates() -> None:
    assert refinery.normalize_egp_amount("50", unit_hint="piastres") == Decimal("0.5000")
    assert refinery.normalize_egp_amount("٧٥ قرش") == Decimal("0.7500")
    assert refinery.normalize_egp_amount("1.25") == Decimal("1.2500")
    with pytest.raises(ValueError):
        refinery.normalize_egp_amount("-1.0")

    assert refinery.normalize_cairo_date("15/03/2026") == date(2026, 3, 15)
    assert refinery.normalize_cairo_date("٢٠٢٦-٠٤-٠١") == date(2026, 4, 1)
    assert refinery.normalize_cairo_date(datetime(2026, 5, 1, 22, 30, tzinfo=timezone.utc)) == date(2026, 5, 2)


def test_refinery_quotes_normalization_preserves_nulls() -> None:
    raw = pd.DataFrame(
        [
            {
                "ticker": "EGX:COMI",
                "name": "COMI",
                "description": "Commercial International Bank",
                "sector": "Financials",
                "close": 95.5,
                "change": 1.25,
                "volume": 1200000,
                "market_cap_basic": 290000000000.0,
                "price_earnings_ttm": None,
                "dividends_yield_current": 1.8,
                "exchange": "EGX",
            }
        ]
    )
    out = refinery.refine_quotes(raw)
    assert list(out["ticker"]) == ["COMI"]
    assert list(out["name"]) == ["Commercial International Bank"]
    assert pd.isna(out.loc[0, "pe_ttm"])
    assert int(out.loc[0, "volume"]) == 1200000


def test_hydrogen_schemas_forbid_financial_math_and_use_interactions_api() -> None:
    forbidden = {"price", "close", "amount", "amount_egp", "yield", "div_yield", "pe_ttm", "event_date", "date"}
    for schema_cls in (
        hydrogen_brain.NewsItemClassification,
        hydrogen_brain.NewsBatchClassification,
        hydrogen_brain.DisclosureQualitativeSummary,
    ):
        assert not (set(schema_cls.model_fields) & forbidden)

    payload = {
        "items": [
            {
                "article_hash": "abc123",
                "canonical_ticker": "COMI.CA",
                "sentiment": "Bullish",
                "is_material": True,
                "takeaway": "Board proposed stronger capital retention. Market awaiting general assembly approval.",
            },
            {
                "article_hash": "def456",
                "canonical_ticker": "FAKE99",
                "sentiment": "Neutral",
                "is_material": False,
                "takeaway": "Routine operational notice published cleanly.",
            },
        ]
    }
    fake_client = _FakeClient(json.dumps(payload))
    res = hydrogen_brain.classify_news_batch(
        [
            hydrogen_brain.NewsPromptInput("abc123", "Mubasher", "CIB board meets", "Full body"),
            hydrogen_brain.NewsPromptInput("def456", "Mubasher", "Macro update", "Body"),
        ],
        known_tickers={"COMI", "TMGH"},
        client=fake_client,
    )
    assert len(fake_client.interactions.calls) == 1
    call = fake_client.interactions.calls[0]
    assert call["model"] == "gemini-4-hydrogen"
    assert call["generation_config"] == {"temperature": 0.0, "thinking_level": "low"}
    assert call["response_format"]["mime_type"] == "application/json"
    assert call["store"] is False
    assert "tools" not in call
    assert res["abc123"].canonical_ticker == "COMI"
    assert res["def456"].canonical_ticker is None

    pdf_payload = {
        "canonical_ticker": "TMGH",
        "company_name": "Talaat Moustafa Group",
        "event_category": "Distribution",
        "is_material": True,
        "qualitative_notes": "Annual shareholder distribution notice.",
    }
    pdf_client = _FakeClient(json.dumps(pdf_payload))
    pdf_res = hydrogen_brain.summarize_disclosure_pdf(b"%PDF-1.4\n%fake\n", {"TMGH"}, client=pdf_client)
    assert pdf_res is not None
    assert pdf_res.canonical_ticker == "TMGH"
    p_call = pdf_client.interactions.calls[0]
    assert p_call["model"] == "gemini-4-hydrogen"
    assert p_call["generation_config"] == {"temperature": 0.0, "thinking_level": "medium"}
    assert p_call["input"][0]["mime_type"] == "application/pdf"
    assert p_call["store"] is False
    assert "tools" not in p_call


def test_sync_sha256_dedup_and_duckdb_schema(tmp_path: Path, monkeypatch) -> None:
    db_file = tmp_path / "aer.duckdb"
    pdf_dir = tmp_path / "raw_pdfs"
    item = radar.RawNewsItem("Mubasher", "COMI reports strong quarter", "https://example.com/1", body_text="Strong growth")

    calls = {"n": 0}

    def fake_classify(items, known_tickers, *, client=None):
        calls["n"] += 1
        return {
            it.article_hash: hydrogen_brain.NewsItemClassification(
                article_hash=it.article_hash,
                canonical_ticker="COMI",
                sentiment="Bullish",
                is_material=True,
                takeaway="Strong core performance. Outlook stays constructive.",
            )
            for it in items
        }

    monkeypatch.setattr(hydrogen_brain, "classify_news_batch", fake_classify)
    with duckdb.connect(str(db_file), read_only=False) as con:
        sync.init_schema(con)
        desc = con.execute("DESCRIBE events").fetchall()
        amt_row = next(r for r in desc if r[0] == "amount_egp")
        assert "DECIMAL(10,4)" in amt_row[1].upper()
        assert sync.sync_news(con, raw_items=[item]) == 1
        # Second pass with identical article_hash must skip hydrogen_brain completely (0 LLM calls)
        assert sync.sync_news(con, raw_items=[item]) == 0
        assert calls["n"] == 1

        fake_pdf = b"%PDF-1.4\nfake-bytes\n"
        link = radar.RawDisclosureLink("EGX", "COMI Distribution", "https://example.com/a.pdf", ticker_hint="COMI")
        monkeypatch.setattr(hydrogen_brain, "summarize_disclosure_pdf", lambda *a, **k: None)
        monkeypatch.setattr(
            refinery,
            "extract_pdf_dividend_events",
            lambda raw, **kw: [
                refinery.DeterministicEvent(
                    event_id="ev_comi_1",
                    ticker="COMI",
                    company_name="CIB",
                    event_type="Distribution",
                    event_date=date(2026, 4, 15),
                    amount_egp=Decimal("1.5000"),
                )
            ],
        )
        assert sync.sync_disclosures(con, pdf_dir=pdf_dir, disclosures=[(link, fake_pdf)]) == 1
        assert sync.sync_disclosures(con, pdf_dir=pdf_dir, disclosures=[(link, fake_pdf)]) == 0
        assert (pdf_dir / f"{refinery.compute_bytes_sha256(fake_pdf)}.pdf").is_file()


def test_terminal_read_only_duckdb_and_obsidian_uri() -> None:
    uri = terminal.build_ticker_uri("comi", vault="AER", scheme="obsidian")
    assert uri == "obsidian://open?vault=AER&file=tickers/COMI"

    src = Path(terminal.__file__).read_text(encoding="utf-8")
    tree = ast.parse(src)
    connect_calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "connect"
    ]
    assert connect_calls
    for call in connect_calls:
        ro = next((kw.value for kw in call.keywords if kw.arg == "read_only"), None)
        assert isinstance(ro, ast.Constant) and ro.value is True
    assert "@st.cache_data(ttl=30)" in src


def test_refinery_tv_dividend_events_extraction() -> None:
    # 2026-12-02 11:59:00 UTC -> 2026-12-02 Cairo
    ts_upcoming_ex = datetime(2026, 12, 2, 11, 59, tzinfo=timezone.utc).timestamp()
    # 2026-12-06 11:59:00 UTC -> 2026-12-06 Cairo
    ts_upcoming_pay = datetime(2026, 12, 6, 11, 59, tzinfo=timezone.utc).timestamp()
    # Stale >14 days old should be ignored
    ts_old = datetime(2025, 1, 10, 12, 0, tzinfo=timezone.utc).timestamp()

    raw_df = pd.DataFrame(
        [
            {
                "ticker": "EGX:CSAG",
                "name": "CSAG",
                "description": "Canal Shipping Agencies Co.",
                "dividend_ex_date_upcoming": ts_upcoming_ex,
                "dividend_payment_date_upcoming": ts_upcoming_pay,
                "dividend_amount_upcoming": 3.16444707,
                "dividend_ex_date_recent": None,
                "dividend_payment_date_recent": None,
                "dividend_amount_recent": None,
            },
            {
                "ticker": "EGX:OLDE",
                "name": "OLDE",
                "description": "Old Issuer",
                "dividend_ex_date_upcoming": None,
                "dividend_payment_date_upcoming": None,
                "dividend_amount_upcoming": None,
                "dividend_ex_date_recent": ts_old,
                "dividend_payment_date_recent": ts_old,
                "dividend_amount_recent": 1.0,
            },
        ]
    )
    evs = refinery.extract_tv_dividend_events(raw_df, today_cairo=date(2026, 11, 30))
    assert len(evs) == 2
    assert [(e.ticker, e.event_type, e.event_date, e.amount_egp) for e in evs] == [
        ("CSAG", "Ex-Dividend", date(2026, 12, 2), Decimal("3.1644")),
        ("CSAG", "Distribution", date(2026, 12, 6), Decimal("3.1644")),
    ]


def test_refinery_egx_disclosure_dividend_events_filters_bonds() -> None:
    skpc_disc = radar.RawEgxDisclosure(
        code=298870,
        published_at_raw="2026-11-30T13:11:53",
        heading="Sidi Kerir Petrochemicals (SKPC.CA) Declares Cash Dividends",
        content_html=(
            "Company Name : Sidi Kerir Petrochemicals<br />ISIN Code: EGS380S1C017<br />"
            "Reuters Code: SKPC.CA<br />Type of Dividend : Cash<br />Coupon No. : 22<br />"
            "Dividend per Share : EGP 0.500 <br />Payment Date : 31/12/2026<br />Dividend Date : 28/12/2026"
        ),
        ticker_hint="SKPC.CA",
        url="https://beta.egx.com.eg/en/news/298870",
        pdf_urls=(),
    )
    bond_disc = radar.RawEgxDisclosure(
        code=298869,
        published_at_raw="2026-11-30T13:07:51",
        heading="EFG Hermes Securitization Declares Bond Dividends for Coupon No. (40)",
        content_html="Issuer Name : EFG Hermes Securitization<br />Payment Date : 10/12/2026",
        ticker_hint=None,
        url="https://beta.egx.com.eg/en/news/298869",
        pdf_urls=(),
    )
    evs = refinery.extract_egx_disclosure_dividend_events([skpc_disc, bond_disc], known_tickers={"SKPC", "COMI"})
    assert len(evs) == 2
    assert evs[0].ticker == "SKPC"
    assert evs[0].event_type == "Record"
    assert evs[0].event_date == date(2026, 12, 28)
    assert evs[0].amount_egp == Decimal("0.5000")
    assert evs[1].event_type == "Distribution"
    assert evs[1].event_date == date(2026, 12, 31)


def test_hydrogen_full_ticker_list_and_chunking() -> None:
    many_tickers = {f"STK{i:03d}" for i in range(180)} | {"TMGH"}
    items = [
        hydrogen_brain.NewsPromptInput(f"hash_{i}", "Mubasher EGX", f"Headline {i}", "Body")
        for i in range(12)
    ]

    class _ChunkFakeClient:
        def __init__(self) -> None:
            self.calls: list[dict] = []
            self.interactions = self

        def create(self, **kwargs):
            self.calls.append(kwargs)
            idx = len(self.calls)
            chunk = items[(idx - 1) * 10 : idx * 10]
            payload = {
                "items": [
                    {
                        "article_hash": it.article_hash,
                        "canonical_ticker": "TMGH",
                        "sentiment": "Bullish",
                        "is_material": False,
                        "takeaway": "Qualitative check. Two concise sentences.",
                    }
                    for it in chunk
                ]
            }
            return SimpleNamespace(id=f"c_{idx}", output_text=json.dumps(payload))

    fake = _ChunkFakeClient()
    res = hydrogen_brain.classify_news_batch(items, many_tickers, client=fake, batch_size=10)
    assert len(res) == 12
    assert len(fake.calls) == 2
    assert "TMGH" in fake.calls[0]["input"]
    assert fake.calls[0]["timeout"] == 60.0


def test_sync_news_pending_retry_and_alias_fallback(tmp_path: Path, monkeypatch) -> None:
    db_file = tmp_path / "aer.duckdb"
    item = radar.RawNewsItem("Mubasher EGX", "Fawry records EGP 2.4bn revenues", "https://example.com/fwry", body_text="Fawry grew.")

    calls = {"n": 0, "mode": "503"}

    def fake_classify(items, known_tickers, *, client=None):
        calls["n"] += 1
        if calls["mode"] == "503":
            return {}
        return {
            it.article_hash: hydrogen_brain.NewsItemClassification(
                article_hash=it.article_hash,
                canonical_ticker="FWRY",
                sentiment="Bullish",
                is_material=True,
                takeaway="Fawry delivered strong digital payments growth. Profitability expanded year over year.",
            )
            for it in items
        }

    monkeypatch.setattr(hydrogen_brain, "classify_news_batch", fake_classify)
    monkeypatch.setattr(hydrogen_brain, "is_configured", lambda: True)

    with duckdb.connect(str(db_file), read_only=False) as con:
        sync.init_schema(con)
        con.execute("INSERT INTO quotes (ticker, name) VALUES ('FWRY', 'Fawry Banking Tech')")

        # Pass 1 (503): stores PENDING_HYDROGEN_TAKEAWAY + deterministic FWRY alias
        assert sync.sync_news(con, raw_items=[item]) == 1
        row1 = con.execute("SELECT ticker, sentiment, takeaway FROM news").fetchone()
        assert row1 == ("FWRY", "Neutral", sync.PENDING_HYDROGEN_TAKEAWAY)

        # Pass 2 (still 503): does not duplicate or overwrite -> returns 0 written
        assert sync.sync_news(con, raw_items=[item]) == 0

        # Pass 3 (Hydrogen recovers): upgrades pending row with real Hydrogen classification
        calls["mode"] = "ok"
        assert sync.sync_news(con, raw_items=[item]) == 1
        row3 = con.execute("SELECT ticker, sentiment, is_material, takeaway FROM news").fetchone()
        assert row3[0] == "FWRY"
        assert row3[1] == "Bullish"
        assert row3[2] is True
        assert "Fawry delivered" in row3[3]

        # Pass 4 (already classified): skipped at 0 LLM calls
        prev_calls = calls["n"]
        assert sync.sync_news(con, raw_items=[item]) == 0
        assert calls["n"] == prev_calls
