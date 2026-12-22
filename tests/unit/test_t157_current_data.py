"""T-157: the numbers are current and complete, and the app says so when they are not."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import duckdb
import pandas as pd
import pytest

from egxlab.api import lakehouse_view as LAKE
from egxlab.lakehouse import Lakehouse
from egxlab.lakehouse.asof import bars_asof
from egxlab.lakehouse.research_snapshot import build_research_snapshot
from egxlab.lakehouse.returns import total_returns
from egxlab.lakehouse.sources import actions as ACT
from egxlab.lakehouse.sources import bars_tv as TV
from egxlab.market.live_feed import sync as SYNC

UTC = timezone.utc
T0 = datetime(2026, 12, 1, tzinfo=UTC)
NIGHTLY = Path(__file__).resolve().parents[2] / "scripts" / "daily_eod_refresh.ps1"


def _bar(day, close, isin="EGX1", ticker="AAA", seen=None, src="S1", vol=200_000):
    c = Decimal(str(close))
    return {"source_id": src, "isin": isin, "ticker": ticker, "trade_date": day, "open": c, "high": c, "low": c, "close": c,
            "volume": vol, "value": None, "currency": "EGP", "price_basis": "RAW", "source_flags": None,
            "available_at": datetime(day.year, day.month, day.day, 13, tzinfo=UTC), "observed_at": seen}


def _put(lake, rows, rec, table="bars_raw", src="S1", **k):
    return lake.append(table, pd.DataFrame(rows), source_id=src, source_path="p", source_sha256="x", recorded_at=rec, **k)


# ---------------------------------------------------------------- a full re-read adds only what changed
def test_only_new_rows_are_stored_and_reads_match_a_full_append(tmp_path):
    d1, d2, d3 = date(2026, 11, 1), date(2026, 11, 2), date(2026, 11, 3)
    first, again = [_bar(d1, 10), _bar(d2, 11)], [_bar(d1, 10), _bar(d2, 12, seen=T0), _bar(d3, 13)]
    full, slim = Lakehouse.create(tmp_path / "full"), Lakehouse.create(tmp_path / "slim")
    for lake, k in ((full, {}), (slim, {"only_new": True})):
        _put(lake, first, T0, **k)
        r = _put(lake, again, T0 + timedelta(days=1), **k)
    assert r.row_count == 2 and r.created                                  # the revision and the new day, not the known row
    cols = ["trade_date", "close", "observed_at"]
    a, b = (bars_asof(x.connect(), T0 + timedelta(days=9))[cols] for x in (full, slim))
    pd.testing.assert_frame_equal(a, b)
    r = _put(slim, again, T0 + timedelta(days=2), only_new=True)
    assert (r.row_count, r.created) == (0, False) and len(list((slim.home / "batches" / "bars_raw").glob("*.parquet"))) == 2


def test_a_value_that_changes_back_is_stored_again(tmp_path):
    lake, d = Lakehouse.create(tmp_path / "lake"), date(2026, 11, 1)
    other = _bar(date(2026, 11, 2), 5)
    _put(lake, [_bar(d, 10)], T0, only_new=True)
    _put(lake, [_bar(d, 11)], T0 + timedelta(days=1), only_new=True)       # same observation time, different value
    _put(lake, [_bar(d, 10), other], T0 + timedelta(days=2), only_new=True)
    assert float(bars_asof(lake.connect(), T0 + timedelta(days=9)).iloc[0]["close"]) == 10.0


def test_a_value_that_keeps_flipping_always_reads_the_last_one(tmp_path):
    lake, d = Lakehouse.create(tmp_path / "lake"), date(2026, 11, 1)
    for n, v in enumerate((10, 11, 10, 11)):
        _put(lake, [_bar(d, v), _bar(date(2026, 11, 2), 5)], T0 + timedelta(days=n), only_new=True)
        assert float(bars_asof(lake.connect(), T0 + timedelta(days=9)).iloc[0]["close"]) == v
        last = lake.connect().execute("SELECT batch_id FROM bars_raw ORDER BY recorded_at DESC LIMIT 1").fetchone()[0]
    lake.exclude_batch(last, reason="wrong", by="test", excluded_at=T0 + timedelta(days=5))
    assert not _put(lake, [_bar(d, 11)], T0 + timedelta(days=6), only_new=True).created      # an excluded recording stays out


# ---------------------------------------------------------------- an unknown share change is not a loss
def _feed(path, *items):
    path.write_text(json.dumps({"fetched_at_utc": "2026-12-22T17:33:00+00:00", "items": [
        {"section": "PAST", "status_label": s, "event_type": t, "event_date": d, "ticker": k, "details": x} for t, s, d, k, x in items]}),
        encoding="utf-8")
    return path


def test_listed_share_changes_become_undated_ratio_free_actions(tmp_path):
    fp = _feed(tmp_path / "f.json",
               ("Rights issue", "Record", "2026-12-03", "GTWL", ""),                         # Thursday: ex Sunday 6 Dec
               ("Bonus shares", "Pays out", "2026-12-13", "MPRC", "record date 10 Dec"),
               ("Bonus shares", "Pays out", "2026-01-04", "JAN", "record date 31 Dec"),       # record date in the year before
               ("Bonus shares", "Pays out", "2026-09-29", "EFID", "record date 28 Sept"),
               ("Stock split", "Effective", "2026-11-11", "MLIC", ""),
               ("Subscription deadline", "Deadline", "2027-01-06", "GTWL", ""),
               ("Bonus shares", "Pays out", "2026-12-09", "NODATE", ""),
               ("Rights issue", "Record", "not a date", "BAD", ""), ("Rights issue", "Record", None, "BAD", ""))
    tmap = {t: t for t in ("GTWL", "MPRC", "JAN", "EFID", "MLIC", "NODATE", "BAD")}
    df, stats = ACT.foudalens_actions(fp, tmap)
    got = {r["isin"]: r["ex_date"] for _, r in df.iterrows()}
    assert got == {"GTWL": date(2026, 12, 6), "MPRC": date(2026, 12, 13), "JAN": date(2026, 1, 4), "EFID": date(2026, 9, 29),
                   "MLIC": date(2026, 11, 11)}
    assert set(df["kind"]) == {"SPLIT"} and df["split_factor"].isna().all() and stats["share_change_without_date_skipped"] == 3
    known = df.set_index("isin").loc["GTWL", "available_at"]
    assert known <= datetime(2026, 12, 5, 22, tzinfo=UTC)                                     # never dated after the ex-date opens


def test_return_across_an_unknown_ratio_is_unknown_and_a_vendor_ratio_still_wins():
    bars = pd.DataFrame([{"isin": "I", "trade_date": d, "close": c, "tier": "A", "flags": ""}
                         for d, c in ((date(2026, 12, 3), 120.0), (date(2026, 12, 6), 49.7), (date(2026, 12, 7), 54.31))])
    none = {"source_id": "FOUDALENS", "isin": "I", "ex_date": date(2026, 12, 6), "kind": "SPLIT", "split_factor": None,
            "cash_amount": None, "currency": None, "source_flags": "NO_RATIO=Rights issue"}
    r = total_returns(bars, ACT.reconcile_actions(pd.DataFrame([none])))
    assert pd.isna(r.iloc[0]["ret"]) and "ACTION_CONFLICT:SPLIT:2026-12-06" in r.iloc[0]["flags"]
    assert r.iloc[1]["ret"] == pytest.approx(54.31 / 49.7 - 1)
    ratio = {**none, "source_id": "EODHD", "split_factor": Decimal("2.5"), "source_flags": None}
    r = total_returns(bars, ACT.reconcile_actions(pd.DataFrame([none, ratio])))
    assert r.iloc[0]["ret"] == pytest.approx(49.7 * 2.5 / 120 - 1)
    near = {**ratio, "ex_date": date(2026, 12, 8)}                        # a ratio dated later must not bring the false loss back
    r = total_returns(bars, ACT.reconcile_actions(pd.DataFrame([none, near])))
    assert pd.isna(r.iloc[0]["ret"])


# ---------------------------------------------------------------- missed sessions come back from the saved captures
def _capture(folder, name, fetched, close):
    folder.mkdir(exist_ok=True)
    (folder / f"tv_egx_{name}.json").write_text(json.dumps({"fetched_at_utc": fetched, "rows": [
        {"symbol": "AAA", "open": close, "high": close, "low": close, "close": close, "volume": 1000}]}), encoding="utf-8")


def test_missed_sessions_are_appended_once_with_their_own_dates(tmp_path):
    lake, snaps = Lakehouse.create(tmp_path / "lake"), tmp_path / "tv_snapshots"
    _put(lake, [{"source_id": "S1", "isin": "EGX1", "ticker": "AAA", "name": "A", "first_trade_date": date(2020, 1, 1),
                 "last_trade_date": None, "status": "ACTIVE", "available_at": datetime(2025, 1, 1, tzinfo=UTC), "observed_at": None}],
         T0, table="securities")
    _capture(snaps, "2026-12-10", "2026-12-10T17:33:00+00:00", 10)      # Thursday evening
    _capture(snaps, "2026-12-11", "2026-12-11T17:33:00+00:00", 10)      # Friday: Thursday's prices again
    _capture(snaps, "2026-12-13", "2026-12-13T09:00:00+00:00", 11)      # Sunday 11:00 Cairo: the session is still open
    _capture(snaps, "2026-12-14", "2026-12-14T17:33:00+00:00", 12)
    (snaps / "tv_egx_2026-12-15.json").write_text("{", encoding="utf-8")
    now = datetime(2026, 12, 22, 18, tzinfo=UTC)
    assert TV.append_missing_tv_sessions(lake.home, snaps, recorded_at=now) == ["2026-12-10", "2026-12-14"]
    assert TV.append_missing_tv_sessions(lake.home, snaps, recorded_at=now) == []
    bars = lake.connect().execute("SELECT trade_date, close, observed_at FROM bars_raw ORDER BY 1").fetchall()
    assert [(d, float(c), o.astimezone(UTC).day) for d, c, o in bars] == [(date(2026, 12, 10), 10.0, 10), (date(2026, 12, 14), 12.0, 14)]


def test_sessions_behind_counts_trading_days_only():
    evening = datetime(2026, 12, 22, 18, tzinfo=UTC)                     # Tuesday
    assert TV.sessions_behind(date(2026, 12, 22), now_utc=evening) == (0, date(2026, 12, 22))
    assert TV.sessions_behind(date(2026, 12, 17), now_utc=evening)[0] == 3    # Thursday to Tuesday, no weekend
    assert TV.sessions_behind(date(2026, 12, 21), now_utc=datetime(2026, 12, 22, 9, tzinfo=UTC))[0] == 0   # still open


# ---------------------------------------------------------------- the scanner
def _lake_with_history(tmp_path, monkeypatch, *, split_on=None, aaa_every=1, bbb_stops=0):
    base = tmp_path / "home"
    lake = Lakehouse.create(base / "lakehouse")
    days = [d.date() for d in pd.bdate_range(date(2024, 1, 2), date(2024, 12, 31))]
    rows, sec = [], []
    for i, (isin, tkr) in enumerate((("EG0001", "AAA"), ("EG0002", "BBB"), ("EG0003", "CCC"), ("EG0004", "DDD"))):
        px = 50.0 - 5 * i
        for n, d in enumerate(days):
            px *= 1.0005 + 0.001 * ((n + i) % 3 - 1)
            if (tkr == "AAA" and n % aaa_every) or (tkr == "BBB" and n >= len(days) - bbb_stops):
                continue
            rows.append(_bar(d, round(px * (0.4 if tkr == "AAA" and split_on and d >= split_on else 1), 4), isin, tkr))
        sec.append({"source_id": "S1", "isin": isin, "ticker": tkr, "name": tkr, "first_trade_date": date(2023, 1, 1),
                    "last_trade_date": None, "status": "ACTIVE", "available_at": datetime(2024, 1, 1, tzinfo=UTC), "observed_at": None})
    rec = datetime(2025, 1, 1, tzinfo=UTC)
    _put(lake, rows, rec)
    _put(lake, sec, rec, table="securities")
    if split_on:
        _put(lake, [{"source_id": "S1", "isin": "EG0001", "ex_date": split_on, "kind": "SPLIT", "split_factor": None, "cash_amount": None,
                     "currency": None, "source_flags": "NO_RATIO=Rights issue", "available_at": datetime(2024, 1, 5, tzinfo=UTC),
                     "observed_at": None}], rec, table="corporate_actions")
    build_research_snapshot(lake.home, knowledge_ts=datetime(2025, 1, 2, tzinfo=UTC))
    enrich = base / "enrich"
    enrich.mkdir()
    (enrich / "tradingview_egypt_fundamentals.json").write_text('{"fetched_at_utc": "2024-12-31T18:00:00+00:00", "rows": []}', encoding="utf-8")
    monkeypatch.setenv("EGXLAB_LAKEHOUSE", str(lake.home))
    LAKE._ALPHA_CACHE.clear()
    return dict(home_dir=base, enrichment_home=enrich, aer_db_path=base / "none.duckdb", min_adv_egp=0, exclude_thin_adv=False,
                max_sector_pct=100.0, allow_aer_held_lookup=False, top_n=5)


def _at(monkeypatch, day):
    now = datetime(day.year, day.month, day.day, 18, tzinfo=UTC)
    monkeypatch.setattr(LAKE, "last_egx_session", lambda: TV.last_egx_session(now))
    monkeypatch.setattr(LAKE, "sessions_behind", lambda d: TV.sessions_behind(d, now_utc=now))


def test_an_old_snapshot_is_announced_and_blocks_buys(tmp_path, monkeypatch):
    kw = _lake_with_history(tmp_path, monkeypatch)
    _at(monkeypatch, date(2024, 12, 31))
    fresh = LAKE.alpha_scanner(mode_env="real", **kw)
    assert fresh.data_lag_sessions == 0 and not any("OLD DATA" in a for a in fresh.risk_alerts)
    assert any(r.target_shares > 0 for r in fresh.rows)
    _at(monkeypatch, date(2025, 1, 19))                                   # the same snapshot, weeks later: not served from the cache
    old = LAKE.alpha_scanner(mode_env="real", **kw)
    assert old.data_lag_sessions > 5 and old.risk_alerts[0].startswith("OLD DATA: the newest prices are from 2024-12-31")
    assert "BUYs are blocked" in old.risk_alerts[0] and all(r.target_shares == 0 and r.stale_blocked for r in old.rows)
    assert not any("STALE_PRICE" in a for a in old.risk_alerts)           # said once, not once per stock
    past = LAKE.alpha_scanner(mode_env="real", as_of_date=date(2024, 12, 31), **kw)
    assert past.data_lag_sessions == 0 and any(r.target_shares > 0 for r in past.rows)


def test_a_held_stock_after_an_unknown_share_change_is_not_an_exit_or_a_stop_loss(tmp_path, monkeypatch):
    kw = _lake_with_history(tmp_path, monkeypatch, split_on=date(2024, 12, 23))
    _at(monkeypatch, date(2024, 12, 31))
    res = LAKE.alpha_scanner(mode_env="real", mode="rebalance", ledger_positions={"AAA": 100}, avg_costs={"AAA": 50.0},
                             ledger_cash_egp=0.0, **kw)
    row = next(r for r in res.rows if r.ticker == "AAA")
    assert (row.action, row.delta_shares, row.target_shares) == ("HOLD", 0, 100) and "SHARE_COUNT_CHANGED" in row.flags
    mine = [a for a in res.risk_alerts if a.startswith("AAA")]
    assert len(mine) == 1 and "share count changed on 2024-12-23" in mine[0]


def _held(kw, **k):
    LAKE._ALPHA_CACHE.clear()
    res = LAKE.alpha_scanner(mode_env="real", mode="rebalance", ledger_positions={"AAA": 100}, avg_costs={"AAA": 50.0}, **{**kw, **k})
    return next(r for r in res.rows if r.ticker == "AAA"), [a for a in res.risk_alerts if a.startswith("AAA")]


def test_a_thinly_traded_stock_waits_for_enough_prices_not_for_calendar_time(tmp_path, monkeypatch):
    kw = _lake_with_history(tmp_path, monkeypatch, split_on=date(2024, 11, 8), aaa_every=3)      # 37 sessions, about 13 prices ago
    _at(monkeypatch, date(2024, 12, 31))
    row, alerts = _held(kw)
    assert (row.action, row.delta_shares) == ("HOLD", 0) and len(alerts) == 1 and "ratio unknown" in alerts[0]


def test_an_excluded_stock_is_still_an_exit_after_a_share_change(tmp_path, monkeypatch):
    kw = _lake_with_history(tmp_path, monkeypatch, split_on=date(2024, 12, 23))
    _at(monkeypatch, date(2024, 12, 31))
    row, _ = _held(kw, exclude_tickers=["AAA"])
    assert row.action == "EXIT" and row.delta_shares < 0


def test_a_later_loss_alert_still_names_the_share_change(tmp_path, monkeypatch):
    kw = _lake_with_history(tmp_path, monkeypatch, split_on=date(2024, 9, 2))
    _at(monkeypatch, date(2024, 12, 31))
    _, alerts = _held(kw)
    assert any("P&L -" in a and "share count changed on 2024-09-02" in a for a in alerts)


def test_a_blocked_buy_always_has_an_alert(tmp_path, monkeypatch):
    kw = _lake_with_history(tmp_path, monkeypatch, bbb_stops=5)
    _at(monkeypatch, date(2025, 1, 1))                                    # one session behind, so no OLD DATA line
    res = LAKE.alpha_scanner(mode_env="real", **kw)
    assert res.data_lag_sessions == 1 and next(r for r in res.rows if r.ticker == "BBB").stale_blocked
    assert any(a.startswith("BBB: STALE_PRICE") for a in res.risk_alerts)


# ---------------------------------------------------------------- a failed nightly run is heard
@pytest.mark.skipif(sys.platform != "win32" or not shutil.which("powershell"), reason="Windows PowerShell only")
@pytest.mark.parametrize("home_exists", [False, True])
def test_a_failed_nightly_run_is_logged_and_exits_non_zero(tmp_path, home_exists):
    home = tmp_path / "home"
    if home_exists:
        home.mkdir()                                                      # then the Python step runs, and fails
    failing = str(Path(os.environ["SystemRoot"]) / "System32" / "where.exe")  # stands in for Python: exits non-zero, reads nothing
    nowhere = str(tmp_path / "none")
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(NIGHTLY),
                        "-ProjectRoot", str(tmp_path / "p"), "-AppHome", str(home), "-PythonExe", failing, "-SkipAer", "-SkipTv",
                        "-LakehouseHome", nowhere, "-EnrichmentHome", nowhere, "-CollectorRoot", nowhere, "-EodhdRoot", nowhere,
                        "-ExpansionRoot", nowhere, "-NoNotify", "-NoPush"],
                       capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=120)
    assert r.returncode != 0
    assert "| FAILED |" in (tmp_path / "p" / "aer" / "data" / "eod_refresh.log").read_text(encoding="utf-8-sig")


def test_the_news_sync_starts_when_the_nightly_script_calls_it():
    r = subprocess.run([sys.executable, "-m", "egxlab.market.live_feed.sync", "--help"], capture_output=True, text=True, timeout=120,
                       env={**os.environ, "PYTHONPATH": str(Path(__file__).parents[2] / "src")})
    assert r.returncode == 0 and "--home" in r.stdout                     # it used to exit 0 without doing anything


def test_one_sync_run_sends_at_most_fifteen_filings_to_the_model(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(SYNC.hydrogen_brain, "summarize_disclosure_pdf", lambda raw, *a, **k: calls.append(raw))
    monkeypatch.setattr(SYNC.refinery, "_extract_pdf_text_chunks", lambda raw: "text")
    monkeypatch.setattr(SYNC.refinery, "extract_pdf_dividend_events", lambda *a, **k: [])
    link = SYNC.radar.RawDisclosureLink(source="x", title="x", url="x")
    done, _ = SYNC._prepare_disclosures_stage([(link, b"%d" % n) for n in range(40)], set(), set(), pdf_dir=tmp_path)
    assert len(calls) == len(done) == 15


def test_a_shared_word_does_not_file_news_under_a_company():
    names = [("AAA", "Egyptian Transport Co"), ("BBB", "Delta Sugar Company"), ("CCC", "Egyptian Chemical Industries")]
    assert SYNC._infer_fallback_ticker("egyptian pound steady", "", set(), names) == "MARKET"
    assert SYNC._infer_fallback_ticker("profit rises at delta sugar", "", set(), names) == "BBB"


def test_an_answer_without_any_dividend_date_deletes_nothing():
    con = duckdb.connect()
    SYNC.init_schema(con)
    con.execute("INSERT INTO events (event_id, ticker, event_type, event_date, notes) VALUES ('e', 'AAA', 'Ex-Dividend', '2999-01-01', 'Deterministic TradingView')")
    SYNC._drop_moved_tv_events(con, pd.DataFrame({"ticker": ["AAA"]}), [])
    assert con.execute("SELECT count(*) FROM events").fetchone()[0] == 1


def test_an_unreadable_env_file_is_ignored(tmp_path):
    (tmp_path / ".env").write_text("X=1", encoding="utf-16")
    SYNC.hydrogen_brain.load_local_env(tmp_path)


@pytest.mark.skipif(sys.platform != "win32" or not shutil.which("powershell"), reason="Windows PowerShell only")
def test_a_failed_news_sync_is_logged_even_when_prices_were_refreshed(tmp_path):
    fake = tmp_path / "python.cmd"                                        # fails only for the sync step
    fake.write_text("@echo off\necho %* | findstr live_feed >nul && exit /b 3\nexit /b 0\n", encoding="ascii")
    (tmp_path / "home").mkdir()
    nowhere = str(tmp_path / "none")
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(NIGHTLY),
                        "-ProjectRoot", str(tmp_path / "p"), "-AppHome", str(tmp_path / "home"), "-PythonExe", str(fake),
                        "-LakehouseHome", nowhere, "-EnrichmentHome", nowhere, "-CollectorRoot", nowhere, "-EodhdRoot", nowhere,
                        "-ExpansionRoot", nowhere, "-NoNotify", "-NoPush"],
                       capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=120)
    assert r.returncode == 1
    assert "| FAILED | The news and quote sync failed" in (tmp_path / "p" / "aer" / "data" / "eod_refresh.log").read_text(encoding="utf-8-sig")


def test_a_plain_message_reaches_the_configured_channels():
    from egxlab.ops.notify import dispatch_text
    seen = []

    class Reply:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return b'{"ok": true}'

    out = dispatch_text("FAILED", "the text", env={"EGXLAB_TELEGRAM_BOT_TOKEN": "t", "EGXLAB_TELEGRAM_CHAT_ID": "1"},
                        telegram_opener=lambda req, timeout: seen.append(json.loads(req.data)["text"]) or Reply())
    assert seen == ["the text"] and out["telegram"]["status"] == "sent" and out["email"]["status"] == "skipped"
