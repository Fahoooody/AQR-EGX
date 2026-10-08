"""Pure-function tests for the dashboard helpers and write actions (no streamlit runtime)."""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

from egxlab import contracts as C
from egxlab.db.store import Store
from egxlab.ledger.writer import events
from egxlab.research import registry
from egxlab.ui import actions, charts, helpers as H


def test_parse_args_and_banner():
    ns = H.parse_args(["--mode", "demo", "--home", "/x", "--unknown", "1"])
    assert (ns.mode, ns.home) == ("demo", "/x")
    kind, text = H.banner("demo", "available")
    assert kind == "demo" and "fictional" in text and "'available'" in text
    assert "Report clock" not in H.banner("demo", "recorded")[1]
    kind, text = H.banner("real")
    assert kind == "real" and "REAL MODE" in text


def test_fmt_and_parse_decimal():
    assert H.fmt_num(None) == H.DASH
    assert H.fmt_num(1234.5) == "1,234.50"
    assert H.fmt_num(-0.0123, "pct") == f"{H.MINUS}1.23%"
    assert H.parse_decimal("1,250.5") == Decimal("1250.5")
    for bad in ("abc", "0", "-3", "nan"):
        with pytest.raises(ValueError):
            H.parse_decimal(bad)
    assert H.parse_decimal("0", positive=False) == 0


def test_interval_kind_never_claims_unsupported_90():
    full = {"quantiles": {"q05": 1, "q25": 2, "q50": 3, "q75": 4, "q95": 5}}
    quart = {"quantiles": {"q25": 2, "q50": 3, "q75": 4, "q05": None, "q95": None}}
    assert "central 90% predictive interval" in H.interval_kind(full)
    k = H.interval_kind(quart)
    assert "quartiles only" in k and "q05/q95 not supported" in k
    assert H.interval_kind({"abstain_reason": "short history", "quantiles": {}}) == "abstained"


def _card(**kw):
    c = {"security_id": "S1", "ticker": "AAA", "name_en": "Alpha", "name_ar": "ألفا", "price": 10.0, "price_session": "2025-01-02",
         "stale": False, "held_shares": 0.0, "action": "WATCH", "reason": "r", "net_opportunity": 0.0123, "confidence": "LOW",
         "risk": {"level": "MEDIUM", "volatility_ann": 0.3, "downside_q05_20d": -0.1, "days_to_exit": None, "concentration": 0.0,
                  "vetoes": [], "events": []},
         "forecasts": {"20": {"quantiles": {"q05": 8.0, "q25": 9.0, "q50": 10.0, "q75": 11.0, "q95": 12.0}, "q05": 8.0, "q50": 10.0, "q95": 12.0},
                       "60": {"quantiles": {"q25": 9.0, "q50": 10.0, "q75": 11.0}, "q05": None, "q50": 10.0, "q95": None}}}
    c.update(kw)
    return c


def test_card_row_stale_badge_and_interval_columns():
    row = H.card_row(_card(stale=True), 20)
    assert row["Last price (session)"] == "10.00 (2025-01-02) STALE"
    assert row["90% interval 20s"] == f"8.00 {H.DASH} 12.00" and row["Median 20s"] == "10.00"
    assert row["Held"] == H.DASH and row["Net opportunity"] == "+1.23%"
    unsupported = H.card_row(_card(), 60)
    assert unsupported["90% interval 60s"] == "not supported"


def test_fan_quantiles_only_supported():
    c = _card()
    assert set(H.fan_quantiles(c, 20)) == {"q05", "q25", "q50", "q75", "q95"}
    assert set(H.fan_quantiles(c, 60)) == {"q25", "q50", "q75"}
    assert H.fan_quantiles(c, 5) == {}
    c["forecasts"]["20"]["abstain_reason"] = "x"
    assert H.fan_quantiles(c, 20) == {}


def test_fan_figure_draws_no_unsupported_band():
    import pandas as pd

    hist = pd.DataFrame({"session": [date(2025, 1, d) for d in (1, 2, 3)], "close": [9.0, 9.5, 10.0]})
    fig = charts.price_fan_figure(hist, H.fan_quantiles(_card(), 60), 60, "AAA")
    names = [t.name for t in fig.data]
    assert not any("90%" in (n or "") for n in names) and any("50%" in (n or "") for n in names)
    fig = charts.price_fan_figure(hist, {}, 20, "AAA")
    assert [t.name for t in fig.data] == ["Close"]


def test_horizon_rows_and_news_rows():
    rows = H.horizon_rows(_card())
    assert [r["Horizon (sessions)"] for r in rows] == [20, 60] and rows[1]["q05"] == H.DASH
    n = H.news_rows({"news": [{"fact": "f", "sources": [{"url": "http://x"}, {"source": "s"}]}]})
    assert n[0]["sources"] == ["http://x", "s"]


def test_window_start_and_origin_label():
    cal = [date(2025, 1, d) for d in range(1, 11)]
    assert H.window_start(cal, 3) == date(2025, 1, 8)
    assert H.window_start(cal, None) == date(2025, 1, 1) and H.window_start(cal, 99) == date(2025, 1, 1)
    assert H.window_start([], 5) is None
    assert H.origin_label("DEMO") == "DEMO/FIXTURE (not evidence)"
    assert H.origin_label("FIXTURE,DEMO").startswith("DEMO/FIXTURE")
    assert H.origin_label("REAL") == "REAL" and H.origin_label("REAL,DEMO").startswith("MIXED")


def _ev(eid, t, **kw):
    base = dict(event_id=eid, lane=C.Lane.ACTUAL, account_id="main", event_type=t, event_date=date(2025, 1, 2),
                recorded_at=datetime(2025, 1, 2, tzinfo=timezone.utc), origin=C.Origin.MANUAL)
    base.update(kw)
    return C.LedgerEvent(**base)


def test_ledger_rows_mark_corrections():
    evs = [_ev("e1", C.LedgerEventType.CASH_DEPOSIT, amount=Decimal(100)),
           _ev("e2", C.LedgerEventType.CORRECTION, reference_id="e1", note="typo")]
    rows = H.ledger_rows(evs)
    assert rows[0]["Status"] == "CORRECTED by e2" and rows[1]["Status"] == "CORRECTION of e1"


def test_coverage_rows_flags_stale_and_gaps():
    from egxlab.ingest.coverage import Gap, SecurityCoverage

    mk = lambda sid, last, gaps=(): SecurityCoverage(sid, sid, 10, 8, 80.0, date(2025, 1, 1), last, (), tuple(gaps), 0, 0)
    rows = H.coverage_rows([mk("A", date(2025, 1, 10)), mk("B", date(2025, 1, 5), [Gap(date(2025, 1, 3), date(2025, 1, 4), 2)]), mk("C", None)],
                           {"A": "REAL", "B": "DEMO"}, date(2025, 1, 10))
    assert [r["Stale"] for r in rows] == ["ok", "STALE", "STALE"]
    assert rows[1]["Gaps"].startswith("2025-01-03..2025-01-04 (2)") and rows[1]["Origin"].startswith("DEMO")


def test_backup_rows(tmp_path):
    d = tmp_path / "bk-1"
    d.mkdir()
    (d / "manifest.json").write_text('{"created_at":"t","files":{"a":"x"},"ledger_head":{"seq":3},"integrity_check":"ok"}')
    (tmp_path / "bk-0").mkdir()
    rows = H.backup_rows(tmp_path)
    assert rows[0]["Backup"] == "bk-1" and rows[0]["Ledger head seq"] == 3 and rows[1]["Integrity"] == "no manifest"
    assert H.backup_rows(tmp_path / "missing") == []


# ----------------------------------------------------------------------------- write actions
def test_fill_idempotent_by_submission_id_and_writer_released(tmp_path):
    db = tmp_path / "t.sqlite"
    Store.open(db).close()
    kw = dict(account_id="main", side="BUY", security_id="S1", trade_date=date(2025, 1, 2), quantity=Decimal(10), price=Decimal("5.5"),
              fees=Decimal(0), settlement_date=None)
    ok1, m1 = actions.submit_fill(db, submission_id="n1", **kw)
    ok2, m2 = actions.submit_fill(db, submission_id="n1", **kw)   # double click / retry
    ok3, _ = actions.submit_fill(db, submission_id="n2", **kw)    # genuinely repeated trade
    assert ok1 and ok2 and ok3 and m1.startswith("Recorded") and m2.startswith("Already recorded")
    with Store.open(db) as s:                                      # lock was released after each action
        assert len(events(s, C.Lane.ACTUAL, "main")) == 2


def test_actions_report_writer_locked_and_validation(tmp_path):
    db = tmp_path / "t.sqlite"
    holder = Store.open(db)
    try:
        ok, msg = actions.submit_cash(db, account_id="main", kind="DEPOSIT", on=date(2025, 1, 2), amount=Decimal(5), submission_id="a")
        assert not ok and "write lock" in msg
    finally:
        holder.close()
    ok, msg = actions.submit_correction(db, account_id="main", corrects_event_id="nope", on=date(2025, 1, 2), reason="x", submission_id="b")
    assert not ok and msg.startswith("Refused")
    ok, msg = actions.submit_cash(db, account_id="main", kind="DEPOSIT", on=date(2025, 1, 2), amount=Decimal(5), submission_id="c")
    assert ok
    with Store.open(db) as s:
        eid = events(s, C.Lane.ACTUAL, "main")[0].event_id
    ok, _ = actions.submit_correction(db, account_id="main", corrects_event_id=eid, on=date(2025, 1, 3), reason="wrong amount", submission_id="d")
    assert ok
    assert not actions.submit_correction(db, account_id="main", corrects_event_id=eid, on=date(2025, 1, 3), reason=" ", submission_id="e")[0]


def _hyp():
    return C.Hypothesis(hypothesis_id="h1", family="fam", title="t", sources=[], rationale="r", universe="u", inputs=[], formula={},
                        horizon_sessions=20, rebalance="m", entry_exit="e", costs="c", constraints="k", benchmark="b",
                        failure_conditions="f", trial_budget=5, created_at=datetime(2025, 1, 1, tzinfo=timezone.utc), created_by="owner")


def test_approval_refused_when_gates_fail_then_accepted(tmp_path):
    db = tmp_path / "t.sqlite"
    with Store.open(db) as s:
        h = _hyp()
        registry.register_hypothesis(s, h)
        bad = registry.build_packet(s, hypothesis=h, strategy_version="v-bad", strategy_spec={}, gate_spec=registry.GateSpec(gate_spec_id="g"),
                                    metrics={}, holdout_accesses=[], input_hashes={}, origin=C.Origin.FIXTURE)
        good_metrics = dict(oos_sessions=200, dsr=0.95, max_drawdown=0.1, net_mean_ci_low=0.1, net_mean_2x_cost=0.05)
        # evidence-binding/1: an approvable packet is bound to its stored evaluation (another hypothesis and family, so the
        # queue row of h1 still shows no trials)
        from tests.evidence_helpers import bound_packet, hypothesis
        good = bound_packet(s, hypothesis("h_good", family="fam_good"), metrics=good_metrics)
        assert not bad.all_passed and good.all_passed
        rows = H.gate_rows(bad)
        assert {r["Gate"] for r in rows if r["Result"] == "FAIL"} >= {"oos_sessions", "deflated_sharpe_prob", "net_mean_ci_low"}
        q = H.queue_rows(s)
        assert q[0]["Hypothesis"] == "h1" and q[0]["Trials (family)"] == 0
    ok, msg = actions.submit_approval(db, packet_id=bad.packet_id, approved_by="Owner", statement="I approve this strategy", confirmed=True)
    assert not ok and "gates failed" in msg
    assert not actions.submit_approval(db, packet_id=good.packet_id, approved_by="Owner", statement="I approve this strategy", confirmed=False)[0]
    ok, msg = actions.submit_approval(db, packet_id=good.packet_id, approved_by="Owner", statement="I approve this strategy", confirmed=True)
    assert ok and "apr_" in msg
    with Store.open(db) as s:
        rows = H.approval_rows(s)
    assert rows[0]["Origin"] == "FIXTURE (not evidence)"


# ----------------------------------------------------------------------------- redesigned pages (pure helpers)
def _body(*cards, primary=20):
    return {"primary_horizon": primary, "cards": list(cards), "coverage": {"universe": len(cards)}}


def test_browse_and_filter_rows_search_action_status_and_held():
    a = _card(security_id="S1", ticker="AAA", name_en="Alpha Bank", action="BUY", held_shares=10.0)
    b = _card(security_id="S2", ticker="BBB", name_en="Beta Cement", action="ABSTAIN", price=None, forecasts={})
    rows = H.browse_rows(_body(a, b))
    assert [r["Price status"] for r in rows] == ["Current", "No price"] and [r["Forecast"] for r in rows] == ["Available", "Unavailable"]
    assert [r["Ticker"] for r in H.filter_rows(rows, "bank")] == ["AAA"]
    assert [r["Ticker"] for r in H.filter_rows(rows, actions=["ABSTAIN"])] == ["BBB"]
    assert [r["Ticker"] for r in H.filter_rows(rows, statuses=["No price"])] == ["BBB"]
    assert [r["Ticker"] for r in H.filter_rows(rows, held_only=True)] == ["AAA"]


def test_opportunities_are_actionable_cards_buys_first_by_stored_net():
    cards = [_card(security_id=s, ticker=s, action=a, net_opportunity=n) for s, a, n in
             (("W", "WATCH", 0.5), ("B1", "BUY", 0.01), ("S", "SELL", -0.02), ("B2", "BUY", 0.03), ("X", "ABSTAIN", None))]
    assert [c["ticker"] for c in H.opportunities(_body(*cards))] == ["B2", "B1", "S"]


def test_forecast_view_reports_what_is_supported_and_never_fills_gaps():
    c = _card()
    assert H.forecast_view(c, 20)["kind"] == "90" and H.forecast_view(c, 20)["low90"] == 8.0
    v60 = H.forecast_view(c, 60)
    assert v60["kind"] == "50" and v60["low90"] is None and v60["high90"] is None
    assert H.forecast_view(c, 5)["kind"] == "none"
    c["forecasts"]["20"]["abstain_reason"] = "short history"
    assert H.forecast_view(c, 20) == {"kind": "abstained", "reason": "short history", "model": None}


def test_equity_series_uses_stored_book_equity_only():
    class R:
        def __init__(self, d, eq):
            self.as_of_session, self.body, self.issued_at = d, {"book": {"equity": eq}}, d
    df = H.equity_series([R(date(2025, 1, 3), 110.0), R(date(2025, 1, 2), None), R(date(2025, 1, 1), 100.0)])
    assert list(df["equity"]) == [100.0, 110.0] and list(df["session"]) == [date(2025, 1, 1), date(2025, 1, 3)]


def test_ledger_plain_rows_say_what_happened_and_mark_corrections():
    evs = [_ev("e1", C.LedgerEventType.BUY_FILL, security_id="S1", quantity=Decimal(4000), price=Decimal("41.09"), event_date=date(2025, 1, 2)),
           _ev("e2", C.LedgerEventType.CORRECTION, reference_id="e1", note="typo", event_date=date(2025, 1, 3))]
    rows = H.ledger_plain_rows(evs, {"S1": "AAA"})
    assert rows[0]["Status"] == "Correction of an earlier entry" and rows[1]["Status"].startswith("Cancelled by a correction")
    assert rows[1]["What happened"] == "Bought 4,000 AAA at 41.09 EGP"


def test_blocker_summary_counts_securities_per_stored_reason():
    from egxlab.ui import plain

    flag = "NOT_ADMITTED: staged research-only data (BASIS:UNKNOWN; STALE:2 sessions behind expected 2026-10-06 (PROVISIONAL))"
    cards = [_card(security_id=s, action="ABSTAIN", coverage_flags=["NO_PRICE", flag, "FEATURE:nan:mom_20"]) for s in ("S1", "S2")]
    out = dict(H.blocker_summary(_body(*cards, _card(security_id="S3", action="BUY", coverage_flags=["NO_PRICE"])), plain.split_blockers))
    assert out == {"NO_PRICE": 2, "BASIS:UNKNOWN": 2, "STALE:2 sessions behind expected 2026-10-06 (PROVISIONAL)": 2}


def test_latest_backup_age_days():
    assert H.latest_backup_age_days([{"Created": "2025-01-01T10:00:00"}], date(2025, 1, 4)) == 3
    assert H.latest_backup_age_days([{"Created": "—"}], date(2025, 1, 4)) is None and H.latest_backup_age_days([], date(2025, 1, 4)) is None
