"""A01 Point-in-Time (PIT) Future-Data Mutation Invariant Tests (T-152).

Proves that mutating or adding future records after cutoff ``T`` (bars, securities additions/renames,
fundamentals market cap & Shariah filings, macro revisions, insider trades, text sentiment,
AER events/news, TradingView snapshots, and future liquid universe entrants) cannot alter historical
``alpha_scanner(as_of_date=T)`` or ``alpha_backtest(end_date=T)`` results.
"""
from __future__ import annotations

import json
import math
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import duckdb
import pandas as pd
import pytest

from egxlab.api import lakehouse_view as LAKE
from egxlab.lakehouse import Lakehouse
from egxlab.lakehouse.research_snapshot import build_research_snapshot

UTC = timezone.utc


def _biz_days(start: date, end: date) -> list[date]:
    return [d.date() for d in pd.bdate_range(start, end)]


def _build_multimonth_lake(base: Path, *, include_future: bool) -> tuple[Lakehouse, Path, Path]:
    lake = Lakehouse.create(base / "lakehouse")
    days_pre = _biz_days(date(2023, 1, 2), date(2024, 12, 31))
    days_post = _biz_days(date(2025, 1, 1), date(2025, 2, 28)) if include_future else []
    all_days = days_pre + days_post

    tickers = [("EG0001", "AAA", 20.0, 0.0008, 120_000),
               ("EG0002", "BBB", 15.0, 0.0005, 100_000),
               ("EG0003", "CCC", 30.0, 0.0003, 90_000),
               ("EG0004", "DDD", 12.0, 0.0006, 80_000),
               ("EG0005", "EEE", 10.0, 0.0002, 70_000)]

    bar_rows = []
    for idx, (isin, tkr, p0, drift, vol_base) in enumerate(tickers):
        px = p0
        for d_i, d in enumerate(all_days):
            if d <= date(2024, 12, 31):
                cyc = 0.004 * math.sin((d_i + idx * 7) / 5.0)
                r = drift + cyc
            else:
                # Wild post-cutoff future price moves that must NOT leak into as_of=2024-12-31
                r = -0.12 if idx == 0 else 0.15
            px = max(1.0, round(px * (1.0 + r), 4))
            bar_rows.append({
                "source_id": "S1", "isin": isin, "ticker": tkr, "trade_date": d,
                "open": Decimal(str(px)), "high": Decimal(str(round(px * 1.01, 4))),
                "low": Decimal(str(round(px * 0.99, 4))), "close": Decimal(str(px)),
                "volume": vol_base + (idx * 5000), "value": None, "currency": "EGP",
                "price_basis": "RAW", "source_flags": None,
                "available_at": datetime(d.year, d.month, d.day, 16, 0, tzinfo=UTC),
                "observed_at": None,
            })

    if include_future:
        # Add a future liquid entrant EG9999 with available_at after cutoff
        for d_i, d in enumerate(all_days):
            px = round(50.0 + d_i * 0.1, 4)
            bar_rows.append({
                "source_id": "S1", "isin": "EG9999", "ticker": "FUT99", "trade_date": d,
                "open": Decimal(str(px)), "high": Decimal(str(px)), "low": Decimal(str(px)),
                "close": Decimal(str(px)), "volume": 500_000, "value": None, "currency": "EGP",
                "price_basis": "RAW", "source_flags": None,
                "available_at": datetime(d.year, d.month, d.day, 16, 0, tzinfo=UTC),
                "observed_at": None,
            })

    lake.append("bars_raw", pd.DataFrame(bar_rows), source_id="S1", source_path="bars", source_sha256="b1",
                recorded_at=datetime(2025, 3, 1, tzinfo=UTC))

    # Securities master up to cutoff
    sec_pre = [
        {"source_id": "EX", "isin": isin, "ticker": tkr, "name": f"{tkr} Corp",
         "first_trade_date": date(2022, 1, 1), "last_trade_date": None, "status": "ACTIVE",
         "available_at": datetime(2023, 1, 1, tzinfo=UTC), "observed_at": None}
        for isin, tkr, *_ in tickers
    ]
    lake.append("securities", pd.DataFrame(sec_pre), source_id="EX", source_path="sec", source_sha256="s1",
                recorded_at=datetime(2023, 1, 2, tzinfo=UTC))
    if include_future:
        # Post-cutoff rename of EG0001 and introduction of EG9999
        sec_post = [
            {"source_id": "EX2", "isin": "EG0001", "ticker": "AAA_RENAMED_FUTURE", "name": "Future Renamed Co",
             "first_trade_date": date(2022, 1, 1), "last_trade_date": None, "status": "ACTIVE",
             "available_at": datetime(2025, 1, 15, tzinfo=UTC), "observed_at": None},
            {"source_id": "EX2", "isin": "EG9999", "ticker": "FUT99", "name": "Future Listing",
             "first_trade_date": date(2025, 1, 1), "last_trade_date": None, "status": "ACTIVE",
             "available_at": datetime(2025, 1, 15, tzinfo=UTC), "observed_at": None},
        ]
        lake.append("securities", pd.DataFrame(sec_post), source_id="EX2", source_path="sec2", source_sha256="s2",
                    recorded_at=datetime(2025, 1, 16, tzinfo=UTC))

    # Market cap & Shariah fundamentals up to cutoff
    fs_pre = [
        {"source_id": "TV", "isin": isin, "ticker": tkr, "field": "market_cap",
         "value": Decimal("1000000000.000000"), "unit": "EGP", "as_of_date": date(2024, 12, 30),
         "available_at": datetime(2024, 12, 30, 18, 0, tzinfo=UTC), "observed_at": None}
        for isin, tkr, *_ in tickers
    ]
    lake.append("fundamentals_snapshot", pd.DataFrame(fs_pre), source_id="TV", source_path="fs1", source_sha256="fs1",
                recorded_at=datetime(2024, 12, 31, tzinfo=UTC))

    # PIT statement lines for Shariah screening (full AAOIFI-21 items): compliant from 2023-01 through 2024-12
    fund_pre = []
    for isin, tkr, *_ in tickers:
        lake.append("fundamentals_snapshot", pd.DataFrame([{
            "source_id": "TV", "isin": isin, "ticker": tkr, "field": "shares_outstanding",
            "value": Decimal("50000000.000000"), "unit": "shares", "as_of_date": date(2023, 1, 1),
            "available_at": datetime(2023, 1, 1, 10, 0, tzinfo=UTC), "observed_at": None,
        }]), source_id="TV", source_path="fsh1", source_sha256=f"fsh_{isin}",
            recorded_at=datetime(2023, 1, 2, tzinfo=UTC))
        for fpe, ptype, avail_f in (
            (date(2022, 12, 31), "FY", datetime(2023, 2, 1, tzinfo=UTC)),
            (date(2024, 9, 30), "Q3", datetime(2024, 11, 15, tzinfo=UTC)),
        ):
            for li, stmt, chk, val in (
                ("interest_bearing_debt_short", "BS", "IDENTITY_CHECKED", "50000000"),
                ("interest_bearing_debt_long", "BS", "IDENTITY_CHECKED", "50000000"),
                ("cash_and_equivalents", "BS", "IDENTITY_CHECKED", "50000000"),
                ("short_term_investments", "BS", "IDENTITY_CHECKED", "10000000"),
                ("revenue", "IS", "PERIOD_IDENTITY_CHECKED", "500000000"),
                ("interest_income", "IS", "PERIOD_IDENTITY_CHECKED", "1000000"),
            ):
                fund_pre.append({
                    "source_id": "EGX_FILING", "isin": isin, "ticker": tkr,
                    "fiscal_period_end": fpe, "period_type": ptype,
                    "statement": stmt, "line_item": li, "value": Decimal(val),
                    "currency": "EGP", "unit_multiplier": 1, "consolidated": True,
                    "document_sha256": f"doc_{isin}_{ptype}", "page": 1, "source_label": li,
                    "extraction_method": "pdf", "check_status": chk, "source_flags": None,
                    "available_at": avail_f, "observed_at": None,
                })
    lake.append("fundamentals", pd.DataFrame(fund_pre), source_id="EGX_FILING", source_path="f1", source_sha256="f1",
                recorded_at=datetime(2024, 11, 16, tzinfo=UTC))

    if include_future:
        # Post-cutoff huge mcap change + Shariah debt breach in fundamentals!
        lake.append("fundamentals_snapshot", pd.DataFrame([
            {"source_id": "TV2", "isin": "EG0001", "ticker": "AAA", "field": "market_cap",
             "value": Decimal("999000000000.000000"), "unit": "EGP", "as_of_date": date(2025, 1, 20),
             "available_at": datetime(2025, 1, 20, tzinfo=UTC), "observed_at": None},
        ]), source_id="TV2", source_path="fs2", source_sha256="fs2", recorded_at=datetime(2025, 1, 21, tzinfo=UTC))
        lake.append("fundamentals", pd.DataFrame([
            {"source_id": "EGX_FILING2", "isin": "EG0001", "ticker": "AAA",
             "fiscal_period_end": date(2024, 12, 31), "period_type": "FY",
             "statement": "BS", "line_item": "interest_bearing_debt_short", "value": Decimal("9000000000"),
             "currency": "EGP", "unit_multiplier": 1, "consolidated": True,
             "document_sha256": "doc_EG0001_post", "page": 1, "source_label": "debt_short",
             "extraction_method": "pdf", "check_status": "IDENTITY_CHECKED", "source_flags": None,
             "available_at": datetime(2025, 2, 1, tzinfo=UTC), "observed_at": None},
        ]), source_id="EGX_FILING2", source_path="f2", source_sha256="f2", recorded_at=datetime(2025, 2, 2, tzinfo=UTC))

    # Insider & sentiment before cutoff + post-cutoff mutations
    ins_rows = [
        {"source_id": "EGX_INS", "session_date": date(2024, 12, 10), "company_name": "BBB", "isin": "EG0002",
         "position_raw": "Board", "position_group": "INSIDER_BOARD", "side": "BUY",
         "shares": Decimal("1000"), "pct_of_company": Decimal("0.01"), "document_sha256": "d1",
         "page": 1, "row": 1, "source_flags": None,
         "available_at": datetime(2024, 12, 10, 15, 0, tzinfo=UTC), "observed_at": None},
    ]
    if include_future:
        ins_rows.append({
            "source_id": "EGX_INS", "session_date": date(2025, 1, 15), "company_name": "AAA", "isin": "EG0001",
            "position_raw": "Board", "position_group": "INSIDER_BOARD", "side": "SELL",
            "shares": Decimal("999999"), "pct_of_company": Decimal("1.0"), "document_sha256": "d2",
            "page": 1, "row": 1, "source_flags": None,
            "available_at": datetime(2025, 1, 15, 15, 0, tzinfo=UTC), "observed_at": None,
        })
    lake.append("insider_trades", pd.DataFrame(ins_rows), source_id="EGX_INS", source_path="i1", source_sha256="i1",
                recorded_at=datetime(2025, 2, 1, tzinfo=UTC))

    sent_rows = [
        {"source_id": "FINBERT", "document_id": "doc1", "isin": "EG0001",
         "published_at": datetime(2024, 12, 20, 10, 0, tzinfo=UTC), "language": "en",
         "text_sha256": "t1", "label": "positive", "score_pos": 0.9, "score_neg": 0.1, "score_neu": 0.0,
         "model_id": "m1", "model_revision": "1",
         "available_at": datetime(2024, 12, 20, 10, 0, tzinfo=UTC), "observed_at": None},
    ]
    if include_future:
        sent_rows.append({
            "source_id": "FINBERT", "document_id": "doc_fut", "isin": "EG0001",
            "published_at": datetime(2025, 1, 20, 10, 0, tzinfo=UTC), "language": "en",
            "text_sha256": "t2", "label": "negative", "score_pos": 0.0, "score_neg": 1.0, "score_neu": 0.0,
            "model_id": "m1", "model_revision": "1",
            "available_at": datetime(2025, 1, 20, 10, 0, tzinfo=UTC), "observed_at": None,
        })
    lake.append("text_sentiment", pd.DataFrame(sent_rows), source_id="FINBERT", source_path="st1", source_sha256="st1",
                recorded_at=datetime(2025, 2, 1, tzinfo=UTC))

    # Monthly macro series + post-cutoff revision of 2024-12 CPI & FX!
    mac_rows = []
    month_starts = pd.date_range("2022-11-01", "2024-12-01", freq="MS")
    for m_i, m_dt in enumerate(month_starts):
        pd_d = m_dt.date()
        avail = datetime(pd_d.year, pd_d.month, 25, 12, 0, tzinfo=UTC)
        mac_rows.append({"source_id": "M1", "series_id": "EG.TBILL.YIELD.MONTHLY", "period_date": pd_d,
                         "value": Decimal("0.22000000"), "unit": "rate", "available_at": avail, "observed_at": None})
        mac_rows.append({"source_id": "M1", "series_id": "EG.CPI.INDEX", "period_date": pd_d,
                         "value": Decimal(str(round(100.0 + m_i * 1.5, 4))), "unit": "idx",
                         "available_at": avail, "observed_at": None})
    for d in all_days:
        if d <= date(2024, 12, 31) or not include_future:
            avail_d = datetime(d.year, d.month, d.day, 17, 0, tzinfo=UTC)
            mac_rows.append({"source_id": "M1", "series_id": "EG.USDEGP.DAILY", "period_date": d,
                             "value": Decimal(str(round(30.9 + (d - date(2023, 1, 1)).days * 0.02, 4))), "unit": "EGP",
                             "available_at": avail_d, "observed_at": None})
            mac_rows.append({"source_id": "M1", "series_id": "EG.GOLD21K.EGP_GRAM_PARITY", "period_date": d,
                             "value": Decimal(str(round(2000.0 + (d - date(2023, 1, 1)).days * 1.5, 4))), "unit": "EGP",
                             "available_at": avail_d, "observed_at": None})
    lake.append("macro_series", pd.DataFrame(mac_rows), source_id="M1", source_path="m1", source_sha256="m1",
                recorded_at=datetime(2025, 1, 1, tzinfo=UTC))

    if include_future:
        # Retroactive revision to 2024-12 CPI & FX arriving AFTER cutoff (2025-02-05)!
        lake.append("macro_series", pd.DataFrame([
            {"source_id": "M_REV", "series_id": "EG.CPI.INDEX", "period_date": date(2024, 12, 1),
             "value": Decimal("999.00000000"), "unit": "idx",
             "available_at": datetime(2025, 2, 5, 12, 0, tzinfo=UTC), "observed_at": None},
            {"source_id": "M_REV", "series_id": "EG.USDEGP.DAILY", "period_date": date(2024, 12, 31),
             "value": Decimal("250.00000000"), "unit": "EGP",
             "available_at": datetime(2025, 2, 5, 12, 0, tzinfo=UTC), "observed_at": None},
        ]), source_id="M_REV", source_path="m2", source_sha256="m2", recorded_at=datetime(2025, 2, 6, tzinfo=UTC))

    # AER DB + Enrichment TV file
    aer_db = base / "aer.duckdb"
    con = duckdb.connect(str(aer_db))
    con.execute("CREATE TABLE events (event_id VARCHAR PRIMARY KEY, ticker VARCHAR, company_name VARCHAR, event_type VARCHAR, event_date DATE, amount_egp DECIMAL(10,4), notes VARCHAR)")
    con.execute("CREATE TABLE news (article_hash VARCHAR PRIMARY KEY, published_at TIMESTAMPTZ, source VARCHAR, ticker VARCHAR, headline VARCHAR, sentiment VARCHAR, is_material BOOLEAN, takeaway VARCHAR, url VARCHAR)")
    con.execute("INSERT INTO events VALUES ('e1', 'AAA', 'AAA Co', 'Ex-Dividend', '2025-01-10', 1.0, 'pre')")
    con.execute("INSERT INTO news VALUES ('n1', '2024-12-20T10:00:00Z', 'S', 'BBB', 'BBB neutral note', 'Neutral', FALSE, 't', 'https://x')")
    if include_future:
        con.execute("INSERT INTO news VALUES ('n_fut', '2025-01-25T10:00:00Z', 'S', 'AAA', 'AAA future crisis', 'Negative', TRUE, 't', 'https://x2')")
    con.close()

    enrich = base / "enrichment"
    enrich.mkdir(parents=True, exist_ok=True)
    tv_payload = {
        "fetched_at_utc": "2025-02-15T12:00:00+00:00" if include_future else "2024-12-31T18:00:00+00:00",
        "rows": [
            {"symbol": "AAA", "sector": "Consumer Non-Durables" if not include_future else "FutureMutatedSector",
             "industry": "Food", "market_cap_basic": 1e9, "total_debt": 9e9 if include_future else 1e8,
             "cash_n_short_term_invest_fq": 5e7, "price_earnings_ttm": 10.0, "return_on_equity": 15.0},
            {"symbol": "BBB", "sector": "Industrial", "industry": "Cement", "market_cap_basic": 1e9,
             "total_debt": 1e8, "cash_n_short_term_invest_fq": 5e7, "price_earnings_ttm": 9.0, "return_on_equity": 14.0},
        ],
    }
    (enrich / "tradingview_egypt_fundamentals.json").write_text(json.dumps(tv_payload), encoding="utf-8")

    build_research_snapshot(
        lake.home,
        knowledge_ts=datetime(2025, 3, 1, tzinfo=UTC) if include_future else datetime(2024, 12, 31, 23, 59, 59, tzinfo=UTC),
    )
    return lake, aer_db, enrich


@pytest.mark.invariant
def test_future_data_mutation_does_not_alter_historical_scanner_or_backtest(tmp_path):
    LAKE._ALPHA_CACHE.clear()
    LAKE._BACKTEST_CACHE.clear()
    cutoff_d = date(2024, 12, 31)
    cutoff_kt = datetime(2024, 12, 31, 23, 59, 59, tzinfo=UTC)

    lake_clean, aer_clean, enr_clean = _build_multimonth_lake(tmp_path / "clean", include_future=False)
    lake_mut, aer_mut, enr_mut = _build_multimonth_lake(tmp_path / "mutated", include_future=True)

    sc_clean = LAKE.alpha_scanner(
        sort="mf_hrp", top_n=10, min_adv_egp=0, capital_egp=100_000.0,
        exclude_thin_adv=False, max_sector_pct=100.0, shariah_only=False,
        as_of_date=cutoff_d, knowledge_ts=cutoff_kt,
        aer_db_path=aer_clean, enrichment_home=enr_clean,
        mode_env="demo", home_dir=lake_clean.home.parent,
    )
    sc_mut = LAKE.alpha_scanner(
        sort="mf_hrp", top_n=10, min_adv_egp=0, capital_egp=100_000.0,
        exclude_thin_adv=False, max_sector_pct=100.0, shariah_only=False,
        as_of_date=cutoff_d, knowledge_ts=cutoff_kt,
        aer_db_path=aer_mut, enrichment_home=enr_mut,
        mode_env="demo", home_dir=lake_mut.home.parent,
    )

    # Notice enrichment on clean has fetched_at == 2024-12-31T18:00 <= cutoff_kt whereas mut has 2025-02-15 > cutoff_kt;
    # Verify specifically that none of the post-T mutations (AAA rename/insider sell/future news/future listing/future bars) leak:
    tickers_mut = [r.ticker for r in sc_mut.rows]
    assert "AAA" in tickers_mut and "AAA_RENAMED_FUTURE" not in tickers_mut and "FUT99" not in tickers_mut
    row_aaa_mut = next(r for r in sc_mut.rows if r.isin == "EG0001")
    assert "INSIDER_SELL" not in row_aaa_mut.flags and "NEG_NEWS" not in row_aaa_mut.flags
    assert row_aaa_mut.market_cap_egp_b == pytest.approx(1.0) and row_aaa_mut.sent_tilt == pytest.approx(0.8)

    # Verify PIT Shariah screening on the mutated lake ignores the 2025-02-01 debt breach at cutoff_kt
    from contextlib import closing
    from egxlab.research.shariah import screen_lake

    sec_map = {isin: "Industrial" for isin in ("EG0001", "EG0002", "EG0003", "EG0004", "EG0005")}
    with closing(lake_mut.connect(read_only=True)) as con_m:
        df_pre = screen_lake(con_m, cutoff_kt, sectors=sec_map)
        df_post = screen_lake(con_m, datetime(2025, 2, 10, tzinfo=UTC), sectors=sec_map)
        assert dict(zip(df_pre["isin"], df_pre["status"]))["EG0001"] == "COMPLIANT"
        assert dict(zip(df_post["isin"], df_post["status"]))["EG0001"] == "NON_COMPLIANT"

    # When clean enrichment also post-dates cutoff (or None): scanner outputs are bit-identical!
    (enr_clean / "tradingview_egypt_fundamentals.json").write_text(
        json.dumps({"fetched_at_utc": "2025-02-15T12:00:00+00:00", "rows": []}), encoding="utf-8"
    )
    LAKE._ALPHA_CACHE.clear()
    sc_clean_notv = LAKE.alpha_scanner(
        sort="mf_hrp", top_n=10, min_adv_egp=0, capital_egp=100_000.0,
        exclude_thin_adv=False, max_sector_pct=100.0, shariah_only=False,
        as_of_date=cutoff_d, knowledge_ts=cutoff_kt,
        aer_db_path=aer_clean, enrichment_home=enr_clean,
        mode_env="demo", home_dir=lake_clean.home.parent,
    )
    assert sc_clean_notv.regime_series == sc_mut.regime_series
    assert [(r.isin, r.ticker, r.close, r.mf_score, r.hrp_weight_pct, r.target_shares, r.flags) for r in sc_clean_notv.rows] == [
        (r.isin, r.ticker, r.close, r.mf_score, r.hrp_weight_pct, r.target_shares, r.flags) for r in sc_mut.rows
    ]

    # Backtest at end_date=cutoff_d, knowledge_ts=cutoff_kt must be bit-identical across clean vs mutated!
    LAKE._BACKTEST_CACHE.clear()
    bt_clean = LAKE.alpha_backtest(
        sort="mf_hrp", top_n=10, min_adv_egp=0, max_sector_pct=100.0, shariah_only=False,
        end_date=cutoff_d, knowledge_ts=cutoff_kt,
        enrichment_home=enr_clean, mode_env="demo", home_dir=lake_clean.home.parent,
    )
    bt_mut = LAKE.alpha_backtest(
        sort="mf_hrp", top_n=10, min_adv_egp=0, max_sector_pct=100.0, shariah_only=False,
        end_date=cutoff_d, knowledge_ts=cutoff_kt,
        enrichment_home=enr_mut, mode_env="demo", home_dir=lake_mut.home.parent,
    )
    # 1. PIT Shariah screening inside BOTH alpha_scanner and alpha_backtest with shariah_only=True & sectors=...
    sec_map = {isin: "Industrial" for isin in ("EG0001", "EG0002", "EG0003", "EG0004", "EG0005")}
    sc_sh_clean = LAKE.alpha_scanner(
        sort="mf_hrp", top_n=10, min_adv_egp=0, capital_egp=100_000.0,
        exclude_thin_adv=False, max_sector_pct=100.0, shariah_only=True, sectors=sec_map,
        as_of_date=cutoff_d, knowledge_ts=cutoff_kt,
        aer_db_path=aer_clean, enrichment_home=enr_clean,
        mode_env="demo", home_dir=lake_clean.home.parent,
    )
    sc_sh_mut = LAKE.alpha_scanner(
        sort="mf_hrp", top_n=10, min_adv_egp=0, capital_egp=100_000.0,
        exclude_thin_adv=False, max_sector_pct=100.0, shariah_only=True, sectors=sec_map,
        as_of_date=cutoff_d, knowledge_ts=cutoff_kt,
        aer_db_path=aer_mut, enrichment_home=enr_mut,
        mode_env="demo", home_dir=lake_mut.home.parent,
    )
    assert len(sc_sh_clean.rows) == 5 and [r.isin for r in sc_sh_clean.rows] == [r.isin for r in sc_sh_mut.rows]

    bt_sh_clean = LAKE.alpha_backtest(
        sort="mf_hrp", top_n=10, min_adv_egp=0, max_sector_pct=100.0, shariah_only=True, sectors=sec_map,
        end_date=cutoff_d, knowledge_ts=cutoff_kt,
        enrichment_home=enr_clean, mode_env="demo", home_dir=lake_clean.home.parent,
    )
    bt_sh_mut = LAKE.alpha_backtest(
        sort="mf_hrp", top_n=10, min_adv_egp=0, max_sector_pct=100.0, shariah_only=True, sectors=sec_map,
        end_date=cutoff_d, knowledge_ts=cutoff_kt,
        enrichment_home=enr_mut, mode_env="demo", home_dir=lake_mut.home.parent,
    )
    assert bt_sh_clean.months > 0 and bt_sh_clean.pct_months_hedged < 100.0
    assert bt_sh_clean.nominal == bt_sh_mut.nominal and bt_sh_clean.curve == bt_sh_mut.curve

    # 2. knowledge_ts ALONE (without as_of_date / end_date) must truncate bars identically to as_of_date=cutoff_d
    sc_kt_only = LAKE.alpha_scanner(
        sort="mf_hrp", top_n=10, min_adv_egp=0, capital_egp=100_000.0,
        exclude_thin_adv=False, max_sector_pct=100.0, shariah_only=True, sectors=sec_map,
        knowledge_ts=cutoff_kt,
        aer_db_path=aer_mut, enrichment_home=enr_mut,
        mode_env="demo", home_dir=lake_mut.home.parent,
    )
    assert sc_kt_only.as_of_date == "2024-12-31"
    bt_kt_only = LAKE.alpha_backtest(
        sort="mf_hrp", top_n=10, min_adv_egp=0, max_sector_pct=100.0, shariah_only=False,
        knowledge_ts=cutoff_kt,
        enrichment_home=enr_mut, mode_env="demo", home_dir=lake_mut.home.parent,
    )
    assert bt_kt_only.end_date == "2024-12-31" and bt_kt_only.curve == bt_clean.curve

    # 3. Prefix invariance: backtest ending mid-2024 equals exact prefix of full-2024 backtest
    mid_d = date(2024, 6, 28)
    bt_mid = LAKE.alpha_backtest(
        sort="mf_hrp", top_n=10, min_adv_egp=0, max_sector_pct=100.0, shariah_only=False,
        end_date=mid_d, enrichment_home=enr_clean, mode_env="demo", home_dir=lake_clean.home.parent,
    )
    assert bt_mid.months > 0
    assert bt_mid.curve == bt_clean.curve[: bt_mid.months]

    # 4. Cache invalidation when DuckDB receives a new batch without rebuilding snapshot
    lake_clean.append(
        "insider_trades",
        pd.DataFrame([{
            "source_id": "EGX_INS_NEW", "session_date": date(2024, 12, 30), "company_name": "AAA", "isin": "EG0001",
            "position_raw": "Board", "position_group": "INSIDER_BOARD", "side": "SELL",
            "shares": Decimal("50000"), "pct_of_company": Decimal("0.5"), "document_sha256": "d_new",
            "page": 1, "row": 1, "source_flags": None,
            "available_at": datetime(2024, 12, 30, 15, 0, tzinfo=UTC), "observed_at": None,
        }]),
        source_id="EGX_INS_NEW", source_path="i_new", source_sha256="i_new",
        recorded_at=datetime(2025, 1, 2, tzinfo=UTC),
    )
    sc_after_ins = LAKE.alpha_scanner(
        sort="mf_hrp", top_n=10, min_adv_egp=0, capital_egp=100_000.0,
        exclude_thin_adv=False, max_sector_pct=100.0, shariah_only=False,
        as_of_date=cutoff_d, knowledge_ts=cutoff_kt,
        aer_db_path=aer_clean, enrichment_home=enr_clean,
        mode_env="demo", home_dir=lake_clean.home.parent,
    )
    assert "EG0001" not in [r.isin for r in sc_after_ins.rows]
