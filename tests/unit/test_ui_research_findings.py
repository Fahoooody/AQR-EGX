"""The Research page's "Research findings" section, run headlessly (streamlit.testing.v1.AppTest) against a small demo store that
holds a real exploratory campaign (fixture researcher and critic, so no network and nothing billed)."""
from __future__ import annotations

import re
import sqlite3
import sys
from pathlib import Path

import pytest

pytest.importorskip("streamlit.testing.v1")
from streamlit.testing.v1 import AppTest  # noqa: E402

from egxlab.agents.research_fixtures import FixtureResearchProvider  # noqa: E402
from egxlab.config import load_settings  # noqa: E402
from egxlab.db.store import Store  # noqa: E402
from egxlab.ops import demo  # noqa: E402
from egxlab.research import findings, loop  # noqa: E402
from egxlab.ui.views import research as view  # noqa: E402

APP = str(Path(__file__).resolve().parents[2] / "src" / "egxlab" / "ui" / "app.py")
EXISTING_SECTIONS = ["Strategies being tested", "Results", "Approvals"]


@pytest.fixture(scope="module")
def findings_home(tmp_path_factory):
    """A demo home holding one campaign that ran two iterations with the fixture researcher and critic."""
    home = tmp_path_factory.mktemp("findings_home")
    st = load_settings(None, home=home, mode="demo")
    s = demo.build(st)
    try:
        demo.replay(s, st, 3)
        camp = loop.demo_campaign(s, final_sessions=40)
        fx = FixtureResearchProvider()
        loop.run_campaign(s, camp.campaign_id, iterations=2, researcher=fx, critic=fx, code_revision="test")
    finally:
        s.close()
    return home


@pytest.fixture(scope="module")
def summary(findings_home) -> dict:
    s = Store.open_readonly(load_settings(None, home=findings_home, mode="demo").db_path)
    try:
        out = findings.all_summaries(s)
    finally:
        s.close()
    assert len(out) == 1 and len(out[0]["experiments"]) == 2, "the fixture campaign should hold two experiments"
    return out[0]


def _app(monkeypatch, home, page="Research") -> AppTest:
    monkeypatch.setattr(sys, "argv", ["app.py", "--mode", "demo", "--home", str(home)])
    at = AppTest.from_file(APP, default_timeout=120).run()
    at.sidebar.radio[0].set_value(page).run()
    return at


def _text(at: AppTest) -> str:
    parts = [m.value for m in at.markdown] + [c.value for c in at.caption] + [t.value for t in at.title]
    parts += [x.value for kind in (at.info, at.warning, at.error, at.success) for x in kind]
    return " ".join(str(p) for p in parts)


def _subheaders(at: AppTest) -> list[str]:
    return [s.value for s in at.subheader]


def _copy_home(src_home: Path, dst_home: Path) -> Path:
    """Copy the demo database through the SQLite backup API (which also carries anything still in the write-ahead log)."""
    src = load_settings(None, home=src_home, mode="demo").db_path
    dst_home.mkdir(parents=True)
    dst = load_settings(None, home=dst_home, mode="demo").db_path
    a, b = sqlite3.connect(src), sqlite3.connect(dst)
    try:
        a.backup(b)
    finally:
        a.close()
        b.close()
    return dst_home


def test_findings_section_shows_the_campaign_its_experiments_and_the_hypothesis_split(monkeypatch, findings_home, summary):
    at = _app(monkeypatch, findings_home)
    assert not at.exception and not at.error, [e.value for e in at.error]
    subs = _subheaders(at)
    assert subs.index("Research findings") < subs.index("Strategies being tested")
    assert [s for s in EXISTING_SECTIONS if s not in subs] == []
    text = _text(at)
    assert "not established trading knowledge" in text and "stays a hypothesis" in text
    assert "Demo data: not evidence" in text
    status = summary["final"]["status"]
    assert ("Final test period still unseen" if status == "UNTOUCHED" else "Final test must use new sessions") in text
    assert summary["final"]["confirmation"] in text.replace("\\", "")
    budget = {m.label: m.value for m in at.metric}
    for label in ("Proposals", "Trial attempts", "Model calls", "Runtime (s)"):
        assert re.fullmatch(r"[\d,]+ of [\d,]+", budget[label]), (label, budget.get(label))
    assert summary["last_stop"] in text.replace("\\", "")
    for e in summary["experiments"]:
        assert f"{e['iteration']}. {e['title']}" in text and e["outcome_text"] in text
    assert "What was measured" in text and "Still a hypothesis" in text and "Software measurements" in text
    assert any(x.label == "Exact supporting records" for x in at.expander)
    assert any(x.label.startswith("Runs so far") for x in at.expander)


def test_the_page_stays_read_only(monkeypatch, findings_home):
    at = _app(monkeypatch, findings_home)
    assert not at.button and not at.checkbox and not at.text_input and not at.text_area       # no approval form without a result


def test_measured_numbers_come_from_the_record_and_missing_ones_say_not_available(monkeypatch, findings_home, summary):
    at = _app(monkeypatch, findings_home)
    table = next(m.value for m in at.markdown if m.value.startswith("| Measure | Result |"))
    rows = dict(tuple(c.strip() for c in line.strip("|").split("|")) for line in table.splitlines()[2:])
    first = next(e for e in summary["experiments"] if e["metrics"])
    mean = first["metrics"].get("net_mean")
    got = rows["Average return per session (after fees)"]
    assert got == (view.NOT_AVAILABLE if mean is None else view._metric_text("net_mean", mean))
    assert got.endswith("%") or got == view.NOT_AVAILABLE
    assert not rows["Out-of-sample sessions"].endswith("%")


@pytest.mark.parametrize("key,value,shown", [
    ("net_mean", 0.01, "1%"), ("net_mean_ci_low", -0.0005, "-0.05%"), ("net_mean_2x_cost", 0.0, "0%"), ("max_drawdown", 0.25, "25%"),
    ("oos_sessions", 120.0, "120"), ("dsr", 0.8765, "0.8765"), ("n_trials_search", 12, "12"),
    ("net_mean", None, "Not available"), ("dsr", None, "Not available"), ("max_drawdown", float("nan"), "Not available"),
])
def test_metric_formatting(key, value, shown):
    assert view._metric_text(key, value) == shown


@pytest.mark.parametrize("code,tone", [
    ("PASSED_CHECKS", "good"), ("FAILED_CHECKS", "critical"), ("TECHNICAL_ERROR", "serious"),
    ("BLOCKED_UNSUPPORTED", "warning"), ("BLOCKED_DATA_UNAVAILABLE", "warning"), ("DUPLICATE", "warning"),
    ("NOT_RUN_BUDGET", "warning"), ("REJECTED_INVALID", "warning"), ("NO_PROPOSAL", "neutral"), ("PROPOSER_UNAVAILABLE", "neutral"),
])
def test_outcome_tones(code, tone):
    assert view._outcome_tone(code) == tone


def test_raw_hashes_stay_inside_the_records_expander(monkeypatch, findings_home, summary):
    at = _app(monkeypatch, findings_home)
    text = _text(at)
    blob = " ".join(j.value for j in at.json)
    for e in summary["experiments"]:
        rec = e["records"]
        for secret in (rec["digest"], rec["memory_id"], rec["proposal_id"], rec["prev_hash"], *rec["trial_ids"]):
            assert secret and secret not in text, f"{secret} is shown outside the expander"
            assert secret in blob, f"{secret} is missing from the exact supporting records"
    assert len(at.json) == len(summary["experiments"])


def test_no_campaign_shows_the_empty_state_and_the_existing_sections(monkeypatch, tmp_path):
    st = load_settings(None, home=tmp_path, mode="demo")
    with Store.open(st.db_path):
        pass
    at = _app(monkeypatch, tmp_path)
    assert not at.exception and not at.error
    subs = _subheaders(at)
    assert subs.index("Research findings") < subs.index("Strategies being tested")
    assert [s for s in EXISTING_SECTIONS if s not in subs] == []
    text = _text(at)
    assert "No research campaigns yet" in text and "egxlab explore demo" in text and "not established trading knowledge" in text
    assert "Demo data: not evidence" not in text and not at.json


def test_several_campaigns_offer_a_picker_and_a_campaign_without_experiments_is_explained(monkeypatch, findings_home, summary, tmp_path):
    home = _copy_home(findings_home, tmp_path / "two")
    with Store.open(load_settings(None, home=home, mode="demo").db_path) as s:
        newer = loop.demo_campaign(s, title="DEMO second exploration", final_sessions=40)
    at = _app(monkeypatch, home)
    assert not at.exception and not at.error
    picker = at.selectbox(key="findings_campaign")
    assert picker.value == newer.campaign_id and len(picker.options) == 2                   # newest first
    text = _text(at)
    assert "DEMO second exploration" in text and "No experiment has been recorded for this campaign yet" in text
    assert "Not run yet" in text and not at.json
    picker.select(summary["campaign_id"]).run()
    assert not at.exception and not at.error
    text = _text(at)
    for e in summary["experiments"]:
        assert f"{e['iteration']}. {e['title']}" in text
    assert "No experiment has been recorded" not in text and len(at.json) == len(summary["experiments"])


def test_tampered_research_memory_shows_an_integrity_error(monkeypatch, findings_home, tmp_path):
    home = _copy_home(findings_home, tmp_path / "tampered")
    conn = sqlite3.connect(load_settings(None, home=home, mode="demo").db_path)
    try:
        conn.execute("DROP TRIGGER docs_no_update")
        rows = conn.execute("SELECT id, payload FROM docs WHERE kind='ResearchMemoryEntry' ORDER BY id").fetchall()
        mid, payload = next((i, p) for i, p in rows if "Out-of-sample mean" in p)
        conn.execute("UPDATE docs SET payload=replace(payload, 'Out-of-sample mean', 'Out-of-sample best') WHERE kind='ResearchMemoryEntry' "
                     "AND id=?", (mid,))
        conn.commit()
        assert conn.execute("SELECT payload FROM docs WHERE kind='ResearchMemoryEntry' AND id=?", (mid,)).fetchone()[0] != payload
    finally:
        conn.close()
    at = _app(monkeypatch, home)
    assert not at.exception
    assert at.error and "integrity check" in at.error[0].value and "Do not rely on them" in at.error[0].value
    assert mid in at.error[0].value.replace("\\", "")                                     # the exact failure is listed
    assert [s for s in EXISTING_SECTIONS if s not in _subheaders(at)] == []               # the rest of the page still renders
    clean = _app(monkeypatch, findings_home)
    assert not clean.error
