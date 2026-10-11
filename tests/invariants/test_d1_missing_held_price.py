"""D1 (independent audit of 615c09a): a held security without a usable price must not abort the daily run.

Policy: holdings value and equity are UNAVAILABLE (``None``, never 0, no substituted price) whenever any held security has no
price; the report is written as PARTIAL with a ``VALUATION_UNAVAILABLE`` flag naming each security and its reason; every owner
proposal that needs the valuation is withheld (``PROPOSAL_WITHHELD``); per-security facts of the priced securities stay. A
genuinely unrecoverable failure marks the run FAILED (retryable) and re-raises; an interrupt that is not an ``Exception``
leaves the run STARTED for the same-run retry. SYNTHETIC DEMO/FIXTURE homes only; nothing here touches real data."""
from __future__ import annotations

import argparse
import json
from datetime import date, datetime, timezone
from decimal import Decimal as D

import pytest

from egxlab import contracts as C
from egxlab import marketdata as md
from egxlab import pipeline
from egxlab.config import load_settings
from egxlab.db.store import Store
from egxlab.execution import definition as DEF
from egxlab.ingest.demo import build_demo
from egxlab.ledger import writer as lw
from egxlab.ops.entry import record_cash, record_fill
from egxlab.report.render import to_html, to_markdown

pytestmark = pytest.mark.invariant

UNPRICED = "DEMO-NOPX"      # a held security that has no bar at all
PRICED = "DEMO-FXA"


def _settings(tmp_path, mode="demo"):
    return load_settings(None, home=tmp_path / "home", mode=mode)


def _hold(s: Store, st, sid: str = UNPRICED, *, qty: str = "100", on: date | None = None, cash: bool = True) -> None:
    """The owner's manual purchase of ``sid`` (demo home), dated inside the demo calendar."""
    on = on or date(2024, 3, 3)
    if cash:
        record_cash(s, account_id=st.account_id, kind="DEPOSIT", on=on, amount=D("500000"), submission_id=f"cash-{sid}",
                    origin=C.Origin.DEMO, mode=st.mode)
    record_fill(s, account_id=st.account_id, side="BUY", security_id=sid, trade_date=on, quantity=D(qty), price=D("10.00"),
                fees=D("2.00"), settlement_date=None, submission_id=f"fill-{sid}", origin=C.Origin.DEMO, mode=st.mode)


@pytest.fixture
def demo(tmp_path):
    st = _settings(tmp_path)
    s = Store.open(st.db_path)
    build_demo(s, sessions=200)
    pipeline.seed_demo_ledger(s)
    yield s, st
    s.close()


@pytest.fixture
def only_unpriced(tmp_path):
    """A demo home whose only holding is the unpriced one (the other securities are priced but not held)."""
    st = _settings(tmp_path)
    s = Store.open(st.db_path)
    build_demo(s, sessions=200)
    _hold(s, st)
    yield s, st
    s.close()


def _run(s: Store, st, **kw):
    return pipeline.run_daily(s, st, **kw)


def _flag(body, prefix):
    return [f for f in body["coverage"]["flags"] if f.startswith(prefix)]


# ------------------------------------------------------------------------------------------ control: fully priced
def test_fully_priced_run_is_complete_with_numbers_and_no_valuation_flag(demo):
    s, st = demo
    r = _run(s, st)
    b = r.report.body
    assert r.status == "COMPLETE"
    assert b["book"]["equity"] is not None and b["book"]["holdings_value"] is not None and b["book"]["equity"] > 0
    assert not _flag(b, "VALUATION_UNAVAILABLE") and not _flag(b, "PROPOSAL_WITHHELD") and "valuation_unavailable" not in b["book"]
    run = s.run(r.report.run_id)
    assert run["status"] == "COMPLETE" and "valuation_unavailable" not in json.loads(run["detail"])


# ------------------------------------------------------------------------------------------ some / all held missing
def test_some_held_prices_missing_gives_a_partial_report_with_unavailable_valuation(demo):
    s, st = demo
    _hold(s, st)                                               # DEMO-FXA/E/F/D are priced; NOPX is not
    r = _run(s, st)                                            # raised BookError("no price for ['DEMO-NOPX']") before the fix
    b = r.report.body
    assert r.status == "PARTIAL"
    # both valuation sites: holdings value (market_value) and equity are unavailable, never 0
    assert b["book"]["holdings_value"] is None and b["book"]["equity"] is None
    assert b["book"]["valuation_unavailable"] == [UNPRICED]
    [flag] = _flag(b, "VALUATION_UNAVAILABLE")
    assert UNPRICED in flag and "NO_PRICE" in flag
    assert not b["coverage"]["stage_errors"]
    # priced securities keep their facts
    cards = {c["security_id"]: c for c in b["cards"]}
    assert cards[PRICED]["price"] is not None and cards[UNPRICED]["price"] is None
    assert cards[UNPRICED]["risk"]["concentration"] is None
    # the report exists, the run is PARTIAL and records which securities lack a price
    assert s.query(pipeline.DailyReport, where="json_extract(payload,'$.run_id')=?", params=(r.report.run_id,))
    run = s.run(r.report.run_id)
    assert run["status"] == "PARTIAL" and json.loads(run["detail"])["valuation_unavailable"] == [UNPRICED]
    assert pipeline.verify_report(s, r.report.report_id, r.paths["json"]) == []
    # the cash, receivable and position facts are still reported
    assert b["book"]["cash_settled"] is not None and b["book"]["positions"][UNPRICED] == 100.0


def test_all_held_prices_missing_gives_a_partial_report(only_unpriced):
    s, st = only_unpriced
    r = _run(s, st)
    b = r.report.body
    assert r.status == "PARTIAL" and b["book"]["equity"] is None and b["book"]["holdings_value"] is None
    assert b["book"]["valuation_unavailable"] == [UNPRICED] and _flag(b, "VALUATION_UNAVAILABLE")
    assert any(c["price"] is not None for c in b["cards"])      # the priced (unheld) universe is still reported


def test_no_price_data_at_all_with_a_holding_is_partial_not_complete(tmp_path):
    st = _settings(tmp_path, mode="real")
    s = Store.open(st.db_path)
    try:
        record_cash(s, account_id=st.account_id, kind="DEPOSIT", on=date(2026, 1, 5), amount=D("1000"), submission_id="d",
                    origin=C.Origin.MANUAL, mode="real")
        record_fill(s, account_id=st.account_id, side="BUY", security_id="REAL-X", trade_date=date(2026, 1, 6), quantity=D(10),
                    price=D("5"), fees=D(0), settlement_date=None, submission_id="f", origin=C.Origin.MANUAL, mode="real")
        r = _run(s, st)
    finally:
        s.close()
    b = r.report.body
    assert r.status == "PARTIAL" and b["book"]["equity"] is None and b["book"]["holdings_value"] is None
    assert _flag(b, "VALUATION_UNAVAILABLE") and _flag(b, "NO_REAL_PRICE_DATA")


def test_the_unavailable_reason_comes_from_the_security_state_flags(demo):
    s, st = demo
    _hold(s, st)
    # the demo's delisted FXD has a stale last close; an unpriced SUSPENDED/DELISTED/identity-less held security is named with
    # the flags it carries (here: no price and no identity on the date)
    b = _run(s, st).report.body
    [flag] = _flag(b, "VALUATION_UNAVAILABLE")
    assert f"{UNPRICED} (NO_PRICE" in flag and "IDENTITY_UNRESOLVED_ON_DATE" in flag


# ------------------------------------------------------------------------------------------ proposals withheld
def _legacy(s):
    pipeline.register_demo_strategy(s)


def test_legacy_proposal_is_withheld_when_the_valuation_is_unavailable(demo, tmp_path):
    s, st = demo
    _legacy(s)
    ok = _run(s, st)                                          # control: the same home fully priced proposes
    assert ok.status == "COMPLETE" and ok.report.body["proposal"] is not None
    assert not _flag(ok.report.body, "PROPOSAL_WITHHELD")
    # a second, identical home whose owner also holds the unpriced security (a separate home: re-issuing a run on the same
    # date after a ledger change collides with the stored risk assessments, which is outside D1)
    st2 = load_settings(None, home=tmp_path / "home2", mode="demo")
    with Store.open(st2.db_path) as s2:
        build_demo(s2, sessions=200)
        pipeline.seed_demo_ledger(s2)
        _legacy(s2)
        _hold(s2, st2)
        r = _run(s2, st2)
        b = r.report.body
        assert r.status == "PARTIAL" and b["proposal"] is None
        [w] = _flag(b, "PROPOSAL_WITHHELD")
        assert w.startswith("PROPOSAL_WITHHELD: portfolio valuation unavailable") and UNPRICED in w
        n_prop = lambda c: c.execute("SELECT COUNT(*) FROM docs WHERE kind='PortfolioProposal'").fetchone()[0]  # noqa: E731
        assert n_prop(s2.conn) == n_prop(s.conn) - 1                          # the owner proposal is the one not written
        assert not _flag(b, "STAGE_FAILED") and b["paper"] is not None        # the paper account is a separate book
        for c in b["cards"]:           # no sizing from the withheld proposal; a full exit of a name outside the targets is not a valuation
            assert c["proposed_qty_change"] is None or (c["action"] == "SELL" and float(c["proposed_qty_change"]) == -c["held_shares"])


# ------------------------------------------------------------------------------------------ daily-lane/2 proposal withheld
def _lane2_home(tmp_path, monkeypatch):
    """The end-to-end daily-lane/2 setup of ``test_continuous_daily_lane`` (FIXTURE/DEMO data, a DEMO approval)."""
    from egxlab.features.spec import expr_from_formula
    from egxlab.research import registry as REG
    from egxlab.research import runner as RN
    from egxlab.research import workflow
    from tests.evidence_helpers import hypothesis
    from tests.invariants.test_continuous_daily_lane import STATEMENT, continuous_trial

    settings = _settings(tmp_path)
    monkeypatch.setattr(md, "utcnow", lambda: datetime(2019, 1, 1, tzinfo=timezone.utc))
    with Store.open(settings.db_path) as s:
        build_demo(s, sessions=200)
    monkeypatch.undo()
    h = hypothesis("h_cont_d1", origin=C.Origin.DEMO, family="fam_cont_d1")
    expr = expr_from_formula(h.formula)
    run_cfg = {**RN.DEFAULT_CONFIG, "origin": "DEMO", "allow_rule_origins": ["FIXTURE", "DEMO"]}
    body = DEF.definition(expr, {**RN.DEFAULT_PARAMS, "rebalance": 3}, run_cfg, "DEMO")
    other = DEF.definition(expr, {**RN.DEFAULT_PARAMS, "rebalance": 3, "top_k": 5}, run_cfg, "DEMO")
    with Store.open(settings.db_path) as s:
        cal = sorted(set(md.bars_asof(s, None, origins=[C.Origin.DEMO])["session"]))
        rules = DEF.rules_in_force(pipeline.rulebook_for(s, "demo"), cal[-1], DEF.scope_context(body),
                                   cost_profile="owner-flat-egp2")
        t = continuous_trial(s, h, body, rules, other=other)
        packet, binding = workflow.package_selection(s, h, t, holdout_accesses=[])
        workflow.record_selection_status(s, h, packet, binding)
        REG.approve(s, packet.packet_id, approved_by="Owner", statement=STATEMENT)
        lw.LedgerWriter(s).append(C.LedgerEvent(
            event_id="demo_owner_cash", lane=C.Lane.ACTUAL, account_id=settings.account_id,
            event_type=C.LedgerEventType.CASH_DEPOSIT, event_date=cal[0], recorded_at=datetime(2019, 1, 1, tzinfo=timezone.utc),
            amount=D("100000"), origin=C.Origin.DEMO))
    return settings, cal


def test_daily_lane_2_proposal_is_withheld_and_never_run_on_an_unavailable_valuation(tmp_path, monkeypatch):
    settings, cal = _lane2_home(tmp_path, monkeypatch)
    with Store.open(settings.db_path) as s:
        ok = _run(s, settings, as_of=cal[-4]).report.body            # decision day, fully priced: a real proposal
        assert ok["paper"]["lane"] == "daily-lane/2" and ok["proposal"]["method"] == DEF.DEFINITION_VERSION
        assert ok["proposal"]["positions"] and not _flag(ok, "PROPOSAL_WITHHELD")
        _hold(s, settings, cash=False, on=cal[0])                      # now an unpriced holding
        calls = []
        real = pipeline.definition_proposal
        monkeypatch.setattr(pipeline, "definition_proposal", lambda *a, **k: calls.append(1) or real(*a, **k))   # not reached
        for d in cal[-3:]:                                             # cal[-1] is the next decision session
            r = _run(s, settings, as_of=d)
            b = r.report.body
            assert r.status == "PARTIAL" and b["proposal"] is None and b["book"]["equity"] is None
            assert _flag(b, "VALUATION_UNAVAILABLE") and _flag(b, "PROPOSAL_WITHHELD")
            assert not _flag(b, "STAGE_FAILED") and not b["coverage"]["stage_errors"]
            assert b["paper"]["lane"] == "daily-lane/2"                # the separate paper book keeps running
        assert calls == []


def test_definition_proposal_itself_refuses_an_unmarked_held_security(tmp_path, monkeypatch):
    """Defence in depth: if the caller ever reached ``definition_proposal`` with a held security that has no close, it fails
    loudly (a guarded stage failure), it never values the book at zero."""
    settings, cal = _lane2_home(tmp_path, monkeypatch)
    from egxlab.ledger.book import BookState
    with Store.open(settings.db_path) as s:
        _run(s, settings, as_of=cal[-4])
        from egxlab.research import registry as REG
        approval = REG.active_approval(s)
        book = BookState()
        book.shares[UNPRICED] = D(100)
        paper = {"decision_today": True, "last_decision": cal[-4].isoformat()}
        with pytest.raises(ValueError, match="no close known for held DEMO-NOPX"):
            pipeline.definition_proposal(s, approval, paper, book, cal, cal[-1], datetime.now(timezone.utc), C.Origin.DEMO,
                                         None, pipeline.rulebook_for(s, "demo"), lambda sec: None, "p", [])


# ------------------------------------------------------------------------------------------ rendering
def test_unavailable_valuation_renders_as_unavailable_not_zero(demo):
    s, st = demo
    _hold(s, st)
    b = _run(s, st).report.body
    md_text, html_text = to_markdown(b), to_html(b)
    for text in (md_text, html_text):
        assert "VALUATION_UNAVAILABLE" in text
        assert "equity: unavailable" in text and "Holdings value" in text
    assert "equity: 0" not in md_text and "equity: —" not in md_text
    assert "Holdings value (last available closes): unavailable" in md_text


# ------------------------------------------------------------------------------------------ failure / interruption
def test_an_unexpected_exception_marks_the_run_failed_and_is_retryable(demo, monkeypatch):
    s, st = demo
    real = pipeline.assess_security

    def boom(**kw):
        raise RuntimeError("injected failure")

    monkeypatch.setattr(pipeline, "assess_security", boom)
    with pytest.raises(RuntimeError, match="injected failure"):
        _run(s, st)
    [run] = s.conn.execute("SELECT run_id, status, detail, finished_at FROM runs").fetchall()
    assert run["status"] == "FAILED" and run["finished_at"]
    detail = json.loads(run["detail"])
    assert detail["error"] == "RuntimeError: injected failure"
    assert (st.home / "logs" / f"{run['run_id']}.log").read_text(encoding="utf-8").count("injected failure") >= 1
    assert s.conn.execute("SELECT COUNT(*) FROM docs WHERE kind='DailyReport'").fetchone()[0] == 0
    monkeypatch.setattr(pipeline, "assess_security", real)
    r = _run(s, st)                                           # a FAILED run is restartable; its own finish sets the status
    assert r.status == "COMPLETE" and r.report.run_id == run["run_id"]
    assert [x["status"] for x in s.conn.execute("SELECT status FROM runs")] == ["COMPLETE"]
    assert s.conn.execute("SELECT COUNT(*) FROM docs WHERE kind='DailyReport'").fetchone()[0] == 1
    assert pipeline.verify_report(s, r.report.report_id, r.paths["json"]) == []


def test_a_failed_retry_never_relabels_a_run_whose_report_is_stored(demo, monkeypatch):
    """Lead review: a same-run retry after a PARTIAL report that fails (e.g. the pre-existing report-id conflict) must not
    turn the stored report's run into FAILED; the failure goes to the run's log only."""
    s, st = demo
    _hold(s, st)                                              # a held security with no price: the report is PARTIAL
    first = _run(s, st)
    assert first.status == "PARTIAL"
    before = dict(s.conn.execute("SELECT status, detail FROM runs").fetchone())

    def boom(**kw):
        raise RuntimeError("retry failure")

    monkeypatch.setattr(pipeline, "assess_security", boom)
    with pytest.raises(RuntimeError, match="retry failure"):
        _run(s, st)
    after = dict(s.conn.execute("SELECT status, detail FROM runs").fetchone())
    assert after == before
    assert "retry failure" in (st.home / "logs" / f"{first.report.run_id}.log").read_text(encoding="utf-8")
    assert s.conn.execute("SELECT COUNT(*) FROM docs WHERE kind='DailyReport'").fetchone()[0] == 1


def test_a_keyboard_interrupt_leaves_the_run_started_and_the_same_run_completes(demo, monkeypatch):
    s, st = demo
    real = pipeline.assess_security
    n = {"c": 0}

    def interrupt(**kw):
        n["c"] += 1
        if n["c"] == 3:
            raise KeyboardInterrupt("power cut")
        return real(**kw)

    monkeypatch.setattr(pipeline, "assess_security", interrupt)
    with pytest.raises(KeyboardInterrupt):
        _run(s, st)
    [run] = s.conn.execute("SELECT run_id, status, started_at FROM runs").fetchall()
    assert run["status"] == "STARTED"                          # an interrupt is not a recorded failure
    monkeypatch.setattr(pipeline, "assess_security", real)
    r = _run(s, st)
    assert r.status == "COMPLETE" and r.report.run_id == run["run_id"]
    assert r.report.issued_at.isoformat() == run["started_at"]
    assert s.conn.execute("SELECT COUNT(*) FROM docs WHERE kind='DailyReport'").fetchone()[0] == 1


def test_system_exit_is_not_recorded_as_a_failure(demo, monkeypatch):
    s, st = demo

    def exit_(**kw):
        raise SystemExit(3)

    monkeypatch.setattr(pipeline, "assess_security", exit_)
    with pytest.raises(SystemExit):
        _run(s, st)
    assert [x["status"] for x in s.conn.execute("SELECT status FROM runs")] == ["STARTED"]


# ------------------------------------------------------------------------------------------ scheduled command
def _args(st):
    return argparse.Namespace(config=None, mode=st.mode, home=str(st.home), profile=None)


def test_scheduled_command_takes_backup_and_checkpoint_on_a_partial_report(tmp_path, capsys):
    from egxlab import cli
    st = _settings(tmp_path)
    s = Store.open(st.db_path)
    build_demo(s, sessions=200)
    pipeline.seed_demo_ledger(s)
    _hold(s, st)
    s.close()
    cli.cmd_scheduled(_args(st))                              # raised BookError before the fix
    out = json.loads(capsys.readouterr().out)
    assert out["status"] == "PARTIAL" and out["checkpoint_problems"] == []
    assert (st.home / "checkpoints.jsonl").exists() and list(st.backups_dir.iterdir())


def test_scheduled_command_exits_nonzero_on_a_genuine_failure_and_takes_no_backup(tmp_path, monkeypatch, capsys):
    from egxlab import cli
    st = _settings(tmp_path)
    s = Store.open(st.db_path)
    build_demo(s, sessions=200)
    pipeline.seed_demo_ledger(s)
    s.close()

    def boom(**kw):
        raise RuntimeError("injected failure")

    monkeypatch.setattr(pipeline, "assess_security", boom)
    with pytest.raises(SystemExit) as e:
        cli.cmd_scheduled(_args(st))
    assert e.value.code not in (0, None) and "injected failure" in str(e.value.code) and "FAILED" in str(e.value.code)
    assert not (st.home / "checkpoints.jsonl").exists()
    assert not st.backups_dir.exists() or not list(st.backups_dir.iterdir())
    with Store.open(st.db_path) as s2:
        assert [x["status"] for x in s2.conn.execute("SELECT status FROM runs")] == ["FAILED"]
