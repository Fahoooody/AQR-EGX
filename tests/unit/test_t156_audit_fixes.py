"""Regressions for the 2026-12-22 deep audit (T-156). Each test reproduces one finding."""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal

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


def _curve(sp, closes, dates=(THU, SUN)):
    return reconstruct_tracker_performance(sp=sp, as_of_date="", dates=list(dates), closes_by_date=closes,
                                           bm_returns_by_date={}, latest_closes={})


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
