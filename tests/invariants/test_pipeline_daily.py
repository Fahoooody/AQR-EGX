"""Required shared checks at the level of the whole daily lane (START_HERE 'Required shared checks')."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from egxlab import contracts as C
from egxlab import pipeline
from egxlab.agents.providers import MockProvider
from egxlab.config import AIConfig, load_settings
from egxlab.db.store import Store
from egxlab.ingest.demo import build_demo
from egxlab.ledger import writer as lw
from egxlab.marketdata import Bar, bars_asof, put_bars
from egxlab.ops import backup
from egxlab.ops.entry import record_correction, record_fill

pytestmark = pytest.mark.invariant


@pytest.fixture
def demo(tmp_path):
    st = load_settings(home=tmp_path / "home", mode="demo")
    s = Store.open(st.db_path)
    build_demo(s, sessions=260)
    pipeline.seed_demo_ledger(s)
    yield s, st
    s.close()


def _count(s: Store, table: str) -> int:
    return s.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def test_report_reproduces_records_and_rerun_is_idempotent(demo):
    s, st = demo
    r = pipeline.run_daily(s, st)
    assert r.status == "COMPLETE"
    assert pipeline.verify_report(s, r.report.report_id, r.paths["json"]) == []
    before = (_count(s, "docs"), _count(s, "ledger_events"), _count(s, "runs"))
    r2 = pipeline.run_daily(s, st)
    assert r2.reused and r2.report.report_id == r.report.report_id
    assert (_count(s, "docs"), _count(s, "ledger_events"), _count(s, "runs")) == before


def test_later_revision_does_not_change_earlier_report(demo, monkeypatch):
    s, st = demo
    issued = datetime.now(timezone.utc) + timedelta(seconds=1)
    r1 = pipeline.run_daily(s, st, issued_at=issued)
    last = bars_asof(s).sort_values("session").iloc[-1]
    import egxlab.marketdata as md
    monkeypatch.setattr(md, "utcnow", lambda: issued + timedelta(days=1))   # revision recorded after issue
    obs = C.SourceObservation(observation_id="rev1", origin=C.Origin.DEMO, source_id="demo:rev", source_identity="revision",
                              fetched_at=issued + timedelta(days=1), content_hash="x", parser_version="t")
    px = Decimal(str(round(last["close"] * 1.5, 2)))
    put_bars(s, [Bar(last["security_id"], last["session"], px, px, px, px, Decimal(1000))], obs, available_at=issued + timedelta(days=1))
    r2 = pipeline.run_daily(s, st, issued_at=issued, force_new_run=True)
    assert r2.report.numeric_hash == r1.report.numeric_hash
    assert pipeline.verify_report(s, r1.report.report_id) == []


def test_real_mode_never_uses_demo_data(tmp_path):
    st = load_settings(home=tmp_path, mode="real")
    s = Store.open(st.db_path)
    build_demo(s, sessions=120)          # demo rows in the real database must still be ignored
    r = pipeline.run_daily(s, st)
    s.close()
    assert r.report.body["cards"] == []
    assert any(f.startswith("NO_REAL_PRICE_DATA") for f in r.report.body["coverage"]["flags"])
    # the owner's flat fee profile needs no rules, so fees are not "unknown"; the RuleBook profile still blocks
    assert not any(f.startswith("COST_RULES_UNKNOWN") for f in r.report.body["coverage"]["flags"])
    st_rb = load_settings(home=tmp_path / "rb", mode="real", cost_profile="rulebook")
    s2 = Store.open(st_rb.db_path)
    assert any(f.startswith("COST_RULES_UNKNOWN") for f in pipeline.run_daily(s2, st_rb).report.body["coverage"]["flags"])
    s2.close()


def test_stale_and_unsupported_never_become_confident_buys(demo):
    s, st = demo
    pipeline.register_demo_strategy(s)
    r = pipeline.run_daily(s, st)
    for c in r.report.body["cards"]:
        if c["stale"] or any(f.startswith(("NO_PRICE", "DELISTED")) for f in c["coverage_flags"]):
            assert c["action"] in ("ABSTAIN", "HOLD", "REDUCE", "AVOID")
        if c["action"] == "BUY":
            assert c["net_opportunity"] is not None and c["net_opportunity"] > 0
            assert c["confidence"] != "NONE"
    # without any matured record, confidence is NONE -> no BUY at all
    assert all(c["action"] != "BUY" for c in r.report.body["cards"])


def test_provider_outage_and_budget_exhaustion_give_partial_coverage(demo):
    s, st = demo
    from egxlab.news import ingest_demo_news
    from egxlab.config import ROOT
    ingest_demo_news(s, ROOT / "fixtures" / "sources")
    st2 = load_settings(home=st.home, mode="demo", ai=AIConfig(provider="mock", max_calls_per_run=0))
    r = pipeline.run_daily(s, st2, mock=MockProvider({}), force_new_run=True)
    flags = r.report.body["coverage"]["flags"]
    assert any(f.startswith("AI_NOT_SENT_BUDGET") for f in flags)
    assert r.report.body["cards"] and r.status == "COMPLETE"      # numbers still produced
    st3 = load_settings(home=st.home, mode="demo", ai=AIConfig(provider="mock"))
    r = pipeline.run_daily(s, st3, mock=MockProvider({}, fail_roles={"News Evidence Analyst", "Report Writer"}), force_new_run=True)
    assert any(f.startswith("AI_HTTP_ERROR") for f in r.report.body["coverage"]["flags"])   # sent and failed: counted
    assert r.report.body["narrative"]["source"] == "template"
    from egxlab.agents import attempts as AT          # each request was reserved in the store and its failure recorded
    atts = AT.attempts_where(s, "json_extract(payload,'$.run_id')=?", (r.report.run_id,))
    assert atts and {AT.outcome_of(s, a.attempt_id).outcome for a in atts} == {"HTTP_ERROR"}


def test_interrupted_run_recovers_without_duplicates(demo, monkeypatch):
    s, st = demo
    real = pipeline.assess_security
    calls = {"n": 0}

    def boom(**kw):
        calls["n"] += 1
        if calls["n"] == 3:
            raise KeyboardInterrupt("power cut")
        return real(**kw)

    monkeypatch.setattr(pipeline, "assess_security", boom)
    with pytest.raises(KeyboardInterrupt):
        pipeline.run_daily(s, st)
    started = s.conn.execute("SELECT run_id, status, started_at FROM runs").fetchall()
    assert [r[1] for r in started] == ["STARTED"]
    monkeypatch.setattr(pipeline, "assess_security", real)
    r = pipeline.run_daily(s, st)
    assert r.status == "COMPLETE" and r.report.run_id == started[0][0]
    assert r.report.issued_at.isoformat() == started[0][2]              # same issue time on resume
    assert s.conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 1
    assert pipeline.verify_report(s, r.report.report_id, r.paths["json"]) == []


def test_manual_entries_are_append_only_and_retry_safe(demo):
    s, st = demo
    kw = dict(account_id="main", side="BUY", security_id="DEMO-FXB", trade_date=pipeline.bars_asof(s)["session"].max(),
              quantity=Decimal(100), price=Decimal("20.00"), fees=Decimal("5.00"), settlement_date=None, submission_id="form-1")
    eid, new = record_fill(s, **kw)
    eid2, new2 = record_fill(s, **kw)                       # double click / retry
    assert new and not new2 and eid == eid2
    n = len(lw.events(s, C.Lane.ACTUAL, "main"))
    cid, _ = record_correction(s, account_id="main", corrects_event_id=eid, on=kw["trade_date"], reason="wrong price", submission_id="c1")
    evs = lw.events(s, C.Lane.ACTUAL, "main")
    assert len(evs) == n + 1 and any(e.event_id == eid for e in evs)   # original kept
    from egxlab.ledger.book import rebuild
    assert rebuild(evs, kw["trade_date"]).shares.get("DEMO-FXB", Decimal(0)) == 0
    assert lw.verify_chain(s) == (True, None)


def test_restore_to_clean_directory_reproduces_saved_report(demo, tmp_path):
    s, st = demo
    r = pipeline.run_daily(s, st)
    b = backup.snapshot(st.home, st.db_path.name, tmp_path / "bk")
    cp_log = tmp_path / "checkpoints.jsonl"
    backup.checkpoint(st.db_path, cp_log)
    target = tmp_path / "restored"
    backup.restore(b.path, target)
    s2 = Store.open(target / st.db_path.name)
    try:
        saved_json = target / r.paths["json"].relative_to(st.home)
        assert pipeline.verify_report(s2, r.report.report_id, saved_json) == []
        from egxlab.ledger.book import rebuild
        e1 = lw.events(s, C.Lane.ACTUAL, "main")
        e2 = lw.events(s2, C.Lane.ACTUAL, "main")
        d = r.report.as_of_session
        assert rebuild(e1, d).shares == rebuild(e2, d).shares and rebuild(e1, d).cash_settled == rebuild(e2, d).cash_settled
        assert lw.verify_chain(s2) == (True, None)
        assert backup.check_against_checkpoints(target / st.db_path.name, cp_log) == []
    finally:
        s2.close()
    with pytest.raises(RuntimeError, match="not empty"):
        backup.restore(b.path, target)
