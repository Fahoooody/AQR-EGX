"""Bar sources, security master and the bars build over synthetic collector / EODHD trees (T-143)."""
import csv
import json
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

from egxlab.config import ROOT
from egxlab.lakehouse import Lakehouse, bars_asof
from egxlab.lakehouse.build import build_bars
from egxlab.lakehouse.sources.bars_collector import collector_bars
from egxlab.lakehouse.sources.bars_eodhd import eodhd_bars

ISIN = "EGS00000A010"
FIELDS = ["isin", "symbol", "currency", "date", "open", "high", "low", "close", "adj_close", "volume", "record_status",
          "quality_flags", "source_name", "row_notes"]
NOW = datetime(2026, 6, 1, tzinfo=timezone.utc)


def bar(d, close, vol=100, **kw):
    return {"isin": ISIN, "symbol": "AAAA.CA", "currency": "EGP", "date": d, "open": close, "high": close, "low": close,
            "close": close, "adj_close": "999", "volume": vol, "record_status": "PARSED_RESEARCH_ONLY", "quality_flags": "[]",
            "source_name": "Alpha", "row_notes": "", **kw}


def capture(root, name, source, rows, *, fetched="2026-03-10T10:00:00+00:00", status="PARSED_RESEARCH_ONLY", errors=(),
            events=(), kind="backfill", isin=ISIN):
    d = root / "captures" / name
    d.mkdir(parents=True)
    prov = {"source": source, "kind": kind, "isin": isin, "symbol": "AAAA.CA"}
    if fetched:
        prov["fetched_at_utc"] = fetched
    (d / "provenance.json").write_text(json.dumps(prov))
    (d / "quality.json").write_text(json.dumps({"status": status, "errors": list(errors), "flags": []}))
    (d / "events.json").write_text(json.dumps(list(events)))
    with (d / "rows.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, FIELDS)
        w.writeheader()
        w.writerows(rows)


def split(day, num, den):
    return {"event_kind": "SPLIT", "event_type": "splits", "date": day, "numerator": num, "denominator": den}


def eodhd(root, day, ticker, rows, captured="2026-03-11T10:00:00+00:00"):
    d = root / day / ticker
    d.mkdir(parents=True)
    (d / "eodhd.json").write_text(json.dumps(rows))
    (d / "case.json").write_text(json.dumps({"isin": ISIN, "captured_at": captured}))


def test_egx_mapping_and_available_at(tmp_path):
    capture(tmp_path, "c1", "egx", [bar("2026-01-05", "10.5")])
    df, hints, prov = collector_bars(tmp_path)
    r = df.iloc[0]
    assert (r.source_id, r.price_basis, r["isin"], r.ticker, r.currency) == ("EGX_OFFICIAL", "RAW", ISIN, "AAAA", "EGP")
    assert r.close == Decimal("10.5") and r.trade_date == date(2026, 1, 5)
    assert r.available_at == datetime(2026, 1, 5, 13, 30, tzinfo=timezone.utc)  # 14:30 Cairo close + 60 min, UTC+2
    assert r.observed_at == datetime(2026, 3, 10, 10, tzinfo=timezone.utc)
    assert hints.iloc[0].name == 0 and hints.iloc[0]["name"] == "Alpha" and prov[0]["files"]


def test_missing_observation_time_fails_loudly(tmp_path):
    capture(tmp_path, "c1", "egx", [bar("2026-01-05", "10")], fetched=None)
    with pytest.raises(ValueError, match="fetched_at_utc"):
        collector_bars(tmp_path)


def test_yahoo_split_unadjustment(tmp_path):
    # split-adjusted stretch: no price drop on the ex-date, so earlier bars are multiplied back
    rows = [bar("2026-01-05", "10", 100), bar("2026-02-02", "10.2", 50)]
    capture(tmp_path, "c1", "yahoo", rows, events=[split("2026-02-01", 2, 1)])
    df, _, _ = collector_bars(tmp_path)
    pre, post = df.sort_values("trade_date").iloc[0], df.sort_values("trade_date").iloc[1]
    assert (pre.close, pre.volume, pre.price_basis) == (Decimal("20"), 50, "UNADJUSTED_FROM_SPLIT_ADJUSTED")
    assert (post.close, post.volume) == (Decimal("10.2"), 50)
    assert post.price_basis == "UNADJUSTED_FROM_SPLIT_ADJUSTED"  # the label is per capture
    assert (df.source_id == "YAHOO_CHART").all()
    assert "SPLIT_ADJUSTED:2026-02-01" in pre.source_flags and "SPLIT_ADJUSTED" not in (post.source_flags or "")  # decided events are flagged too


def test_split_after_observation_is_ignored(tmp_path):
    capture(tmp_path, "c1", "yahoo", [bar("2026-01-05", "10")], events=[split("2026-04-01", 2, 1)])
    df, _, _ = collector_bars(tmp_path)
    assert (df.close.iloc[0], df.price_basis.iloc[0]) == (Decimal("10"), "RAW")


def test_quarantined_yahoo_keeps_rows_with_labels(tmp_path):
    capture(tmp_path, "c1", "yahoo", [bar("2026-01-05", "10", record_status="QUARANTINED", quality_flags='["open_outside_range"]')],
            status="QUARANTINED", errors=["instrument_type_mismatch"])
    df, _, _ = collector_bars(tmp_path)
    assert len(df) == 1
    flags = df.source_flags.iloc[0].split(",")
    assert {"QUARANTINED", "instrument_type_mismatch", "open_outside_range"} <= set(flags)


def test_two_captures_two_versions_asof_returns_later(tmp_path):
    coll = tmp_path / "coll"
    capture(coll, "c1", "egx", [bar("2026-01-05", "10")], fetched="2026-03-10T10:00:00+00:00")
    capture(coll, "c2", "egx", [bar("2026-01-05", "11")], fetched="2026-03-12T10:00:00+00:00")
    df, _, _ = collector_bars(coll)
    assert len(df) == 2
    home = tmp_path / "home"
    build_bars(home, collector_root=coll, recorded_at=NOW)
    con = Lakehouse(home).connect()
    assert bars_asof(con, NOW).close.tolist() == [11.0]


def test_eodhd_uses_close_not_adjusted_close(tmp_path):
    eodhd(tmp_path, "2026-03-11", "AAAA", [{"date": "2026-01-05", "open": 1, "high": 3, "low": 1, "close": 2,
                                           "adjusted_close": 1.5, "volume": 7}])
    df, hints, _ = eodhd_bars(tmp_path)
    r = df.iloc[0]
    assert (r.source_id, r.close, r.price_basis, r.volume, r["isin"]) == ("EODHD", Decimal("2"), "RAW", 7, ISIN)
    assert r.observed_at == datetime(2026, 3, 11, 10, tzinfo=timezone.utc)


def test_malformed_rows_go_to_problems(tmp_path):
    capture(tmp_path, "c1", "egx", [bar("2026-01-05", "10"), bar("not-a-date", "10"), bar("2026-01-06", ""),
                                    bar("2026-01-07", "10", currency="")])
    problems = []
    df, _, _ = collector_bars(tmp_path, problems=problems)
    assert len(df) == 1
    assert problems == [{"capture": "c1", "code": "ROWS_SKIPPED", "source": "egx", "isin": ISIN,
                         "counts": {"date": 1, "price_or_currency": 2}}]


def test_rebuild_is_idempotent_and_protected_home_refused(tmp_path):
    coll, home = tmp_path / "coll", tmp_path / "home"
    capture(coll, "c1", "egx", [bar("2026-01-05", "10")])
    first = build_bars(home, collector_root=coll, recorded_at=NOW)
    again = build_bars(home, collector_root=coll, recorded_at=NOW)
    assert all(b["created"] for b in first["batches"]) and {b["table"] for b in first["batches"]} == {"bars_raw", "securities"}
    assert not any(b["created"] for b in again["batches"])
    assert [b["rows"] for b in again["batches"] if b["table"] == "bars_raw"] == [0]          # nothing new to store
    assert first["sources"]["EGX_OFFICIAL"]["rows"] == 1
    with pytest.raises(ValueError, match="may not be inside"):
        build_bars(ROOT / "data" / "lakehouse_test_home", collector_root=coll, recorded_at=NOW)


def test_consensus_tiers_on_three_sources(tmp_path):
    coll, eod, home = tmp_path / "coll", tmp_path / "eod", tmp_path / "home"
    capture(coll, "e", "egx", [bar("2026-01-05", "10"), bar("2026-01-06", "10")])
    capture(coll, "y", "yahoo", [bar("2026-01-05", "10.01"), bar("2026-01-06", "10.01")])
    eodhd(eod, "2026-03-11", "AAAA", [{"date": "2026-01-05", "open": 10, "high": 10, "low": 10, "close": 10, "volume": 1},
                                      {"date": "2026-01-06", "open": 20, "high": 20, "low": 20, "close": 20, "volume": 1}])
    out = build_bars(home, collector_root=coll, eodhd_root=eod, recorded_at=NOW)
    tiers = out["consensus"]["tiers"]
    assert tiers["A"]["bars"] == 1 and tiers["B"]["bars"] == 1
    assert out["consensus"]["top_outlier_pairs"] == [{"outlier": "EODHD", "agreeing": "EGX_OFFICIAL,YAHOO_CHART", "count": 1}]
    assert set(out["sources"]) == {"EGX_OFFICIAL", "YAHOO_CHART", "EODHD"}
    assert (home / "reports" / f"consensus_summary_{out['stamp']}.json").is_file()


def test_yahoo_raw_stretch_is_left_alone_and_ambiguous_is_flagged(tmp_path):
    # the price halves on the ex-date: this stretch is already raw, multiplying it would double the old prices
    capture(tmp_path, "c1", "yahoo", [bar("2026-01-05", "20"), bar("2026-02-02", "10.1")], events=[split("2026-02-01", 2, 1)])
    df, _, _ = collector_bars(tmp_path)
    assert df.sort_values("trade_date").close.tolist() == [Decimal("20"), Decimal("10.1")]
    assert (df.price_basis == "RAW").all()
    assert "SPLIT_RAW:2026-02-01" in df.sort_values("trade_date").source_flags.iloc[0]
    # a 70% jump fits neither a raw nor an adjusted 2:1 split: unchanged and flagged
    capture(tmp_path, "c2", "yahoo", [bar("2026-01-05", "10"), bar("2026-02-02", "17")], events=[split("2026-02-01", 2, 1)],
            fetched="2026-03-11T10:00:00+00:00")
    df2, _, _ = collector_bars(tmp_path)
    amb = df2[(df2.trade_date == date(2026, 1, 5)) & (df2.close == Decimal("10"))]
    assert len(amb) == 1 and "SPLIT_AMBIGUOUS:2026-02-01" in amb.source_flags.iloc[0]


def test_small_factor_and_late_first_bar_are_untestable(tmp_path):  # F9
    # 7:5 = 1.4: the RAW and ADJUSTED hypotheses are too close to tell apart from a daily move
    capture(tmp_path, "c1", "yahoo", [bar("2026-01-05", "10"), bar("2026-02-02", "7.1")], events=[split("2026-02-01", 7, 5)])
    df, _, _ = collector_bars(tmp_path)
    first = df.sort_values("trade_date").iloc[0]
    assert first.close == Decimal("10") and "SPLIT_UNTESTABLE:2026-02-01" in first.source_flags
    # the first bar on/after the ex-date is 9 days late: the price move there is not the ex-date move
    capture(tmp_path / "b", "c2", "yahoo", [bar("2026-01-05", "10"), bar("2026-02-10", "10.2")], events=[split("2026-02-01", 2, 1)])
    late = collector_bars(tmp_path / "b")[0].sort_values("trade_date").iloc[0]
    assert late.close == Decimal("10") and "SPLIT_GAP:2026-02-01" in late.source_flags
