"""T-158: official closes, closed days, AI news that catches up, and background data that refreshes or says how old it is."""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import duckdb
import httpx
import pandas as pd
import pytest

from egxlab.lakehouse import Lakehouse
from egxlab.lakehouse import daily_background as BG
from egxlab.lakehouse.asof import bars_asof, macro_asof
from egxlab.lakehouse.sources import bars_tv as TV
from egxlab.market.live_feed import llm, sync

UTC = timezone.utc
NOW = datetime(2026, 12, 24, 20, tzinfo=UTC)


@pytest.fixture
def lake(tmp_path):
    lk = Lakehouse.create(tmp_path / "lake")
    lk.append("securities", pd.DataFrame([{"source_id": "S", "isin": f"EGS{n:03}", "ticker": f"T{n:03}", "name": f"Company {n}",
                                           "first_trade_date": date(2020, 1, 1), "last_trade_date": None, "status": "ACTIVE",
                                           "available_at": datetime(2020, 1, 1, tzinfo=UTC), "observed_at": None} for n in range(30)]),
              source_id="S", source_path="p", source_sha256="x", recorded_at=NOW)
    return lk


def _capture(folder: Path, name: str, fetched: str, price, volume=lambda n: 1000 + n) -> Path:
    folder.mkdir(exist_ok=True)
    p = folder / name
    p.write_text(json.dumps({"fetched_at_utc": fetched, "rows": [
        {"symbol": f"T{n:03}", "close": price(n), "volume": volume(n)} for n in range(30)]}), encoding="utf-8")
    return p


# ---------------------------------------------------------------- closes and closed days
def test_the_evening_capture_replaces_the_early_close(lake, tmp_path):
    early = _capture(tmp_path / "c", "a.json", "2026-12-23T13:16:00+00:00", lambda n: 10 + n)
    late = _capture(tmp_path / "c", "b.json", "2026-12-23T17:33:00+00:00", lambda n: 10.5 + n if n < 8 else 10 + n)
    TV.append_tv_eod_bars(lake.home, early, recorded_at=NOW)
    assert TV.append_tv_eod_bars(lake.home, late, recorded_at=NOW)["created"]
    b = bars_asof(lake.connect(), NOW).set_index("isin")
    assert len(b) == 30 and float(b.loc["EGS000", "close"]) == 10.5 and float(b.loc["EGS020", "close"]) == 30.0


def test_a_day_that_only_repeats_the_last_session_is_not_a_session(lake, tmp_path):
    TV.append_tv_eod_bars(lake.home, _capture(tmp_path / "c", "a.json", "2027-03-10T17:33:00+00:00", lambda n: 10 + n), recorded_at=NOW)
    shut = _capture(tmp_path / "c", "tv_egx_2027-03-11.json", "2027-03-11T17:33:00+00:00", lambda n: 10 + n)
    r = TV.append_tv_eod_bars(lake.home, shut, recorded_at=NOW)
    assert (r["confidence"], r["session_date"], r["matched_rows"]) == ("MARKET_CLOSED", "2027-03-10", 0)
    assert TV.append_missing_tv_sessions(lake.home, tmp_path / "c", recorded_at=NOW) == []
    assert {d for d in bars_asof(lake.connect(), datetime(2027, 4, 1, tzinfo=UTC))["trade_date"].astype(str).str[:10]} == {"2027-03-10"}


def test_a_closed_day_is_seen_when_only_the_early_capture_was_stored(lake, tmp_path):
    TV.append_tv_eod_bars(lake.home, _capture(tmp_path / "c", "a.json", "2027-03-10T13:16:00+00:00", lambda n: 10 + n), recorded_at=NOW)
    shut = _capture(tmp_path / "c", "b.json", "2027-03-11T13:16:00+00:00", lambda n: 10.5 + n if n < 8 else 10 + n)
    assert TV.append_tv_eod_bars(lake.home, shut, recorded_at=NOW)["confidence"] == "MARKET_CLOSED"


def test_the_official_close_is_not_known_before_it_was_seen(lake, tmp_path):
    TV.append_tv_eod_bars(lake.home, _capture(tmp_path / "c", "a.json", "2026-12-23T13:16:00+00:00", lambda n: 10), recorded_at=NOW)
    TV.append_tv_eod_bars(lake.home, _capture(tmp_path / "c", "b.json", "2026-12-23T17:33:00+00:00", lambda n: 11), recorded_at=NOW)
    at = lambda h: set(bars_asof(lake.connect(), datetime(2026, 12, 23, h, tzinfo=UTC))["close"].astype(float))
    assert at(14) == {10.0} and at(18) == {11.0}


def test_the_archived_evening_capture_corrects_a_stored_early_one(lake, tmp_path):
    early = _capture(tmp_path / "c", "tv_egx_2026-12-23.json", "2026-12-23T13:16:00+00:00", lambda n: 10)
    TV.append_tv_eod_bars(lake.home, early, recorded_at=NOW)
    _capture(tmp_path / "c", "tv_egx_2026-12-23_late.json", "2026-12-23T17:33:00+00:00", lambda n: 11)
    _capture(tmp_path / "c", "tv_egx_2026-12-25.json", "2026-12-25T17:33:00+00:00", lambda n: 11)          # Friday
    assert TV.append_missing_tv_sessions(lake.home, tmp_path / "c", recorded_at=NOW) == ["2026-12-23"]
    assert TV.append_missing_tv_sessions(lake.home, tmp_path / "c", recorded_at=NOW) == []
    assert set(bars_asof(lake.connect(), NOW)["close"].astype(float)) == {11.0}


def test_a_quiet_trading_day_is_still_a_session(lake, tmp_path):
    TV.append_tv_eod_bars(lake.home, _capture(tmp_path / "c", "a.json", "2026-12-22T17:33:00+00:00", lambda n: 10 + n), recorded_at=NOW)
    quiet = _capture(tmp_path / "c", "b.json", "2026-12-23T17:33:00+00:00", lambda n: 10 + n, lambda n: 1000 + n if n < 10 else 5)
    assert TV.append_tv_eod_bars(lake.home, quiet, recorded_at=NOW)["matched_rows"] == 30        # a third unchanged


def test_the_first_2027_holiday_is_known():
    cal = TV.EgxCalendar.load()
    assert TV.last_egx_session(datetime(2027, 1, 7, 18, tzinfo=UTC), calendar=cal) == date(2027, 1, 6)


# ---------------------------------------------------------------- AI news
@pytest.fixture
def gemini(monkeypatch):
    calls = []

    def post(self, url, *, json, headers):
        calls.append(json["model"])
        req = httpx.Request("POST", url)
        if json["model"] == llm.MODEL_NAME:
            return httpx.Response(503, text="high demand", request=req)
        return httpx.Response(200, json={"output_text": "ok"}, request=req)

    monkeypatch.setattr(httpx.Client, "post", post)
    monkeypatch.setattr(llm, "_primary_down_until", [0.0])
    return calls


def test_an_overloaded_model_hands_over_and_is_then_skipped(gemini):
    c = llm._HttpxInteractionsClient("k").interactions
    assert c.create(model=llm.MODEL_NAME, input="x").output_text == "ok"
    llm._HttpxInteractionsClient("k").interactions.create(model=llm.MODEL_NAME, input="x")
    assert gemini == [llm.MODEL_NAME, llm.FALLBACK_MODEL_NAME, llm.FALLBACK_MODEL_NAME]


def test_a_model_that_never_answers_hands_over(monkeypatch):
    def post(self, url, *, json, headers):
        if json["model"] == llm.MODEL_NAME:
            raise httpx.ReadTimeout("slow")
        return httpx.Response(200, json={"output_text": "ok"}, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx.Client, "post", post)
    monkeypatch.setattr(llm, "_primary_down_until", [0.0])
    assert llm._HttpxInteractionsClient("k").interactions.create(model=llm.MODEL_NAME, input="x").output_text == "ok"


def test_a_total_timeout_is_not_repeated(monkeypatch):
    calls = []

    def slow():
        calls.append(1)
        raise httpx.ReadTimeout("slow")

    assert llm._call_with_retry(slow, label="news") == (None, True) and len(calls) == 1


def test_a_retry_never_erases_a_known_company():
    with duckdb.connect() as con:
        sync.init_schema(con)
        row = {"article_hash": "h", "published_at": NOW, "source": "Mubasher EGX", "ticker": "COMI", "headline": "x", "sentiment": "Neutral",
               "is_material": False, "takeaway": sync.PENDING_HYDROGEN_TAKEAWAY, "url": "u"}
        sync._upsert_news(con, [row])
        sync._upsert_news(con, [{**row, "ticker": "MARKET", "takeaway": "Read."}])
        assert con.execute("SELECT ticker, takeaway FROM news").fetchall() == [("COMI", "Read.")]


def test_stored_news_without_an_analysis_is_analysed_later(tmp_path, monkeypatch):
    db = tmp_path / "aer.duckdb"
    old = "Pending Gemini 4 Hydrogen classification (temporary upstream 503 high demand)."
    with duckdb.connect(str(db)) as con:
        sync.init_schema(con)
        for n, take in enumerate((old, sync.PENDING_HYDROGEN_TAKEAWAY, "Pending approval, the merger could lift margins.")):
            h = sync.refinery.compute_article_hash("Mubasher EGX", f"u{n}", f"headline {n}")
            con.execute("INSERT INTO news VALUES (?, '2026-12-01T10:00:00Z', 'Mubasher EGX', 'MARKET', ?, 'Neutral', FALSE, ?, ?)",
                        [h, f"headline {n}", take, f"u{n}"])
    asked = []

    def classify(items, known, client=None):
        asked.extend(i.headline for i in items)
        return {i.article_hash: llm.NewsItemClassification(article_hash=i.article_hash, sentiment="Bullish", is_material=True, takeaway="Read.")
                for i in items}

    monkeypatch.setattr(sync.radar, "discover_news", lambda: [])
    monkeypatch.setattr(sync.hydrogen_brain, "classify_news_batch", classify)
    stats = sync.sync_all(db_path=db, pdf_dir=tmp_path, news_only=True)
    with duckdb.connect(str(db)) as con:
        got = con.execute("SELECT headline, takeaway, CAST(published_at AT TIME ZONE 'UTC' AS VARCHAR) FROM news ORDER BY 1").fetchall()
    assert sorted(asked) == ["headline 0", "headline 1"] and stats["news_without_analysis"] == 0
    assert [g[1] for g in got] == ["Read.", "Read.", "Pending approval, the merger could lift margins."]
    assert all(g[2].startswith("2026-12-01 10:00") for g in got)


# ---------------------------------------------------------------- background data
def _chart(path: Path, tz: str, currency: str, bars: dict[date, float]) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    ts = [int(datetime(d.year, d.month, d.day, 12, tzinfo=UTC).timestamp()) for d in bars]
    c = list(bars.values())
    path.write_text(json.dumps({"chart": {"result": [{"meta": {"exchangeTimezoneName": tz, "currency": currency}, "timestamp": ts,
                    "indicators": {"quote": [{"open": c, "high": c, "low": c, "close": c}]}}]}}), encoding="utf-8")
    return "sha"


def _refresh(lake, tmp_path, monkeypatch, bars, at):
    import os

    def save(path, tz, ccy):
        _chart(Path(path), tz, ccy, bars)
        os.utime(path, (at.timestamp(), at.timestamp()))
        return "sha"

    monkeypatch.setattr(BG.M, "fetch_yahoo_fx", lambda p, now=None: save(p, "Europe/London", "EGP"))
    monkeypatch.setattr(BG.Y, "fetch_chart", lambda s, p, now=None: save(p, "America/New_York", "USD"))
    tv = _capture(tmp_path / "c", "tv.json", "2026-12-23T17:33:00+00:00", lambda n: 1)
    return BG.refresh_background(lake.home, tv_json=tv, raw_dir=tmp_path / "raw", recorded_at=at)


def test_only_finished_new_days_are_added_and_history_is_not_rewritten(lake, tmp_path, monkeypatch):
    d1, d2 = date(2026, 12, 21), date(2026, 12, 22)
    at = datetime(2026, 12, 22, 13, tzinfo=UTC)                           # d2 is still trading
    added, errors = _refresh(lake, tmp_path, monkeypatch, {d1: 50.0, d2: 51.0}, at)
    assert errors == [] and (added["usd_egp"], added["gold"], added["gold_parity"]) == (1, 1, 3)
    added, errors = _refresh(lake, tmp_path, monkeypatch, {d1: 99.0, d2: 52.0}, at + timedelta(days=1))
    assert errors == [] and (added["usd_egp"], added["gold"], added["gold_parity"]) == (1, 1, 3)
    m = macro_asof(lake.connect(), NOW)
    fx = m[m["series_id"] == "EG.USDEGP.DAILY"].sort_values("period_date")["value"]
    assert [Decimal(v) for v in fx] == [50, 52]


def test_one_failing_source_is_reported_and_the_others_continue(lake, tmp_path, monkeypatch):
    def down(*a, **k):
        raise OSError("no answer")

    monkeypatch.setattr(BG.M, "fetch_yahoo_fx", down)
    monkeypatch.setattr(BG.Y, "fetch_chart", lambda s, p, now=None: _chart(Path(p), "America/New_York", "USD", {date(2026, 12, 21): 4000.0}))
    tv = _capture(tmp_path / "c", "tv.json", "2026-12-23T17:33:00+00:00", lambda n: 1)
    added, errors = BG.refresh_background(lake.home, tv_json=tv, raw_dir=tmp_path / "raw", recorded_at=NOW)
    assert added["gold"] == 1 and len(errors) == 1 and errors[0].startswith("usd_egp: OSError")


def test_an_empty_answer_is_an_error(lake, tmp_path, monkeypatch):
    added, errors = _refresh(lake, tmp_path, monkeypatch, {}, NOW)
    assert [e.split(":")[0] for e in errors] == ["usd_egp", "gold"] and "gold" not in added


def test_the_note_measures_content_age_and_is_silent_when_current(lake, tmp_path, monkeypatch):
    assert BG.background_note(lake.connect(), date(2026, 12, 24)) is None
    _refresh(lake, tmp_path, monkeypatch, {date(2026, 12, 1): 50.0}, NOW)          # imported today, content three weeks old
    note = BG.background_note(lake.connect(), date(2026, 12, 24))
    assert "USD/EGP to 2026-12-01" in note and "gold to 2026-12-01" in note and "insider" not in note
    assert BG.background_note(lake.connect(), date(2026, 12, 5)) is None
