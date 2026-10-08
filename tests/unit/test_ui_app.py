"""Run the Streamlit app headlessly (streamlit.testing.v1.AppTest) against a small, isolated demo store."""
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
PAGES = ["Overview", "Stock details", "Portfolio", "Research", "Data & system"]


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


def _app(monkeypatch, home, mode="demo", **query) -> AppTest:
    monkeypatch.setattr(sys, "argv", ["app.py", "--mode", mode, "--home", str(home)])
    at = AppTest.from_file(APP, default_timeout=120)
    for k, v in query.items():
        at.query_params[k] = v
    return at.run()


def _text(at: AppTest) -> str:
    parts = [m.value for m in at.markdown] + [c.value for c in at.caption] + [t.value for t in at.title]
    parts += [x.value for kind in (at.info, at.warning, at.error, at.success) for x in kind]
    return " ".join(str(p) for p in parts)


def _latest_cards(home) -> list[dict]:
    from egxlab.ui import helpers as H

    s = Store.open_readonly(load_settings(None, home=home, mode="demo").db_path)
    try:
        return H.list_reports(s)[0].body["cards"]
    finally:
        s.close()


def test_overview_shows_demo_banner_data_status_and_opportunities(monkeypatch, demo_home):
    at = _app(monkeypatch, demo_home)
    assert not at.exception and not at.error
    text = _text(at)
    assert "DEMO DATA" in text and "Nothing here is evidence" in text and "'available'" in text
    assert [m.label for m in at.metric][:4] == ["Securities followed", "Current price", "Old or missing price", "No recommendation"]
    assert any(b.label == "Details" for b in at.button)
    assert "never places orders" in text


@pytest.mark.parametrize("page", PAGES)
def test_every_page_renders_without_errors_and_keeps_the_banner(monkeypatch, demo_home, page):
    at = _app(monkeypatch, demo_home)
    at.sidebar.radio[0].set_value(page).run()
    assert not at.exception and not at.error, [e.value for e in at.error]
    assert at.title[0].value == page and "DEMO DATA" in _text(at)


def test_abstained_security_shows_unavailable_and_nothing_invented(monkeypatch, demo_home):
    card = next(c for c in _latest_cards(demo_home) if c["action"] == "ABSTAIN")
    at = _app(monkeypatch, demo_home, page="stock", stock=card["security_id"])
    assert not at.exception and not at.error
    text = _text(at)
    assert at.title[0].value == "Stock details" and "Recommendation: No recommendation" in text
    assert "No forecast is available for this security" in text and "Middle estimate in" not in text


def test_forecast_text_shows_only_supported_ranges(monkeypatch, demo_home):
    card = next(c for c in _latest_cards(demo_home) if c.get("forecasts"))
    at = _app(monkeypatch, demo_home, page="stock", stock=card["security_id"])
    text = _text(at)
    assert "Middle estimate in" in text and "not limits or guarantees" in text
    # model-estimated intervals with nominal coverage, never a claim about a measured record (audit F7)
    assert "Central 90% interval (model-estimated)" in text and "not a measured record" in text
    assert "9 in 10" not in text and "past outcomes" not in text
    hz = at.get("segmented_control")[0]
    assert hz.value == 20                                                  # the report's primary horizon
    hz.set_value(60).run()
    if card["forecasts"]["60"]["quantiles"].get("q05") is None:            # quartile-only horizon: no wide range is shown
        assert "A central 90% interval is not shown for this horizon" in _text(at)


def test_overview_details_button_opens_that_security(monkeypatch, demo_home):
    at = _app(monkeypatch, demo_home)
    btn = next(b for b in at.button if b.label == "Details")
    key = btn.key
    btn.click().run()
    assert not at.exception and at.title[0].value == "Stock details"
    sid = at.selectbox(key="stock_sec").value
    assert sid and sid in key


def test_search_narrows_the_security_table(monkeypatch, demo_home):
    cards = _latest_cards(demo_home)
    at = _app(monkeypatch, demo_home, page="stock")
    assert len(at.dataframe[0].value) == len(cards)
    at.text_input(key="browse_q").set_value(cards[0]["ticker"]).run()
    rows = at.dataframe[0].value
    assert 1 <= len(rows) < len(cards) and cards[0]["ticker"] in set(rows["Ticker"])


def test_a_failing_page_is_contained_with_a_plain_message(monkeypatch, demo_home):
    from egxlab.ui.views import system

    def boom(ctx):
        raise RuntimeError("synthetic failure")
    monkeypatch.setattr(system, "render", boom)
    at = _app(monkeypatch, demo_home, page="system")
    assert not at.exception and at.error
    assert "could not be shown" in at.error[0].value and "check the Portfolio history" in at.error[0].value


def test_real_mode_without_database_shows_real_banner_and_error(monkeypatch, tmp_path):
    at = _app(monkeypatch, tmp_path / "empty", mode="real")
    assert not at.exception and "REAL MODE" in _text(at) and at.error


def test_recording_a_trade_rejects_bad_input_then_records_exactly_once(monkeypatch, demo_home):
    db = load_settings(None, home=demo_home, mode="demo").db_path
    with Store.open(db) as s:
        before = len(events(s, C.Lane.ACTUAL, "main"))
    at = _app(monkeypatch, demo_home, page="portfolio")
    assert "Recording is not ordering" in _text(at)
    next(t for t in at.text_input if t.label.startswith("Quantity")).set_value("abc")
    next(t for t in at.text_input if t.label.startswith("Price per share")).set_value("5")
    next(b for b in at.button if b.label == "Record this trade").click().run()
    assert at.error and "not a number" in at.error[0].value
    with Store.open(db) as s:
        assert len(events(s, C.Lane.ACTUAL, "main")) == before
    next(t for t in at.text_input if t.label.startswith("Quantity")).set_value("10")
    next(t for t in at.text_input if t.label.startswith("Price per share")).set_value("5.25")
    next(b for b in at.button if b.label == "Record this trade").click().run()
    assert not at.exception and at.success and at.success[0].value.startswith("Recorded")
    with Store.open(db) as s:
        assert len(events(s, C.Lane.ACTUAL, "main")) == before + 1


def test_research_page_explains_failed_checks_and_refuses_approval(monkeypatch, tmp_path):
    from datetime import datetime, timezone

    from egxlab.research import registry

    st = load_settings(None, home=tmp_path, mode="demo")
    with Store.open(st.db_path) as s:
        h = C.Hypothesis(hypothesis_id="h1", family="fam", title="Test idea", sources=[], rationale="r", universe="u", inputs=[], formula={},
                         horizon_sessions=20, rebalance="m", entry_exit="e", costs="c", constraints="k", benchmark="b",
                         failure_conditions="f", trial_budget=5, created_at=datetime(2025, 1, 1, tzinfo=timezone.utc), created_by="owner")
        registry.register_hypothesis(s, h)
        pkt = registry.build_packet(s, hypothesis=h, strategy_version="v1", strategy_spec={}, gate_spec=registry.GateSpec(gate_spec_id="g"),
                                    metrics={}, holdout_accesses=[], input_hashes={}, origin=C.Origin.FIXTURE)
    at = _app(monkeypatch, tmp_path, page="research")
    assert not at.exception
    text = _text(at)
    assert "Did not pass" in text and "Test idea" in text and "Built on demo data" in text
    next(t for t in at.text_input if t.label == "Owner name").set_value("Owner")
    next(t for t in at.text_area if t.label.startswith("Explicit")).set_value("I approve this strategy")
    next(c for c in at.checkbox if c.label.startswith("I explicitly")).check()
    next(b for b in at.button if b.label == "Approve").click().run()
    assert at.error and "gates failed" in at.error[0].value
    with Store.open(st.db_path) as s:
        assert not s.query(registry.ApprovalRecord)
    assert pkt.packet_id
