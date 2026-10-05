"""Run the Streamlit app headlessly (streamlit.testing.v1.AppTest) against a small demo store."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

pytest.importorskip("streamlit.testing.v1")
from streamlit.testing.v1 import AppTest  # noqa: E402

from egxlab import contracts as C  # noqa: E402
from egxlab.config import load_settings  # noqa: E402
from egxlab.db.store import Store  # noqa: E402
from egxlab.ledger.writer import events  # noqa: E402
from egxlab.ops import demo  # noqa: E402

APP = str(Path(__file__).resolve().parents[2] / "src" / "egxlab" / "ui" / "app.py")


@pytest.fixture(scope="module")
def demo_home(tmp_path_factory):
    home = tmp_path_factory.mktemp("uihome")
    st = load_settings(None, home=home, mode="demo")
    s = demo.build(st)
    try:
        demo.replay(s, st, 3)
    finally:
        s.close()
    return home


def _run(monkeypatch, home, mode="demo") -> AppTest:
    monkeypatch.setattr(sys, "argv", ["app.py", "--mode", mode, "--home", str(home)])
    return AppTest.from_file(APP, default_timeout=90).run()


def _text(at: AppTest) -> str:
    return " ".join(m.value for m in at.markdown)


def test_report_page_renders_banner_and_table(monkeypatch, demo_home):
    at = _run(monkeypatch, demo_home)
    assert not at.exception
    assert "DEMO MODE" in _text(at) and "'available'" in _text(at)
    tables = [d.value for d in at.dataframe]
    assert tables and "Action" in tables[0].columns and "Last price (session)" in tables[0].columns
    assert len(tables[0]) == 8                      # all cards of the report
    assert [m.label for m in at.metric][:3] == ["Universe", "Fresh", "Stale"]
    assert any("STALE" in v for v in tables[0]["Last price (session)"])


@pytest.mark.parametrize("page", ["Data coverage", "Portfolio & ledger", "Research", "Operations"])
def test_other_pages_render_without_exceptions(monkeypatch, demo_home, page):
    at = _run(monkeypatch, demo_home)
    at.sidebar.radio[0].set_value(page).run()
    assert not at.exception
    assert "DEMO MODE" in _text(at)                 # banner persists on every page


def test_real_mode_without_database_shows_real_banner_and_error(monkeypatch, tmp_path):
    at = _run(monkeypatch, tmp_path / "empty", mode="real")
    assert not at.exception and "REAL MODE" in _text(at) and at.error


def test_fill_form_records_one_event_and_rejects_bad_input(monkeypatch, demo_home):
    db = load_settings(None, home=demo_home, mode="demo").db_path
    with Store.open(db) as s:
        before = len(events(s, C.Lane.ACTUAL, "main"))
    at = _run(monkeypatch, demo_home)
    at.sidebar.radio[0].set_value("Portfolio & ledger").run()
    qty = next(t for t in at.text_input if t.label.startswith("Quantity"))
    px = next(t for t in at.text_input if t.label.startswith("Price"))
    qty.set_value("abc"); px.set_value("5")
    next(b for b in at.button if b.label == "Record fill").click().run()
    assert at.error and "not a number" in at.error[0].value
    with Store.open(db) as s:
        assert len(events(s, C.Lane.ACTUAL, "main")) == before
    qty = next(t for t in at.text_input if t.label.startswith("Quantity"))
    px = next(t for t in at.text_input if t.label.startswith("Price"))
    qty.set_value("10"); px.set_value("5.25")
    next(b for b in at.button if b.label == "Record fill").click().run()
    assert not at.exception and at.success and at.success[0].value.startswith("Recorded")
    with Store.open(db) as s:
        assert len(events(s, C.Lane.ACTUAL, "main")) == before + 1


def test_research_page_shows_packet_and_refuses_failed_gates(monkeypatch, tmp_path):
    from datetime import datetime, timezone

    from egxlab.research import registry

    st = load_settings(None, home=tmp_path, mode="demo")
    with Store.open(st.db_path) as s:
        h = C.Hypothesis(hypothesis_id="h1", family="fam", title="t", sources=[], rationale="r", universe="u", inputs=[], formula={},
                         horizon_sessions=20, rebalance="m", entry_exit="e", costs="c", constraints="k", benchmark="b",
                         failure_conditions="f", trial_budget=5, created_at=datetime(2025, 1, 1, tzinfo=timezone.utc), created_by="owner")
        registry.register_hypothesis(s, h)
        pkt = registry.build_packet(s, hypothesis=h, strategy_version="v1", strategy_spec={}, gate_spec=registry.GateSpec(gate_spec_id="g"),
                                    metrics={}, holdout_accesses=[], input_hashes={}, origin=C.Origin.FIXTURE)
    at = _run(monkeypatch, tmp_path)
    assert not at.exception
    at.sidebar.radio[0].set_value("Research").run()
    assert not at.exception and any("FAILED" in e.label for e in at.expander)
    next(t for t in at.text_input if t.label == "Owner name").set_value("Owner")
    next(t for t in at.text_area if t.label.startswith("Explicit")).set_value("I approve this strategy")
    next(c for c in at.checkbox if c.label.startswith("I explicitly")).check()
    next(b for b in at.button if b.label == "Approve").click().run()
    assert at.error and "gates failed" in at.error[0].value
    with Store.open(st.db_path) as s:
        assert not s.query(registry.ApprovalRecord)
    assert pkt.packet_id
