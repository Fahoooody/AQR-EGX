"""Regressions for the 2026-12-22 deep audit (T-156). Each test reproduces one finding."""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
import json
from pathlib import Path
from types import SimpleNamespace

import duckdb
import pandas as pd
import pytest

from egxlab import contracts as C
from egxlab.api import contracts as A
from egxlab.api import lakehouse_view as LAKE
from egxlab.config import load_settings
from egxlab.db.store import Store
from egxlab.ledger.book import read_audited_book
from egxlab.ledger.performance import reconstruct_tracker_performance
from egxlab.ledger.tracker import TrackerFileError, load_portfolio, save_portfolio
from egxlab.ledger.writer import LedgerWriter

UTC = timezone.utc
D = Decimal


def _fill(ts, side, shares, price, ticker="AAA", **k):
    return A.TrackerFill(ts=ts, ticker=ticker, side=side, shares=shares, price=price, fees=0.0, **k)


# ------------------------------------------------------------------ 5: an unreadable tracker file is never replaced
@pytest.mark.parametrize("content", ["{\"positions\": {\"AAA\"", "[]", ""])
def test_unreadable_tracker_file_is_refused_and_left_unchanged(tmp_path, content):
    p = tmp_path / "t.json"
    p.write_text(content, encoding="utf-8")
    with pytest.raises(TrackerFileError):
        load_portfolio(p)
    with pytest.raises(TrackerFileError):
        save_portfolio(A.ScannerPortfolioIn(cash_egp=5.0), p)
    assert p.read_text(encoding="utf-8") == content


def test_tracker_file_with_a_byte_order_mark_is_read(tmp_path):
    p = tmp_path / "t.json"
    p.write_bytes(b"\xef\xbb\xbf" + b'{"positions": {"AAA": 10}, "cash_egp": 5}')
    assert load_portfolio(p).positions == {"AAA": 10}


# ------------------------------------------------------------------ 7: a field that was not sent keeps its stored value
def test_saving_only_exclusions_keeps_holdings_cash_and_alerts(tmp_path):
    p = tmp_path / "t.json"
    save_portfolio(A.ScannerPortfolioIn(positions={"AAA": 10}, cash_egp=100, avg_costs={"AAA": 9.5},
                                        alert_drawdown_52w_pct=25, alert_stop_loss_pct=20), p)
    out = save_portfolio(A.ScannerPortfolioIn(excluded_tickers=["ZZZ"]), p)
    assert (out.positions, out.cash_egp, out.avg_costs) == ({"AAA": 10}, 100.0, {"AAA": 9.5})
    assert (out.alert_drawdown_52w_pct, out.alert_stop_loss_pct, out.excluded_tickers) == (25.0, 20.0, ["ZZZ"])
    out = save_portfolio(A.ScannerPortfolioIn(positions={}, cash_egp=0), p)            # sent empty = cleared on purpose
    assert out.positions == {} and out.cash_egp == 0.0 and out.excluded_tickers == ["ZZZ"]


# ------------------------------------------------------------------ 3: sizing never spends cash a pending buy already used
def _ledger(tmp_path, settlement):
    st = load_settings(None, home=tmp_path / "home", mode="demo")

    def ev(i, t, d, **k):
        return C.LedgerEvent(event_id=i, lane=C.Lane.ACTUAL, account_id=st.account_id, event_type=t, event_date=d,
                             recorded_at=datetime(2026, 12, 1, tzinfo=UTC), origin=C.Origin.DEMO, **k)
    with Store.open(st.db_path) as s:
        w = LedgerWriter(s)
        w.append(ev("d", C.LedgerEventType.CASH_DEPOSIT, date(2026, 12, 1), amount=D(100000)))
        w.append(ev("b", C.LedgerEventType.BUY_FILL, date(2026, 12, 20), security_id="AAA", quantity=D(900), price=D(100),
                    settlement_date=settlement))
    with Store.open_readonly(st.db_path) as ro:
        return read_audited_book(ro, account_id=st.account_id, mode="demo", as_of=date(2026, 12, 21))


@pytest.mark.parametrize("settlement", [date(2026, 12, 22), None])
def test_effective_book_uses_available_cash(tmp_path, settlement):
    bk = _ledger(tmp_path, settlement)
    eff = LAKE.effective_book(bk, A.ScannerPortfolioOut(cash_egp=7.0))
    assert bk["cash_settled"] == 100000.0
    assert eff["ledger_cash_egp"] == 10000.0 and eff["ledger_source"] == "ledger" and eff["ledger_positions"] == {"AAA": 900}


def test_ledger_warnings_travel_with_the_book():
    bk = {"has_ledger_events": True, "positions": {"AAA": 1}, "avg_costs": {}, "cash_available": 1, "realized_pnl_egp": 0,
          "fees_paid_egp": 0, "warnings": ["CORPORATE_ACTIONS_NOT_READ"]}
    assert LAKE.effective_book(bk, A.ScannerPortfolioOut())["ledger_warnings"] == ["Ledger: CORPORATE_ACTIONS_NOT_READ"]


def test_effective_book_reads_the_report_book_and_never_goes_negative(tmp_path):
    st = load_settings(None, home=tmp_path / "home", mode="demo")
    with Store.open(st.db_path) as s:
        for avail, want in ((250.0, 250.0), (0.0, 0.0), (-40.0, 0.0)):
            bk = read_audited_book(s, account_id=st.account_id, mode="demo",
                                   fallback_book={"cash_settled": 1000.0, "available_cash": avail, "positions": {"AAA": "5"}})
            assert LAKE.effective_book(bk, A.ScannerPortfolioOut())["ledger_cash_egp"] == want
        empty = LAKE.effective_book(read_audited_book(s, account_id=st.account_id, mode="demo"), A.ScannerPortfolioOut(cash_egp=7.0))
    assert empty["ledger_source"] == "scanner_portfolio" and empty["ledger_cash_egp"] == 7.0


# ------------------------------------------------------------------ S9: a book built without its rules says so
def test_audited_book_reports_what_it_could_not_read(tmp_path, monkeypatch):
    real = Store.query

    def query(self, model, *a, **k):
        if model in (C.CorporateAction, C.MarketRuleVersion):
            raise RuntimeError("broken table")
        return real(self, model, *a, **k)
    monkeypatch.setattr(Store, "query", query)
    joined = " ".join(_ledger(tmp_path, None)["warnings"])
    assert "CORPORATE_ACTIONS_NOT_READ" in joined and "SETTLEMENT_RULES_NOT_READ" in joined


# ------------------------------------------------------------------ 8: the curve keeps every event and every holding
THU, FRI, SUN, MON = date(2026, 12, 17), date(2026, 12, 18), date(2026, 12, 20), date(2026, 12, 21)


def _curve(sp, closes, dates=(THU, SUN), latest=None):
    return reconstruct_tracker_performance(sp=sp, as_of_date="", dates=list(dates), closes_by_date=closes,
                                           bm_returns_by_date={}, latest_closes=latest or {})


def test_a_day_is_never_valued_at_a_later_price():
    sp = A.ScannerPortfolioOut(positions={"OLD": 10}, cash_egp=300, avg_costs={"OLD": 5.0}, trades=[
        _fill("2026-12-17", "DEPOSIT", 1, 100.0, "CASH"), _fill("2026-12-21", "DEPOSIT", 1, 200.0, "CASH")])
    curve, _ = _curve(sp, {}, latest={"OLD": D(100)})
    assert [p.nav_egp for p in curve] == [150.0, 150.0, 1300.0]


def test_weekend_deposit_counts_on_the_next_session():
    sp = A.ScannerPortfolioOut(cash_egp=60000, trades=[_fill("2026-12-17", "DEPOSIT", 1, 10000.0, "CASH"),
                                                      _fill("2026-12-18", "DEPOSIT", 1, 50000.0, "CASH")])
    curve, meta = _curve(sp, {})
    assert [p.nav_egp for p in curve] == [10000.0, 60000.0]
    assert meta["twrr_pct"] == 0.0 and meta["net_contributions_egp"] == 60000.0 and meta["performance_basis"] == "ACTUAL_TRACKED"


def test_sale_logged_on_a_day_without_prices_still_leaves_the_book():
    sp = A.ScannerPortfolioOut(positions={"AAA": 50}, cash_egp=5000, avg_costs={"AAA": 100.0}, trades=[
        _fill("2026-12-17", "BUY", 100, 100.0), _fill("2026-12-18", "SELL", 50, 100.0, realized_pnl=0.0)])
    curve, _ = _curve(sp, {THU: {"AAA": D(100)}, SUN: {"AAA": D(120)}})
    assert curve[-1].nav_egp == 50 * 120 + 5000


def test_event_after_the_last_bar_gets_a_closing_point():
    sp = A.ScannerPortfolioOut(cash_egp=300, trades=[_fill("2026-12-17", "DEPOSIT", 1, 100.0, "CASH"),
                                                    _fill("2026-12-21", "DEPOSIT", 1, 200.0, "CASH")])
    curve, meta = _curve(sp, {})
    assert (curve[-1].date, curve[-1].nav_egp) == (MON.isoformat(), 300.0) and "last known prices" in meta["methodology_note"]


def test_holdings_from_before_the_journal_are_kept_and_labelled():
    sp = A.ScannerPortfolioOut(positions={"AAA": 100, "BBB": 30}, cash_egp=0, avg_costs={"AAA": 80.0, "BBB": 100.0}, trades=[
        _fill("2026-12-17", "BUY", 30, 100.0, "BBB")])
    curve, meta = _curve(sp, {d: {"AAA": D(100), "BBB": D(100)} for d in (THU, SUN)})
    assert [p.nav_egp for p in curve] == [13000.0, 13000.0]
    assert curve[-1].cum_pnl_egp == 2000.0 and meta["net_contributions_egp"] == 100 * 80 + 3000
    assert meta["performance_basis"] == "HYPOTHETICAL_STATIC_HOLDINGS" and "AAA" in meta["methodology_note"]


# ------------------------------------------------------------------ nightly job, feeds and collectors
NIGHTLY = Path(__file__).resolve().parents[2] / "scripts" / "daily_eod_refresh.ps1"


def test_the_python_inside_the_nightly_script_compiles_and_uses_the_app_home():         # 1, 10
    src = NIGHTLY.read_text(encoding="utf-8-sig")
    body = src.split("$pyCode = @'", 1)[1].split("\n'@", 1)[0]
    compile(body, "daily_eod_refresh", "exec")
    assert "home_daily_brief(" in body and "--home $AppHome" in src


def test_a_missing_vendor_price_is_never_filled_from_yesterday(tmp_path):                # 4
    from egxlab.market.live_feed.tv_scanner import _merge_with_existing_columns
    old = tmp_path / "tv.json"
    old.write_text(json.dumps({"rows": [{"symbol": "AAA", "close": 10.0, "volume": 5.0, "change_pct": 1.0, "total_debt": 7.0}]}), encoding="utf-8")
    row, = _merge_with_existing_columns(old, [{"symbol": "AAA", "close": None, "volume": None, "total_debt": None}])
    assert row["close"] is None and row["volume"] is None and "change_pct" not in row and row["total_debt"] == 7.0


def test_an_empty_scanner_answer_keeps_the_last_good_file(tmp_path):                     # 15
    from egxlab.market.live_feed.tv_scanner import collect_and_write_tv_fundamentals
    good = tmp_path / "tradingview_egypt_fundamentals.json"
    good.write_text('{"rows": [1]}', encoding="utf-8")
    with pytest.raises(ValueError, match="no usable rows"):
        collect_and_write_tv_fundamentals(tmp_path, post_fn=lambda *a, **k: (200, b'{"totalCount": 0, "data": []}'))
    assert good.read_text(encoding="utf-8") == '{"rows": [1]}'


@pytest.mark.parametrize("text, want", [                                                 # 9
    ("Cash dividend, Coupon No. 15, value 0.50 EGP per share", "0.50"),
    ("Cash Dividend 2026: EGP 1.25 per share", "1.25"),
    ("Coupon No. 15 EGP 0.50", None),
    ("Dividend 0,50 EGP", "0.50"),
    ("Dividend 1,250 EGP", None),
    ("Dividend 1,250.50 EGP", "1250.50"),
    ("Dividend 50 piasters", "0.50"),
    ("Dividend 50 piastres", "0.50"),
    ("قيمة التوزيع ٠٫٧٥ جنيه", "0.75"),
    ("Dividend 0.05 USD per share", None),
    ("Cash Dividend 2026", None),
    ("Dividend 0.25 EGP then a dividend of 0.30 EGP", None),
    ("Cash dividend approved, shares of nominal value EGP 10 each", None),
    ("Cash dividend approved, shares of 10 EGP par value", None),
    ("Cash dividend 0.50 EGP per share, nominal value EGP 10", "0.50"),
    ("Cash dividend for shares with a nominal value for each share amounting to EGP 10", None),
    ("Cash dividend EGP 0.50 (nominal value EGP 10)", "0.50"),
    ("Cash dividend EGP 0.50, nominal value EGP 10", "0.50"),
    ("قيمة التوزيع 0.50 جنيه للسهم، القيمة الاسمية 10 جنيه", "0.50"),
])
def test_dividend_amounts_need_a_currency_and_one_meaning(monkeypatch, text, want):
    from egxlab.market.live_feed import refinery
    monkeypatch.setattr(refinery, "_extract_pdf_text_chunks", lambda _b: f"{text}\nRecord Date 28/12/2026")
    ev, = refinery.extract_pdf_dividend_events(b"x", pdf_sha256="a" * 64, fallback_ticker="AAA")
    assert ev.amount_egp == (None if want is None else D(want))
    disc = SimpleNamespace(heading="Cash Dividend", ticker_hint="AAA", code=1,
                           content_html=f"Dividend per Share : {text}<br/>Record Date : 28/12/2026")
    ev, = refinery.extract_egx_disclosure_dividend_events([disc])
    assert ev.amount_egp == (None if want is None else D(want))


def _sync(tmp_path, monkeypatch, **radar_fns):
    from egxlab.market.live_feed import llm, radar, sync
    quotes = pd.DataFrame([{"ticker": "AAA", "name": "Aaa", "close": 1.0}])
    for name, fn in {"fetch_egx_quotes": lambda: quotes, "discover_news": lambda: [], "discover_egx_disclosures": lambda **k: [],
                     "unreachable_sources": lambda: [], **radar_fns}.items():
        monkeypatch.setattr(radar, name, fn)
    monkeypatch.setattr(llm, "_build_client", lambda client=None: None)
    monkeypatch.setattr(llm, "is_configured", lambda: False)
    return sync


def _rows(db, sql):
    with duckdb.connect(str(db), read_only=True) as con:
        return con.execute(sql).fetchall()


def test_sync_writes_the_app_database_and_fails_when_a_feed_is_down(tmp_path, monkeypatch):  # 10, 15
    sync = _sync(tmp_path, monkeypatch)
    assert sync.main(["--home", str(tmp_path), "--pdf-dir", str(tmp_path / "pdf")]) == 0
    assert _rows(tmp_path / "aer.duckdb", "SELECT ticker FROM quotes") == [("AAA",)]
    sync = _sync(tmp_path, monkeypatch, fetch_egx_quotes=lambda: pd.DataFrame(columns=["ticker"]))
    assert sync.main(["--home", str(tmp_path), "--pdf-dir", str(tmp_path / "pdf")]) == 1
    sync = _sync(tmp_path, monkeypatch, unreachable_sources=lambda: ["Mubasher news"])
    assert sync.main(["--home", str(tmp_path), "--pdf-dir", str(tmp_path / "pdf")]) == 1


def test_an_unread_pdf_is_tried_again_and_the_exchange_ticker_wins(tmp_path, monkeypatch):   # 17, S1
    from egxlab.market.live_feed import radar, refinery
    sync = _sync(tmp_path, monkeypatch)
    link = radar.RawDisclosureLink(source="EGX", title="t", url="u", ticker_hint="AAA.CA")
    text = {"v": ""}
    monkeypatch.setattr(refinery, "_extract_pdf_text_chunks", lambda _b: text["v"])
    run = lambda: sync._prepare_disclosures_stage([(link, b"%PDF-1")], {"AAA", "BBB"}, set(), pdf_dir=tmp_path / "pdf")  # noqa: E731
    assert run() == ([], [])
    text["v"] = "Dividend 0.50 EGP\nRecord Date 28/12/2026"
    monkeypatch.setattr(sync.hydrogen_brain, "summarize_disclosure_pdf", lambda *a, **k: SimpleNamespace(
        canonical_ticker="BBB", company_name="B", qualitative_notes=None))
    processed, batches = run()
    assert len(processed) == 1 and batches[0][0][0].ticker == "AAA"


def _event(refinery, eid, notes, amount=None, day=None):
    return refinery.DeterministicEvent(event_id=eid, ticker="AAA", company_name="A", event_type="Record",
                                       event_date=day or date(2099, 1, 5), amount_egp=amount, notes=notes)


def test_one_payment_keeps_one_row_and_a_moved_vendor_date_leaves(tmp_path, monkeypatch):     # S2
    from egxlab.market.live_feed import refinery
    sync = _sync(tmp_path, monkeypatch)
    con = duckdb.connect()
    sync.init_schema(con)
    sync._upsert_events(con, [_event(refinery, "bff", "Official EGX cash dividend notice.", D("0.5"))])
    sync._upsert_events(con, [_event(refinery, "pdf", "Deterministic PDF extraction.")])
    assert con.execute("SELECT event_id, amount_egp FROM events").fetchall() == [("bff", D("0.5"))]
    sync._upsert_events(con, [_event(refinery, "pdf", "Deterministic PDF extraction.", D("0.5"))])
    assert con.execute("SELECT event_id FROM events").fetchall() == [("pdf",)]
    tv = "Deterministic TradingView EGX dividend schedule."
    moved, kept = _event(refinery, "tv1", tv, day=date(2099, 2, 1)), _event(refinery, "tv2", tv, day=date(2099, 2, 8))
    past = _event(refinery, "tv0", tv, day=date(2020, 1, 1))
    sync._upsert_events(con, [past, moved, kept])
    sync._drop_moved_tv_events(con, pd.DataFrame({"ticker": ["AAA"]}), [kept])
    assert {r[0] for r in con.execute("SELECT event_id FROM events").fetchall()} == {"pdf", "tv0", "tv2"}


def test_a_notice_without_an_amount_keeps_the_vendor_amount_and_says_so(tmp_path, monkeypatch):
    from egxlab.market.live_feed import refinery, sync
    con = duckdb.connect(str(tmp_path / "v.duckdb"))
    sync.init_schema(con)
    sync._upsert_events(con, [_event(refinery, "tv", "TradingView calendar", D("0.5"))])
    for _ in range(2):                                          # the same notice is read again on the next sync
        sync._upsert_events(con, [_event(refinery, "egx", "Official EGX notice")])
    row, = con.execute("SELECT event_id, amount_egp, notes FROM events").fetchall()
    assert row[:2] == ("egx", D("0.5")) and "amount from TradingView" in row[2]
    sync._upsert_events(con, [_event(refinery, "tv", "TradingView calendar", D("0.6"))])
    assert con.execute("SELECT event_id, amount_egp FROM events").fetchall() == [("egx", D("0.6"))]


def test_analysed_news_is_never_replaced_and_a_broken_database_stops_the_sync(tmp_path, monkeypatch):   # S3
    sync = _sync(tmp_path, monkeypatch)
    con = duckdb.connect()
    sync.init_schema(con)
    row = {"article_hash": "h", "published_at": datetime(2026, 12, 1, tzinfo=UTC), "source": "s", "ticker": "AAA", "headline": "x",
           "sentiment": "Bullish", "is_material": True, "takeaway": sync.OFFLINE_TAKEAWAY, "url": "u"}
    sync._upsert_news(con, [row])
    sync._upsert_news(con, [{**row, "takeaway": "Analysed."}])
    sync._upsert_news(con, [{**row, "takeaway": sync.OFFLINE_TAKEAWAY, "sentiment": "Neutral"}])
    assert con.execute("SELECT takeaway, sentiment FROM news").fetchall() == [("Analysed.", "Bullish")]
    monkeypatch.setattr(sync.time, "sleep", lambda _s: None)
    bad = tmp_path / "bad.duckdb"
    bad.write_bytes(b"not a database" * 400)
    with pytest.raises(duckdb.Error):
        sync._fetch_ro_snapshot(bad)


def test_model_text_with_figures_is_not_stored():                                        # S5
    from egxlab.market.live_feed.llm import _without_figures
    assert _without_figures("Margins improved. Profit rose 45%. Demand is firm.") == "Margins improved. Demand is firm."
    assert "figures" in _without_figures("سعر السهم ٤٥ جنيه")


def test_a_404_keeps_the_dividend_history(tmp_path):                                     # S4
    from egxlab.staging.corporate_actions import collect_stockanalysis_dividends
    store = tmp_path / "stockanalysis_dividends.json"
    store.write_text(json.dumps({"tickers": {"AAA": {"ticker": "AAA", "status": "OK", "history_count": 1, "history": [{"ex": "2025-01-01"}],
                                                     "checked_at_utc": "2020-01-01T00:00:00+00:00"}}}), encoding="utf-8")
    doc = collect_stockanalysis_dividends(tmp_path, ["AAA"], fetcher=lambda *a, **k: (404, b""))
    assert doc["tickers"]["AAA"]["history_count"] == 1 and doc["tickers"]["AAA"]["status"] == "NOT_FOUND"


def test_a_live_split_lookup_uses_the_collector_quota_journal(tmp_path, monkeypatch):     # S8
    from egxlab.staging import corporate_actions, eodhd_capture
    recon = {"stocks": [{"symbol": f"{t}.EGX", "counts": {"SPLIT_OR_BASIS_DIFF": 1}} for t in ("AAA", "BBB", "CCC")]}
    home = tmp_path / "eodhd"
    home.mkdir()
    used, calls = {"n": 18}, []
    monkeypatch.setattr(eodhd_capture, "read_usage", lambda _t, _d: eodhd_capture.Usage(used["n"], 20, 0))

    def request(path, _q, _t):
        calls.append(path)
        used["n"] += 1
        return "DATA", b"[]"
    monkeypatch.setattr(eodhd_capture, "_request", request)
    res = corporate_actions.collect_eodhd_targeted_splits(tmp_path, recon, eodhd_home=home, max_calls=5, token="demo-token")
    assert calls == ["splits/AAA.EGX", "splits/BBB.EGX"] and res["requests"] == 2 and len(list(home.glob("quota-*.sqlite"))) == 1
    res = corporate_actions.collect_eodhd_targeted_splits(tmp_path, recon, eodhd_home=home, max_calls=5, token="demo-token")
    assert res["status"] == "QUOTA_EXHAUSTED" and len(calls) == 2
    res = corporate_actions.collect_eodhd_targeted_splits(tmp_path, recon, eodhd_home=None, max_calls=5, token="demo-token")
    assert res["status"] == "QUOTA_UNVERIFIED" and len(calls) == 2


def test_a_damaged_checkpoint_is_kept_and_reported(tmp_path):                            # S6
    from egxlab.staging.unified_refresh import UnifiedRefreshCoordinator
    coord = UnifiedRefreshCoordinator(tmp_path)
    coord.checkpoint_path.write_text("{broken", encoding="utf-8")
    st = coord.load_checkpoint()
    assert "CHECKPOINT_UNREADABLE" in st["failures"][0]["reason"]
    assert coord.checkpoint_path.with_suffix(".corrupt.json").read_text(encoding="utf-8") == "{broken"


def test_the_legacy_feed_copy_brings_its_unsaved_rows(tmp_path):                         # S7
    from egxlab.market.live_feed import maybe_migrate_legacy_aer_db
    old, new = tmp_path / "old.duckdb", tmp_path / "home" / "aer.duckdb"
    con = duckdb.connect(str(old))
    con.execute("PRAGMA disable_checkpoint_on_shutdown")
    con.execute("CREATE TABLE t(a INT)")
    con.execute("CHECKPOINT")
    con.execute("INSERT INTO t VALUES (7)")
    con.close()
    assert Path(f"{old}.wal").is_file()
    assert maybe_migrate_legacy_aer_db(new, legacy_path=old)
    assert _rows(new, "SELECT a FROM t") == [(7,)]


@pytest.mark.parametrize("book, want", [                                                 # S12
    ({"has_ledger_events": True, "positions": {}}, []),
    ({"has_ledger_events": True, "positions": {"AAA": 5, "SOLD": 0}}, ["AAA"]),
    ({"has_ledger_events": False, "positions": {}}, ["OLD"]),
])
def test_sold_names_leave_the_aer_portfolio(tmp_path, monkeypatch, book, want):
    from contextlib import nullcontext
    from egxlab.api import aer_view
    monkeypatch.setattr("egxlab.ledger.book.read_audited_book", lambda *a, **k: book)
    fallback = tmp_path / "holdings.json"
    fallback.write_text('{"portfolio": ["OLD"], "watchlist": []}', encoding="utf-8")
    svc = SimpleNamespace(mode="real", settings=SimpleNamespace(account_id="main"), origins=set(),
                          store=lambda: nullcontext(None), _visible=lambda _s: ([], None))
    assert aer_view._resolve_holdings(svc, fallback).portfolio == want


# ------------------------------------------------------------------ privacy, the query tool and the assistant
def _hydrogen(tmp_path, monkeypatch, post):
    from starlette.testclient import TestClient
    from egxlab.api.app import create_app
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-123")
    for k in ("EGXLAB_HYDROGEN_STORE_INTERACTIONS", "EGXLAB_HYDROGEN_ALLOW_PRIVATE_CLOUD"):
        monkeypatch.delenv(k, raising=False)
    app = create_app(load_settings(None, home=tmp_path / "home", mode="demo"), port=8826, token="tok")
    app.state.hydrogen._http_post = post
    client = TestClient(app, base_url="http://127.0.0.1:8826")

    def chat(message, sid="s1"):
        r = client.post("/api/v1/agent/chat", json={"message": message, "session_id": sid},
                        headers={"origin": "http://127.0.0.1:8826", "x-egx-session": "tok"})
        assert r.status_code == 200, r.text
        return r.json()["data"]
    return app.state.hydrogen, chat


def test_google_stores_nothing_by_default_and_the_chat_still_remembers(tmp_path, monkeypatch):    # 12
    seen = []

    def post(payload, _key):
        seen.append(payload)
        return {"id": "x", "steps": [{"type": "model_output", "content": [{"type": "text", "text": f"answer {len(seen)}"}]}]}
    _, chat = _hydrogen(tmp_path, monkeypatch, post)
    chat("What is a quant engine?")
    chat("Tell me more")
    assert all(p["store"] is False and "previous_interaction_id" not in p for p in seen)
    texts = [s["content"][0]["text"] for s in seen[1]["input"]]
    assert texts == ["What is a quant engine?", "answer 1", "Tell me more"]
    chat("Unrelated", sid="s2")
    assert len(seen[2]["input"]) == 1


@pytest.mark.parametrize("message", ["I own 5000 COMI at 80 EGP", "we bought COMI last week", "I have 300 COMI", "what if 5,000 shares drop",
                                     "I've got 200 COMI", "اشتريت سهم التجاري"])
def test_a_message_about_own_holdings_stays_on_this_pc(tmp_path, monkeypatch, message):           # S18
    def post(*_a):
        raise AssertionError("sent to the cloud")
    _, chat = _hydrogen(tmp_path, monkeypatch, post)
    assert chat(message)["mode"] == "local_command"


@pytest.mark.parametrize("message, dry", [("build snapshot", True), ("build snapshot, don't confirm", True), ("do not confirm build snapshot", True),
                                          ("build snapshot confirm", False)])
def test_only_a_real_confirmation_builds_a_snapshot(tmp_path, monkeypatch, message, dry):         # S10
    agent, _ = _hydrogen(tmp_path, monkeypatch, None)
    seen = []
    monkeypatch.setattr(agent, "_invoke_tool", lambda name, args, ctx: (seen.append((name, args)) or {"ok": True, "message": "m"}, True, 1))
    agent._run_local_fallback(message=message, ui_context=None, ctx=SimpleNamespace(allow_live_quota=False, ui_actions=[], is_cloud=False), traces=[])
    assert ("build_market_snapshot", {"dry_run": dry}) in seen


def test_the_cloud_assistant_reads_only_documents_allowed_for_it(tmp_path, monkeypatch):          # 12
    from contextlib import nullcontext
    from egxlab import library as LIB
    agent, _ = _hydrogen(tmp_path, monkeypatch, None)
    uses = []
    monkeypatch.setattr(agent.svc, "store", lambda: nullcontext(None))
    monkeypatch.setattr(LIB, "ask", lambda s, st, q, scope: uses.append(scope.use) or SimpleNamespace(model_dump=lambda mode: {}))
    for cloud in (True, False):
        agent._tool_ask_library({"query": "x"}, SimpleNamespace(is_cloud=cloud))
    assert uses == ["assistant_context", "search"]


def test_a_query_cannot_read_a_file_through_a_same_named_cte(tmp_path):                           # 11
    from egxlab.mcp_server import check_select
    f = (tmp_path / "secret.csv").as_posix()
    con = duckdb.connect()
    check_select(con, "WITH a AS (SELECT 1 AS x) SELECT * FROM a")
    for name in (f, "secret.csv", r"..\secret.csv"):
        with pytest.raises(ValueError, match="refused"):
            check_select(con, f'SELECT * FROM (WITH "{name}" AS (SELECT 1) SELECT 1) t, "{name}"')
