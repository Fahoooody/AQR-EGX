"""Lakehouse macro series and corporate actions (T-143 B3): fixtures in tmp_path, no network."""
import json
from datetime import date, datetime, time, timezone
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from egxlab.lakehouse import Lakehouse, actions_asof, macro_asof
from egxlab.lakehouse import macro_build as MB
from egxlab.lakehouse.sources import actions as A
from egxlab.lakehouse.sources import macro as M

CAIRO = ZoneInfo("Africa/Cairo")
UTC = timezone.utc
TMAP = {"ABUK": "EGS_ABUK", "WKOL": "EGS_WKOL"}


def cairo(d, h=0, m=0):
    return datetime.combine(d, time(h, m), CAIRO).astimezone(UTC)


def csv(path, header, rows):
    path.write_text(",".join(header) + "\n" + "\n".join(",".join(r) for r in rows) + "\n", encoding="utf-8")
    return path


def imf_files(d):
    d.mkdir(parents=True, exist_ok=True)
    csv(d / "EGY_CPI.csv", ["INDEX_TYPE", "COICOP_1999", "TYPE_OF_TRANSFORMATION", "FREQUENCY", "TIME_PERIOD", "OBS_VALUE"],
        [["CPI", "_T", "IX", "M", "2024-M03", "130.5"], ["CPI", "_T", "IX", "M", "2024-M12", "140.25"],
         ["CPI", "_T", "IX", "M", "2024-M04", ""], ["CPI", "CP01", "IX", "M", "2024-M03", "999"],
         ["CPI", "_T", "IX", "A", "2024", "888"]])
    csv(d / "EGY_MFS_IR.csv", ["INDICATOR", "FREQUENCY", "TIME_PERIOD", "OBS_VALUE"],
        [["GSTBILY_RT_PT_A_PT", "M", "2024-M03", "29.108"], ["GSTBILY_RT_PT_A_PT", "A", "2024", "5"],
         ["DISR_RT_PT_A_PT", "M", "2024-M03", "7"]])
    csv(d / "EGY_ER.csv", ["INDICATOR", "TYPE_OF_TRANSFORMATION", "FREQUENCY", "TIME_PERIOD", "OBS_VALUE"],
        [["XDC_USD", "EOP_RT", "M", "2024-M02", "30.9"], ["XDC_USD", "PA_RT", "M", "2024-M02", "30.8"]])
    return d


def yahoo_file(path):
    ts = [int(datetime(2026, 3, 1, tzinfo=UTC).timestamp()), int(datetime(2026, 3, 2, tzinfo=UTC).timestamp()),
          int(datetime(2026, 3, 3, tzinfo=UTC).timestamp()),
          int(datetime(2026, 6, 14, 23, tzinfo=UTC).timestamp())]  # summer bar: London midnight of Mon 15 Jun = 23:00 UTC Sunday
    path.write_text(json.dumps({"chart": {"result": [{"meta": {"exchangeTimezoneName": "Europe/London"}, "timestamp": ts,
                                                      "indicators": {"quote": [{"close": [50.25, None, 51.5, 52.0]}]}}]}}),
                    encoding="utf-8")
    return path


def test_imf_mapping(tmp_path):
    d = imf_files(tmp_path / "imf")
    cpi = M.cpi_rows(d / "EGY_CPI.csv")
    assert list(cpi["period_date"]) == [date(2024, 3, 1), date(2024, 12, 1)]  # blank value dropped, CP01 and annual ignored
    assert list(cpi["value"]) == [Decimal("130.5"), Decimal("140.25")] and set(cpi["series_id"]) == {"EG.CPI.INDEX"}
    assert cpi["available_at"][0] == cairo(date(2024, 4, 10))  # month end + 10 days, 00:00 Cairo
    tb = M.tbill_rows(d / "EGY_MFS_IR.csv")
    assert len(tb) == 1 and tb["value"][0] == Decimal("0.29108") and tb["unit"][0] == "annual_decimal"  # percent -> decimal
    assert M.IMF_LAG_RULE == "pub_lag/imf-monthly-30d"
    assert tb["available_at"][0] == cairo(date(2024, 4, 30)) and tb["source_id"][0] == "IMF_SDMX"  # month end + 30 days, 00:00 Cairo
    assert M.cbe_rate_rows(d / "EGY_MFS_IR.csv")["available_at"][0] == cairo(date(2024, 4, 30))
    er = M.usdegp_monthly_rows(d / "EGY_ER.csv")
    assert len(er) == 1 and er["value"][0] == Decimal("30.9") and er["period_date"][0] == date(2024, 2, 1)
    assert er["available_at"][0] == cairo(date(2024, 3, 30))
    assert cpi["observed_at"][0].tzinfo is not None


def test_yahoo_fx_mapping(tmp_path):
    fx = M.yahoo_fx_rows(yahoo_file(tmp_path / "EGP=X.json"))
    # null close dropped, not zero-filled; the summer 23:00 UTC bar belongs to Monday 15 Jun, not to Sunday
    assert list(fx["period_date"]) == [date(2026, 3, 1), date(2026, 3, 3), date(2026, 6, 15)]
    assert list(fx["value"]) == [Decimal("50.25"), Decimal("51.5"), Decimal("52")]
    assert fx["available_at"][0] == datetime(2026, 3, 1, 23, 59, tzinfo=UTC)
    assert set(fx["series_id"]) == {"EG.USDEGP.DAILY"} and set(fx["source_id"]) == {"YAHOO_FX"}


def enrichment(d):
    d.mkdir(parents=True, exist_ok=True)
    hist = [{"ex_date": "2026-04-20", "amount_decimal": "2.300", "currency": "EGP", "declared_date": None,
             "record_date": "2026-04-21", "pay_date": "2026-04-22"},
            {"ex_date": "2025-10-22", "amount_decimal": "6.000", "currency": "EGP", "declared_date": None,
             "record_date": "2025-10-23", "pay_date": "2025-10-26"}]
    (d / "stockanalysis_dividends.json").write_text(json.dumps({"updated_at_utc": "2026-11-30T17:00:00+00:00", "tickers": {
        "ABUK": {"checked_at_utc": "2026-11-30T17:32:55+00:00", "history": hist},
        "NOPE": {"history": hist[:1]}}}), encoding="utf-8")
    (d / "eodhd_splits.json").write_text(json.dumps({"updated_at_utc": "2026-11-29T17:00:00+00:00", "tickers": {"WKOL": {
        "checked_at_utc": "2026-11-29T17:29:14+00:00",
        "splits": [{"date": "2015-03-23", "split": "2.000000/1.000000"}, {"date": "2026-11-04", "split": "3.000000/2.000000"}]}}}),
        encoding="utf-8")
    base = {"section": "PAST", "status_label": "Pays out", "currency": "EGP"}
    (d / "foudalens_corporate_actions.json").write_text(json.dumps({"fetched_at_utc": "2026-11-30T17:32:51+00:00", "items": [
        {**base, "event_type": "Cash dividend", "event_date": "2026-04-22", "ticker": "ABUK", "amount_decimal": "2.31",
         "details": "Coupon 1 � record date 21 Apr"},
        {**base, "event_type": "Cash dividend", "event_date": "2026-04-22", "ticker": "ABUK", "amount_decimal": "2.31",
         "details": "no date here"},
        {**base, "event_type": "Bonus shares", "event_date": "2026-11-04", "ticker": "WKOL", "amount_decimal": None, "details": ""},
        {**base, "event_type": "General assembly", "event_date": "2026-04-01", "ticker": "ABUK", "amount_decimal": None, "details": ""},
    ]}), encoding="utf-8")
    (d / "corporate_actions_summary.json").write_text(json.dumps({"official_actions": [{"action_type": "STOCK_SPLIT"}]}),
                                                      encoding="utf-8")
    return d


def collector(root):
    def cap(name, isin, symbol, fetched, events):
        c = root / "captures" / name
        c.mkdir(parents=True)
        (c / "provenance.json").write_text(json.dumps({"source": "yahoo", "isin": isin, "symbol": symbol,
                                                       "fetched_at_utc": fetched}), encoding="utf-8")
        (c / "events.json").write_text(json.dumps(events), encoding="utf-8")
    ev = lambda kind, d, **k: {"event_kind": kind, "date": d, "currency": "EGP", "record_status": "QUARANTINED",
                               "quality_flags": json.dumps(["instrument_type_mismatch"]), "amount": None, "numerator": None,
                               "denominator": None, **k}
    cap("20261001T000000Z_1", "EGS_ABUK", "ABUK.CA", "2026-10-01T00:00:00+00:00",
        [ev("DIVIDEND", "2026-04-20", amount=2.0), ev("SPLIT", "2020-01-05", numerator=4, denominator=1)])
    cap("20261002T000000Z_2", "EGS_ABUK", "ABUK.CA", "2026-10-02T00:00:00+00:00",
        [ev("DIVIDEND", "2026-04-20", amount=2.3), ev("DIVIDEND", "2020-02-02", amount=-1)])
    cap("20261003T000000Z_3", "EGS_WKOL", "WKOL.CA", "2026-10-03T00:00:00+00:00",
        [ev("SPLIT", "2015-03-23", numerator=2, denominator=1)])
    return root


def test_action_mapping_per_source(tmp_path):
    enr, col = enrichment(tmp_path / "enr"), collector(tmp_path / "col")
    tmap = A.ticker_isin_map(col)
    assert tmap == TMAP
    sa, st = A.stockanalysis_actions(enr / "stockanalysis_dividends.json", {**TMAP})
    assert len(sa) == 2 and st["unmapped_ticker_skipped"] == 1
    r = sa[sa["ex_date"] == date(2026, 4, 20)].iloc[0]
    assert (r.source_id, r.kind, r.cash_amount, r.currency) == ("STOCKANALYSIS", "DIVIDEND", Decimal("2.3"), "EGP")
    assert r.available_at == cairo(date(2026, 4, 20)) and "record_date=2026-04-21" in r.source_flags and pd.isna(r.split_factor)
    eo, _ = A.eodhd_actions(enr / "eodhd_splits.json", TMAP)
    r = eo[eo["ex_date"] == date(2026, 11, 4)].iloc[0]
    assert (r.kind, r.split_factor, r["isin"]) == ("SPLIT", Decimal("1.5"), "EGS_WKOL") and pd.isna(r.cash_amount)
    fo, st = A.foudalens_actions(enr / "foudalens_corporate_actions.json", TMAP)
    assert fo.empty and st["split_or_bonus_without_ratio_skipped"] == 1 and st["dividend_without_ex_date_skipped"] == 2
    ya, st = A.yahoo_actions(col)
    d = ya[ya["kind"] == "DIVIDEND"].set_index("ex_date")
    assert d.loc[date(2026, 4, 20), "cash_amount"] == Decimal("2.3")  # the later capture replaces the earlier one
    assert "record_status=QUARANTINED" in d.loc[date(2026, 4, 20), "source_flags"] and st["unusable_skipped"] == 1
    sp = ya[ya["kind"] == "SPLIT"].set_index("isin")
    assert sp.loc["EGS_ABUK", "split_factor"] == Decimal("4") and pd.isna(sp.loc["EGS_ABUK", "currency"])  # a split has no currency


def act(src, kind="DIVIDEND", v="2.3", ex=date(2026, 4, 20), isin="I1", cur="EGP"):
    split = kind == "SPLIT"
    return {"source_id": src, "isin": isin, "ex_date": ex, "kind": kind, "split_factor": Decimal(v) if split else None,
            "cash_amount": None if split else Decimal(v), "currency": cur}


def test_reconcile_actions():
    rows = [act("A"), act("B", v="2.31"), act("C", v="5"),  # A,B agree within 1%; C dissents
            act("A", ex=date(2026, 5, 1), v="1"),  # single source
            act("A", ex=date(2026, 6, 1), v="1"), act("B", ex=date(2026, 6, 1), v="2"),  # disagree, nothing to pick
            act("A", "SPLIT", "2", isin="I2", cur=None), act("B", "SPLIT", "2.00000000", isin="I2"),  # vendor currency ignored
            act("A", "SPLIT", "2", ex=date(2026, 7, 1), isin="I2"), act("B", "SPLIT", "2.01", ex=date(2026, 7, 1), isin="I2"),  # exact only
            act("A", ex=date(2026, 8, 1), v="1"), act("B", ex=date(2026, 8, 1), v="1", cur="USD")]  # currency differs
    out = A.reconcile_actions(pd.DataFrame(rows)).set_index(["isin", "ex_date", "kind"])
    g = out.loc[("I1", date(2026, 4, 20), "DIVIDEND")]
    assert g.tier == "AGREE" and g["flags"] == "DISSENT:C" and g.value == Decimal("2.305") and g.n_sources == 3
    assert out.loc[("I1", date(2026, 5, 1), "DIVIDEND")].tier == "SINGLE_SOURCE"
    c = out.loc[("I1", date(2026, 6, 1), "DIVIDEND")]
    assert c.tier == "CONFLICT" and c["flags"] == "ACTION_CONFLICT" and c.value is None
    assert out.loc[("I2", date(2026, 4, 20), "SPLIT")].tier == "AGREE"
    assert out.loc[("I2", date(2026, 7, 1), "SPLIT")].tier == "CONFLICT"
    assert out.loc[("I1", date(2026, 8, 1), "DIVIDEND")].tier == "CONFLICT"
    assert len(out) == 6
    q = A.reconcile_actions(pd.DataFrame([{**act("Y"), "source_flags": "record_status=QUARANTINED"}])).iloc[0]
    assert q.tier == "SINGLE_SOURCE" and q.vendor_flags == "Y:record_status=QUARANTINED"


def test_macro_build_idempotent_and_reads_back(tmp_path):
    imf, enr, col = imf_files(tmp_path / "raw" / "imf"), enrichment(tmp_path / "enr"), collector(tmp_path / "col")
    fx = yahoo_file(tmp_path / "fx.json")
    kw = dict(imf_dir=imf, enrichment_dir=enr, collector_root=col, fx_raw=fx)
    home = tmp_path / "lake"
    r1 = json.loads(MB.build_macro_and_actions(home, **kw).read_text(encoding="utf-8"))
    assert all(x["created"] for x in r1["receipts"]) and len(r1["receipts"]) == 7, [(x["table"], x["source_id"], x["rows"]) for x in r1["receipts"]]
    assert r1["macro"]["EG.CPI.INDEX"] == {"rows": 2, "first": "2024-03-01", "last": "2024-12-01", "source_file": str(imf / "EGY_CPI.csv")}
    assert r1["macro"]["EG.USDEGP.DAILY"]["rows"] == 3
    assert set(r1["actions"]) >= {"STOCKANALYSIS", "EODHD", "FOUDALENS", "YAHOO_EVENTS", "ENRICHMENT_SUMMARY", "reconciler"}
    assert r1["actions"]["reconciler"]["DIVIDEND/AGREE"] == 1  # 2026-04-20: STOCKANALYSIS 2.3 and YAHOO 2.3
    assert r1["actions"]["reconciler"]["SPLIT/AGREE"] == 1  # WKOL 2015: EODHD 2/1 (no currency) and YAHOO 2:1 (as-of read-back)
    r2 = json.loads(MB.build_macro_and_actions(home, **kw).read_text(encoding="utf-8"))
    assert not any(x["created"] for x in r2["receipts"])
    assert len(list((home / "batches" / "macro_series").glob("*.parquet"))) == 4
    con = Lakehouse(home).connect()
    ts = datetime(2030, 1, 1, tzinfo=UTC)
    assert len(macro_asof(con, ts)) == 2 + 1 + 1 + 3
    assert len(macro_asof(con, datetime(2024, 4, 1, tzinfo=UTC))) == 1  # only what was published by then (er, Mar 30; tbill is Apr 30)
    assert len(macro_asof(con, datetime(2024, 5, 1, tzinfo=UTC))) == 3  # plus tbill and the March CPI
    assert len(actions_asof(con, ts)) > 0


def test_fetch_failure_is_recorded_not_fatal(tmp_path, monkeypatch):
    def boom(*a, **k):
        raise OSError("no network in tests")
    monkeypatch.setattr(M.urllib.request, "urlopen", boom)
    imf, enr, col = imf_files(tmp_path / "raw" / "imf"), enrichment(tmp_path / "enr"), collector(tmp_path / "col")
    rep = json.loads(MB.build_macro_and_actions(tmp_path / "lake", imf_dir=imf, enrichment_dir=enr, collector_root=col,
                                                fetch_fx=True).read_text(encoding="utf-8"))
    assert "no network in tests" in rep["fx"]["fetch_error"] and "EG.USDEGP.DAILY" not in rep["macro"]


def test_actions_accept_collector_root_or_its_data_folder(tmp_path):
    from egxlab.lakehouse.sources.actions import _captures_root
    (tmp_path / "data" / "captures").mkdir(parents=True)
    assert _captures_root(tmp_path) == tmp_path / "data"
    assert _captures_root(tmp_path / "data") == tmp_path / "data"
