"""`egxlab explore` end to end on a small DEMO home (fixture researcher, checklist critic): software behaviour only."""
from __future__ import annotations

import json

import pytest

from egxlab import cli
from egxlab.config import load_settings
from egxlab.db.store import Store
from egxlab.ingest.demo import build_demo


@pytest.fixture(scope="module")
def home(tmp_path_factory):
    h = tmp_path_factory.mktemp("explore_cli")
    with Store.open(load_settings(None, home=h, mode="demo").db_path) as s:
        build_demo(s, sessions=220)
    return h


def _cli(capsys, home, *args) -> str:
    cli.main(["--mode", "demo", "--home", str(home), "explore", *args])
    return capsys.readouterr().out


def test_explore_create_run_status_memory_select_correct_verify(capsys, home):
    out = json.loads(_cli(capsys, home, "create", "--title", "CLI campaign", "--final-sessions", "30",
                          "--base-config", json.dumps({"n_folds": 3, "min_train": 40, "n_boot": 150}),
                          "--max-trials", "12", "--iterations-per-run", "2",
                          "--source", "jt|Jegadeesh and Titman (1993)|literature pointer, not verified"))
    cid = out["campaign_id"]
    assert out["origin"] == "DEMO" and out["budgets"]["iterations_per_run"] == 2 and out["budgets"]["max_trials"] == 12
    rep = json.loads(_cli(capsys, home, "run", "--campaign", cid))                # 2 iterations: the frozen default
    assert [i["iteration"] for i in rep["iterations"]] == [1, 2] and rep["usage"]["trials"] == 6
    status = json.loads(_cli(capsys, home, "status", "--campaign", cid))[0]
    assert status["budgets"]["trial attempts"] == [6, 12] and status["experiments"][1]["builds_on"] == 1
    lines = _cli(capsys, home, "memory", "--campaign", cid).splitlines()
    mid = lines[0].split()[2]
    assert len(lines) == 2 and mid.startswith("mem_")
    assert "daily lane unchanged" in _cli(capsys, home, "select", "--campaign", cid, "--memory-id", mid, "--by", "Owner",
                                          "--reason", "return to the baseline")
    assert "version 2" in _cli(capsys, home, "correct", "--memory-id", mid, "--by", "Owner", "--reason", "wording",
                               "--concern", "Reworded concern.")
    ver = json.loads(_cli(capsys, home, "verify"))
    assert ver["problems"] == [] and ver["memory_head"]["memory_seq"] == 3


def test_explore_refuses_a_real_campaign_without_real_bars_and_unknown_campaigns(capsys, home):
    with pytest.raises(ValueError, match="no REAL price bars"):
        cli.main(["--mode", "real", "--home", str(home), "explore", "create", "--title", "real", "--final-sessions", "10"])
    with pytest.raises(SystemExit, match="unknown campaign"):
        cli.main(["--mode", "demo", "--home", str(home), "explore", "run", "--campaign", "cmp_missing"])
