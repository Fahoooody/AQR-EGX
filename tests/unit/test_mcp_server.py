"""Local read-only MCP server (T-149 B14): tool functions called directly on a tiny synthetic lakehouse."""
import asyncio
from datetime import date, datetime, timezone

import duckdb
import pandas as pd
import pytest

pytest.importorskip("mcp.server.mcpserver")

from egxlab import mcp_server as M
from egxlab.execution.fee_simulator import FeeSimulationRefused
from egxlab.lakehouse.pit import NoFundamentals
from egxlab.quant.workbench import MethodRefused
from tests.unit.investor_lake import START, make_home

UTC = timezone.utc
ISIN = "EG0001"
FILED = datetime(2024, 3, 29, 22, tzinfo=UTC)


def put(lake, table, rows, source):
    lake.append(table, pd.DataFrame(rows), source_id=source, source_path="synthetic", source_sha256="x",
                recorded_at=datetime(2030, 1, 1, tzinfo=UTC))


@pytest.fixture
def lake(tmp_path, monkeypatch):
    home = make_home(tmp_path / "lake", {ISIN: [(10 + i, 100 + i) for i in range(5)]})
    put(home, "securities", [{"source_id": "SM", "isin": ISIN, "ticker": "ABCD", "name": "Acme", "first_trade_date": START,
                              "last_trade_date": None, "status": "ACTIVE", "available_at": datetime(2024, 5, 31, tzinfo=UTC),
                              "observed_at": None}], "SM")
    put(home, "fundamentals", [{"source_id": "F", "isin": ISIN, "ticker": "ABCD", "fiscal_period_end": date(2023, 12, 31),
                                "period_type": "FY", "statement": "BS", "line_item": "total_assets", "value": 5,
                                "currency": "EGP", "unit_multiplier": 1000, "consolidated": True, "document_sha256": "d" * 64,
                                "page": 7, "source_label": "Total assets", "extraction_method": "PYMUPDF_TEXT",
                                "check_status": "UNCHECKED", "source_flags": None, "available_at": FILED,
                                "observed_at": None}], "F")
    monkeypatch.setenv("EGXLAB_LAKEHOUSE", str(home.home))
    return home


def test_list_tables(lake):
    r = M.list_tables()
    by = {t["name"]: t for t in r["tables"]}
    assert r["label"] == "RESEARCH_ONLY" and "knowledge_ts" in r
    assert by["bars_raw"]["rows"] == 5 and by["securities"]["rows"] == 1 and by["insider_trades"]["rows"] == 0
    assert {"isin", "close"} <= {c["name"] for c in by["bars_raw"]["columns"]} and "text_sentiment" in by


def test_query_happy_path_and_cte(lake):
    r = M.query("SELECT isin, close FROM bars_raw ORDER BY trade_date")
    assert r["n_rows"] == 5 and not r["truncated"] and r["rows"][0] == {"isin": ISIN, "close": "10.000000"}
    r = M.query("WITH x AS (SELECT count(*) n FROM bars_raw) SELECT n FROM x")
    assert r["rows"] == [{"n": 5}]


@pytest.mark.parametrize("sql", [
    "INSERT INTO bars_raw SELECT * FROM bars_raw",
    "COPY bars_raw TO 'out.csv'",
    "ATTACH 'other.duckdb' AS o",
    "SELECT * FROM read_csv('C:/Windows/win.ini')",
    "SELECT * FROM 'data.csv'",
    "SELECT * FROM (SELECT * FROM read_parquet('x.parquet'))",
    "SELECT read_text('C:/Windows/win.ini')",
    "SELECT * FROM bars_raw WHERE isin IN (SELECT * FROM glob('*'))",
    "SELECT getenv('PATH')",
    "SELECT * FROM duckdb_settings()",
    "SELECT * FROM duckdb_tables",
    "SELECT * FROM main.bars_raw",
    "PRAGMA database_list",
    "SET threads = 1",
    "INSTALL httpfs",
    "LOAD httpfs",
    "CALL pragma_version()",
    "EXPORT DATABASE 'x'",
    "CREATE TABLE z AS SELECT 1",
    "DROP VIEW bars_raw",
    "SELECT 1; SELECT 2",
    "SELECT 1; INSERT INTO bars_raw SELECT * FROM bars_raw",
    "not sql at all",
])
def test_query_rejects(lake, sql):
    with pytest.raises(ValueError, match="query refused"):
        M.query(sql)


def test_connection_itself_is_read_only(lake):
    with M._con() as con, pytest.raises(duckdb.Error):
        con.execute("CREATE TABLE z AS SELECT 1")


def test_row_cap_and_truncated_flag(lake, monkeypatch):
    monkeypatch.setattr(M, "CAP", 3)
    r = M.query("SELECT * FROM bars_raw")
    assert r["n_rows"] == 3 and len(r["rows"]) == 3 and r["truncated"] is True
    b = M.bars(ISIN, "2025-01-01", "2025-01-05", "2025-02-01T00:00:00+00:00")
    assert len(b["rows"]) == 3 and b["n_rows"] == 5 and b["truncated"] is True


def test_security_and_bars_are_point_in_time(lake):
    s = M.security("abcd")
    assert s["master"]["rows"][0]["isin"] == ISIN and s["master"]["sources"] == ["SM"]
    assert len(s["latest_bars"]) == 5 and s["latest_bars"][0]["tier"] == "C"
    with pytest.raises(ValueError):
        M.security("NOPE")
    # bar of 2025-01-02 becomes available at 16:00 UTC that day: invisible a minute earlier
    early = M.bars(ISIN, "2025-01-01", "2025-01-05", "2025-01-02T15:59:00+00:00")
    late = M.bars(ISIN, "2025-01-01", "2025-01-05", "2025-01-02T16:00:00+00:00")
    assert [r["trade_date"] for r in early["rows"]] == ["2025-01-01"]
    assert [r["trade_date"] for r in late["rows"]] == ["2025-01-01", "2025-01-02"]
    assert early["rows"][0]["batch_ids"]
    with pytest.raises(ValueError, match="timezone-aware"):
        M.bars(ISIN, "2025-01-01", "2025-01-05", "2025-01-02T16:00:00")


def test_fundamentals_provenance_and_refusal(lake):
    r = M.fundamentals(ISIN, "2024-06-01T00:00:00+00:00")
    row = r["rows"][0]
    assert row["document_sha256"] == "d" * 64 and row["page"] == 7 and row["source_label"] == "Total assets"
    assert row["value"] == 5000.0 and r["sources"] == ["F"]
    with pytest.raises(NoFundamentals):                                  # filed 2024-03-29: not yet known
        M.fundamentals(ISIN, "2024-01-01T00:00:00+00:00")


def test_valuation_passthrough():
    r = M.valuation_run("justified_pb", {"roe": 0.25, "terminal_growth": 0.03, "discount_rate": 0.20,
                                         "book_value": 1000.0, "shares": 100.0})
    assert r["summary"]["justified_pb"] == pytest.approx((0.25 - 0.03) / (0.20 - 0.03))
    assert r["summary"]["value_per_share"] == pytest.approx((0.22 / 0.17) * 1000 / 100)
    assert r["label"] == "RESEARCH_ONLY" and "HYPOTHETICAL" in r["summary"]["status"]
    with pytest.raises(MethodRefused):
        M.valuation_run("justified_pb", {"discount_rate": 0.02, "terminal_growth": 0.03})
    with pytest.raises(ValueError, match="unknown parameter"):
        M.valuation_run("dcf", {"nope": 1})


def test_fees_refuse_unknown_commission_and_label_owner_supplied():
    with pytest.raises(FeeSimulationRefused, match="UNKNOWN"):
        M.fees("lump_sum", {"broker": "Telda", "amount": "1000", "prices": ["10", "11"]})
    r = M.fees("lump_sum", {"broker": "Telda", "amount": "1000", "prices": ["10", "11"], "commission_rate": "0"})
    assert r["label"] == "RESEARCH_ONLY" and r["fee_label"].startswith("OWNER_SUPPLIED")


def test_empty_tables_and_filters(lake):
    assert M.insider_trades(ISIN, "2025-01-01")["rows"] == [] and M.sentiment()["n_rows"] == 0


def test_server_registers_every_tool():
    names = {t.name for t in asyncio.run(M.mcp.list_tools())}
    assert names == {"list_tables", "query", "security", "bars", "fundamentals", "valuation", "shariah", "nine_checks",
                     "pair", "fees", "insider_trades", "sentiment"}
