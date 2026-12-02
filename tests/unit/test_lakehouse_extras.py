"""Lakehouse phase 1 extras (T-143 B4): synthetic parser output and fixtures in tmp_path, no network."""
import json
import os
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from egxlab.lakehouse import Lakehouse, SCHEMA_VERSION
from egxlab.lakehouse.sources import bulletins as B
from egxlab.lakehouse.sources import derived as D
from egxlab.lakehouse.sources import tv_fundamentals as TV
from egxlab.lakehouse.sources import yahoo_series as Y
from egxlab.lakehouse.sources.security_master import security_rows

UTC = timezone.utc
OBS = datetime(2026, 11, 30, tzinfo=UTC)
NAMES = B.name_to_isin(pd.DataFrame({"isin": ["EG1", "EG2", "EG3", "EG4"], "name": ["Company A", "Company  B", "Twin", "TWIN"]}))


def test_new_tables_have_typed_empty_views(tmp_path):
    con = Lakehouse.create(tmp_path / "lake").connect()
    assert SCHEMA_VERSION == "lakehouse/4"
    for t in ("insider_trades", "market_flows", "index_levels", "fundamentals_snapshot", "fundamentals"):
        assert con.execute(f"SELECT count(*) FROM {t}").fetchone() == (0,)


def insider(company, position, side="sell", row=3):
    return {"pdf_page": 1, "extracted_table": 1, "table_row": row, "reported_company": company, "position": position,
            "side": side, "shares": 1000, "isin": None}


def test_insider_mapping_groups_and_unmatched():
    parsed = {"document_type": "insider_trades", "session_date": "2026-11-24", "tables": {"insider_trades": [
        insider("company a", "Insider"), insider("Company B", "Major Shareholder", "buy", 4),
        insider("Company A", "related parties for insider", row=5), insider("Company A", "related parties for Major Shareholder", row=6),
        insider("Company Alpha", "Insider", row=7), insider("Twin", "Insider", row=8)]}}
    df = B.insider_rows(parsed, "sha", NAMES, OBS)
    assert list(df["isin"].fillna("-")) == ["EG1", "EG2", "EG1", "EG1", "-", "-"]  # exact normalized name only; "Twin" is ambiguous
    assert list(df["position_group"]) == ["INSIDER_BOARD", "INSIDER_BOARD", "CONNECTED_GROUP", "CONNECTED_GROUP", "INSIDER_BOARD", "INSIDER_BOARD"]
    assert list(df["side"][:2]) == ["SELL", "BUY"]
    assert df["source_flags"][0] == "AVAILABILITY_ASSUMED" and df["source_flags"][4] == "AVAILABILITY_ASSUMED,ISIN_UNMATCHED"
    assert df["pct_of_company"].isna().all() and df["shares"][0] == Decimal(1000)
    # session 2026-11-24 -> public from 2026-11-25 00:00 Cairo (UTC+2)
    assert df["available_at"][0] == datetime(2026, 11, 24, 22, 0, tzinfo=UTC)


def test_flow_rows_scale_and_blank_cells():
    rec = {"pdf_page": 6, "extracted_table": 1, "table_row": 4, "market_scope": "listed_equities_including_deals", "nationality": "foreign",
           "trader_category": "individual", "unit": "EGP_million", "net_buy": "-203.0", "buy_plus_sell": "2613.2", "sell": None, "buy": "1205.1"}
    df = B.flow_rows({"session_date": "2026-11-01", "tables": {"investor_flows": [rec]}}, "sha", OBS)
    assert dict(zip(df["metric"], df["value_egp"])) == {"buy": Decimal("1205100000"), "net_buy": Decimal("-203000000"),
                                                        "buy_plus_sell": Decimal("2613200000")}  # blank sell is absent, not 0
    assert set(df["scope"]) == {"listed_equities_including_deals/individual"}


def test_bulletin_rows_skips_non_bulletin_pdf(tmp_path):
    (tmp_path / "x.pdf").write_bytes(b"not a pdf")
    ins, flows, seen = B.bulletin_rows([tmp_path / "x.pdf"], NAMES)
    assert ins.empty and flows.empty and not seen[0]["accepted"]


def test_fundamentals_snapshot_is_dated_at_fetch(tmp_path):
    f = tmp_path / "tv.json"
    rows = [{"symbol": "COMI", "market_cap_basic": 423088449646.123456789, "shares_outstanding": 3405140000.0},
            {"symbol": "ZZZZ", "market_cap_basic": 5.0, "shares_outstanding": None},
            {"symbol": "COMI2", "market_cap_basic": None, "shares_outstanding": None}]
    f.write_text(json.dumps({"fetched_at_utc": "2026-11-30T17:32:52+00:00", "rows": rows}))
    df, stats = TV.fundamentals_rows(f, {"COMI": "EGCOMI"})
    assert sorted(df["field"]) == ["market_cap", "shares_outstanding"] and set(df["unit"]) == {"EGP", "shares"}
    assert set(df["available_at"]) == {datetime(2026, 11, 30, 17, 32, 52, tzinfo=UTC)} and set(df["as_of_date"]) == {date(2026, 11, 30)}
    assert stats["unmatched_tickers"] == 1 and stats["fields_absent"] == []
    f.write_text(json.dumps({"rows": rows}))
    with pytest.raises(KeyError):
        TV.fundamentals_rows(f, {})


def chart(path, symbol, ts_close, tz, currency="USD"):
    res = {"meta": {"symbol": symbol, "currency": currency, "exchangeTimezoneName": tz},
           "timestamp": [t for t, _ in ts_close],
           "indicators": {"quote": [{k: [c for _, c in ts_close] for k in ("open", "high", "low", "close")}]}}
    path.write_text(json.dumps({"chart": {"result": [res], "error": None}}))
    return path


def test_yahoo_macro_dates_in_exchange_timezone(tmp_path):
    lon = datetime(2021, 7, 1, 8, tzinfo=ZoneInfo("Europe/London"))  # 07:00 UTC
    ny = datetime(2021, 1, 4, 9, 30, tzinfo=ZoneInfo("America/New_York"))
    f = chart(tmp_path / "a.json", "CBKD.L", [(int(lon.timestamp()), 2.5), (int(ny.timestamp()), None)], "Europe/London")
    df = Y.macro_rows(f, "LSE.CBKD.USD", "usd_per_gdr", "YAHOO_FX", "USD")
    assert list(df["period_date"]) == [date(2021, 7, 1)] and df["value"][0] == Decimal("2.5")
    assert df["available_at"][0] == datetime(2021, 7, 1, 22, 59, tzinfo=UTC)  # 23:59 BST
    g = chart(tmp_path / "b.json", "GC=F", [(int(ny.timestamp()), 1900.5)], "America/New_York")
    gd = Y.macro_rows(g, "GLOBAL.GOLD.USD_OZ", "usd_per_oz", "YAHOO_MARKET", "USD")
    assert gd["available_at"][0] == datetime(2021, 1, 5, 4, 59, tzinfo=UTC)  # 23:59 EST
    with pytest.raises(ValueError, match="currency"):
        Y.macro_rows(chart(tmp_path / "c.json", "CBKD.L", [(int(lon.timestamp()), 2.5)], "Europe/London", "GBp"),
                     "S", "u", "YAHOO_FX", "USD")


def test_yahoo_index_rows_empty_and_partial_day(tmp_path):
    cairo_day = datetime(2021, 3, 1, 10, tzinfo=ZoneInfo("Africa/Cairo"))
    f = chart(tmp_path / "i.json", "^CASE30", [(int(cairo_day.timestamp()), 11000.123)], "Africa/Cairo")
    df = Y.index_rows(f, "EGX30")
    assert list(df["trade_date"]) == [date(2021, 3, 1)] and df["close"][0] == Decimal("11000.123000")
    assert df["source_id"][0] == "YAHOO_INDEX" and df["available_at"][0] == datetime(2021, 3, 1, 21, 59, tzinfo=UTC)
    today = datetime.now(UTC)  # a bar for today is stamped 23:59 later than the file's mtime: partial, dropped
    p = chart(tmp_path / "t.json", "^CASE30", [(int(today.timestamp()), 1.0)], "UTC")
    os.utime(p, (today.timestamp(), today.timestamp()))
    assert Y.index_rows(p, "EGX30").empty
    nodata = tmp_path / "n.json"
    nodata.write_text(json.dumps({"chart": {"result": None, "error": {"code": "Not Found"}}}))
    assert Y.index_rows(nodata, "EGX70").empty


def frame(d, v, avail):
    return pd.DataFrame({"v": v, "a": pd.to_datetime(avail, utc=True)}, index=d)


def test_gdr_ratio_accepts_integer_ratio_and_refuses_otherwise():
    days = [date(2022, 2, 1) + timedelta(days=i) for i in range(5)]
    av = [datetime(2022, 2, 1, tzinfo=UTC)] * 5
    gdr, official = frame(days, [1.0] * 5, av), frame(days, [50.0] * 5, av)
    assert D.gdr_ratio(frame(days, [50.0] * 5, av), gdr, official)[0] == 1
    assert D.gdr_ratio(frame(days, [25.0] * 5, av), gdr, official)[0] == 2
    ratio, ev = D.gdr_ratio(frame(days, [37.0] * 5, av), gdr, official)  # 0.74 / 1.48 / 3.7 / 7.4: none within 5%
    assert ratio is None and ev["accepted"] is None and set(ev["medians_by_ratio"]) == {1, 2, 5, 10}
    late = [date(2023, 1, 1) + timedelta(days=i) for i in range(5)]  # no date before 2022-03-01
    late_ratio, late_ev = D.gdr_ratio(frame(late, [50.0] * 5, av), frame(late, [1.0] * 5, av), frame(late, [50.0] * 5, av))
    assert late_ratio == 1 and late_ev["window"] == "ALL_AVAILABLE_POST_2022"  # no pre-2022 overlap: labelled fallback


def put(lake, table, rows, src):
    lake.append(table, pd.DataFrame(rows), source_id=src, source_path="p", source_sha256="x", recorded_at=OBS)


def macro(sid, d, v, src, av, obs=OBS):
    return {"source_id": src, "series_id": sid, "period_date": d, "value": Decimal(v), "unit": "u", "available_at": av, "observed_at": obs}


def comi_bar(d, close, av):
    c = Decimal(close)
    return {"source_id": "EGX_OFFICIAL", "isin": "EGCOMI", "ticker": "COMI", "trade_date": d, "open": None, "high": None, "low": None,
            "close": c, "volume": None, "value": None, "currency": "EGP", "price_basis": "RAW", "source_flags": None,
            "available_at": av, "observed_at": None}


def lake_with(tmp_path, comi_close, gdr_close="1", fx="50"):
    lake = Lakehouse.create(tmp_path / "lake")
    d = date(2022, 2, 1)
    av = datetime(2022, 2, 1, 15, tzinfo=UTC)
    put(lake, "securities", [{"source_id": "SECURITY_MASTER", "isin": "EGCOMI", "ticker": "COMI", "name": "CIB", "first_trade_date": d,
                              "last_trade_date": d, "status": "ACTIVE", "available_at": av, "observed_at": None}], "SECURITY_MASTER")
    put(lake, "bars_raw", [comi_bar(d, comi_close, av)], "EGX_OFFICIAL")
    gav = datetime(2022, 2, 1, 23, 59, tzinfo=UTC)
    put(lake, "macro_series", [macro("LSE.CBKD.USD", d, gdr_close, "YAHOO_FX", gav, OBS + timedelta(1))], "YAHOO_FX")
    put(lake, "macro_series", [macro("EG.USDEGP.DAILY", d, fx, "YAHOO_FX", av)], "YAHOO_FX")
    put(lake, "macro_series", [macro("GLOBAL.GOLD.USD_OZ", d, "2000", "YAHOO_MARKET", gav)], "YAHOO_MARKET")
    return lake


def test_gdr_implied_fx_series_availability_and_refusal(tmp_path):
    lake = lake_with(tmp_path, "50")
    rows, ev = D.gdr_implied_fx(lake.connect(), datetime(2026, 12, 1, tzinfo=UTC))
    assert ev["accepted"] == 1 and len(rows) == 1 and rows["value"][0] == Decimal("50")
    assert rows["source_id"][0] == "DERIVED" and rows["series_id"][0] == "EG.USDEGP.GDR_IMPLIED"
    assert rows["available_at"][0] == datetime(2022, 2, 1, 23, 59, tzinfo=UTC)  # the later input
    # knowledge before the GDR price was public: no input, no row
    early = D.gdr_implied_fx(lake.connect(), datetime(2022, 2, 1, 20, tzinfo=UTC))[0]
    assert early.empty
    refused, ev2 = D.gdr_implied_fx(lake_with(tmp_path / "b", "37").connect(), datetime(2026, 12, 1, tzinfo=UTC))
    assert refused.empty and "refused" in ev2


def test_gold_parity_arithmetic_and_flag(tmp_path):
    rows = D.gold_parity(lake_with(tmp_path, "50").connect(), datetime(2026, 12, 1, tzinfo=UTC))
    v = {s: x for s, x in zip(rows["series_id"], rows["value"])}
    g24 = Decimal(2000 * 50) / Decimal("31.1034768")
    assert abs(v["EG.GOLD24K.EGP_GRAM_PARITY"] - g24) < Decimal("1e-6")
    assert abs(v["EG.GOLD21K.EGP_GRAM_PARITY"] - g24 * 21 / 24) < Decimal("1e-6")
    assert abs(v["EG.GOLD18K.EGP_GRAM_PARITY"] - g24 * 18 / 24) < Decimal("1e-6")
    assert rows["unit"].str.contains("PARITY_NOT_LOCAL_PRICE").all() and set(rows["source_id"]) == {"DERIVED"}


def test_inactive_status_after_60_sessions(tmp_path):
    def bars(isin, d, close="10"):
        return {"isin": isin, "ticker": isin, "trade_date": d, "close": Decimal(close), "available_at": datetime(2026, 11, 26, tzinfo=UTC)}
    df = pd.DataFrame([bars("NEW", date(2026, 11, 26)), bars("RECENT", date(2026, 11, 20)), bars("MID", date(2026, 10, 1)),
                       bars("OLD", date(2025, 1, 5)), bars("ZERO", date(2026, 11, 26), "0")])
    problems: list = []
    out = security_rows(tmp_path / "no-collector", None, df, problems=problems)
    st = dict(zip(out["isin"], out["status"]))
    assert st["NEW"] == "ACTIVE" and st["RECENT"] == "ACTIVE" and st["MID"] == "UNKNOWN" and st["OLD"] == "INACTIVE"
    assert st["ZERO"] == "INACTIVE"  # its only bar is not usable
    assert [p["isin"] for p in problems if p["code"] == "INACTIVE_NO_RECENT_BARS"] == ["OLD", "ZERO"]


def test_build_extras_end_to_end_offline(tmp_path):
    from egxlab.lakehouse.extras_build import build_extras
    lake = lake_with(tmp_path, "50")  # COMI bar + official FX + gold already in the lake
    t = int(datetime(2022, 2, 1, 10, tzinfo=ZoneInfo("Europe/London")).timestamp())
    ys = tmp_path / "raw" / "yahoo_series"
    ys.mkdir(parents=True)
    chart(ys / "CBKD.L_20260101T000000Z.json", "CBKD.L", [(t, 1.0)], "Europe/London")
    chart(ys / "^CASE30_20260101T000000Z.json", "^CASE30", [(t, 11000.0)], "Africa/Cairo")
    (tmp_path / "dl").mkdir()
    (tmp_path / "enr").mkdir()
    (tmp_path / "enr" / "tradingview_egypt_fundamentals.json").write_text(json.dumps(
        {"fetched_at_utc": "2026-11-30T17:00:00+00:00", "rows": [{"symbol": "COMI", "market_cap_basic": 1.1234567891, "shares_outstanding": 2.0}]}))
    (tmp_path / "imf").mkdir()
    (tmp_path / "imf" / "EGY_MFS_IR.csv").write_text("INDICATOR,FREQUENCY,TIME_PERIOD,OBS_VALUE\nDISR_RT_PT_A_PT,M,2024-M03,27.25\n")
    path = build_extras(lake.home, raw_dir=tmp_path / "raw", imf_dir=tmp_path / "imf", enrichment_dir=tmp_path / "enr",
                        downloads_dir=tmp_path / "dl", recorded_at=datetime(2026, 12, 1, tzinfo=UTC))
    rep = json.loads(path.read_text())
    assert rep["tables"]["fundamentals_snapshot"]["rows"] == 2 and rep["tables"]["index_levels/EGX30"]["rows"] == 1
    assert rep["tables"]["EG.USDEGP.GDR_IMPLIED"]["rows"] == 1 and rep["tables"]["EG.CBE.DISCOUNT_RATE"]["rows"] == 1
    assert set(rep["probes_without_data"]) == {"^EGX70", "EGX70.CA", "^EGX100", "GC=F"} and rep["gdr_implied_fx"]["accepted"] == 1
    again = json.loads(build_extras(lake.home, raw_dir=tmp_path / "raw", imf_dir=tmp_path / "imf", enrichment_dir=tmp_path / "enr",
                                    downloads_dir=tmp_path / "dl", recorded_at=datetime(2026, 12, 2, tzinfo=UTC)).read_text())
    assert not any(r["created"] for r in again["receipts"])  # identical inputs: nothing new is written
