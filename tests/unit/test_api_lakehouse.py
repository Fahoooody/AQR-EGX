"""T-149 B18: the read-only lakehouse routes behind the terminal grids (allow-list, filters, Arrow, exports, 503, docs)."""
from __future__ import annotations

import io
import warnings
from datetime import date, datetime, timezone
from decimal import Decimal

import pandas as pd
import pyarrow.ipc as paipc
import pyarrow.parquet as pq
import pytest

from egxlab.config import load_settings

warnings.filterwarnings("ignore", category=DeprecationWarning)
from starlette.testclient import TestClient  # noqa: E402

from egxlab.api.app import create_app  # noqa: E402
from tests.unit.investor_lake import START, make_home  # noqa: E402

PORT = 8799
ORIGIN = f"http://127.0.0.1:{PORT}"
UTC = timezone.utc
A, B = "EG0001", "EG0002"


def _put(lake, table, rows):
    lake.append(table, pd.DataFrame(rows), source_id="X", source_path="synthetic", source_sha256="x",
                recorded_at=datetime(2030, 1, 1, tzinfo=UTC))


@pytest.fixture
def client(tmp_path, monkeypatch):
    lake = make_home(tmp_path / "lake", {A: [(10 + i, 100) for i in range(6)], B: [(20 + i, 50) for i in range(6)]})
    _put(lake, "securities", [{"source_id": "X", "isin": i, "ticker": t, "name": t, "first_trade_date": START,
                               "last_trade_date": None, "status": "ACTIVE", "available_at": datetime(2025, 6, 1, tzinfo=UTC),
                               "observed_at": None} for i, t in ((A, "AAA"), (B, "BBB"))])
    mac = [("EG.TBILL.YIELD.MONTHLY", date(2024, 12, 1), "0.365"), ("EG.CPI.INDEX", date(2024, 12, 1), "100"),
           ("EG.CPI.INDEX", date(2025, 2, 1), "102"), ("EG.USDEGP.DAILY", date(2025, 1, 1), "50"),
           ("EG.USDEGP.DAILY", date(2025, 1, 2), "55")]
    _put(lake, "macro_series", [{"source_id": "X", "series_id": s, "period_date": d, "value": Decimal(v), "unit": "u",
                                 "available_at": datetime(2024, 12, 31, tzinfo=UTC), "observed_at": None} for s, d, v in mac])
    monkeypatch.setenv("EGXLAB_LAKEHOUSE", str(lake.home))
    st = load_settings(None, home=tmp_path / "home", mode="demo")
    return TestClient(create_app(st, port=PORT, token="t"), base_url=ORIGIN)


def _arrow(r):
    assert r.headers["content-type"].startswith("application/vnd.apache.arrow.stream")
    return paipc.open_stream(io.BytesIO(r.content)).read_all().to_pandas()


def test_status_names_the_snapshot_and_tables(client):
    d = client.get("/api/v1/lakehouse/status").json()["data"]
    assert d["label"] == "RESEARCH_ONLY" and d["snapshot_id"].startswith("lake-") and len(d["snapshot_sha256"]) == 64
    assert d["snapshot_id"] == "lake-" + d["snapshot_sha256"][:12] and d["batches"] == 3
    assert {t["name"]: t["rows"] for t in d["tables"]}["bars_raw"] == 12 and "research_returns" in d["views"]
    assert client.get("/api/v1/lakehouse/status").headers["cache-control"] == "no-store"


def test_table_is_arrow_with_server_side_filters(client):
    r = client.get("/api/v1/lakehouse/table/securities")
    assert r.headers["x-research-label"] == "RESEARCH_ONLY" and r.headers["x-lakehouse-snapshot"].startswith("lake-")
    assert sorted(_arrow(r)["ticker"]) == ["AAA", "BBB"]
    df = _arrow(client.get("/api/v1/lakehouse/table/securities?isin=eg0002&columns=isin,ticker"))
    assert list(df.columns) == ["isin", "ticker"] and df["ticker"].tolist() == ["BBB"]
    assert len(_arrow(client.get("/api/v1/lakehouse/table/securities?limit=1"))) == 1
    assert _arrow(client.get("/api/v1/lakehouse/table/securities?from=2025-07-01")).empty


def test_derived_views_are_computed_per_security_with_all_numeraires(client):
    r = client.get("/api/v1/lakehouse/table/research_returns?isin=EG0001")
    df = _arrow(r)
    assert len(df) == 5 and {"ret_nominal", "ret_excess", "ret_real", "ret_usd", "flags"} <= set(df.columns)
    assert df["ret_nominal"].iloc[0] == pytest.approx(0.1)
    assert df["ret_excess"].iloc[0] == pytest.approx(0.1 - 0.365 / 365) and df["ret_usd"].iloc[0] == pytest.approx(1.1 * 50 / 55 - 1)
    assert df["ret_usd"].iloc[1] == pytest.approx(df["ret_nominal"].iloc[1]) and "NO_FX" not in df["flags"].iloc[0]  # flat FX
    cons = _arrow(client.get("/api/v1/lakehouse/table/research_consensus?isin=EG0001&to=2025-01-03"))
    assert len(cons) == 3 and set(cons["tier"]) == {"C"}
    assert client.get("/api/v1/lakehouse/table/research_returns").status_code == 400


@pytest.mark.parametrize("url,code", [
    ("/api/v1/lakehouse/table/bars_raw", 404), ("/api/v1/lakehouse/table/sqlite_master", 404),
    ("/api/v1/lakehouse/table/securities?isin=x;drop", 400), ("/api/v1/lakehouse/table/securities?limit=500001", 400),
    ("/api/v1/lakehouse/table/securities?limit=0", 400), ("/api/v1/lakehouse/table/securities?from=yesterday", 400),
    ("/api/v1/lakehouse/table/securities?columns=nope", 400), ("/api/v1/lakehouse/table/index_levels?isin=EG0001", 400),
    ("/api/v1/lakehouse/export/bars_raw", 404), ("/api/v1/lakehouse/export/securities?format=xlsx", 400)])
def test_refusals(client, url, code):
    r = client.get(url)
    assert r.status_code == code and r.json()["error"]["code"] in ("not_found", "bad_request")


def test_exports_csv_and_parquet_keep_the_filters(client):
    r = client.get("/api/v1/lakehouse/export/securities?format=csv&isin=EG0001")
    assert r.headers["content-disposition"] == 'attachment; filename="securities.csv"' and r.text.count("\n") == 2
    assert client.get("/api/v1/lakehouse/export/securities").headers["content-type"].startswith("text/csv")
    p = client.get("/api/v1/lakehouse/export/securities?format=parquet")
    assert p.headers["content-type"] == "application/vnd.apache.parquet"
    assert p.headers["content-disposition"].endswith('securities.parquet"') and pq.read_table(io.BytesIO(p.content)).num_rows == 2


def test_503_without_a_lakehouse_home(tmp_path, monkeypatch):
    monkeypatch.setenv("EGXLAB_LAKEHOUSE", str(tmp_path / "nothing"))
    c = TestClient(create_app(load_settings(None, home=tmp_path / "h", mode="demo"), port=PORT, token="t"), base_url=ORIGIN)
    for u in ("status", "table/securities", "export/securities"):
        r = c.get(f"/api/v1/lakehouse/{u}")
        assert r.status_code == 503 and r.json()["error"]["code"] == "lakehouse_unavailable" and "EGXLAB_LAKEHOUSE" in r.json()["error"]["message"]
