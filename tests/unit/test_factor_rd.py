"""T-148 B16: grammar guard, deterministic proposer, isolated worker, full trial logging, single OOS look."""
import json

import numpy as np
import pandas as pd
import pytest

from egxlab.research import factor_rd as R
from egxlab.research import factor_rd_worker as G


@pytest.mark.parametrize("bad", [
    "ret_1_0.__class__", "__import__('os')", "open('x')", "eval('1')", "ret_1_0 ** 2", "ret_1_0 + 1e9", "ret_1_0 + 7",
    "(lambda: 1)()", "foo + 1", "__builtins__", "rank(ret_1_0, 2)", "rank(x=ret_1_0)", "lag_5(ret_1_0)", "ret_1_0[0]",
    "import os", "1 + 2", "ret_1_0 if size else size", "True + ret_1_0", "'a' + ret_1_0", "rank(" * 40 + "ret_1_0" + ")" * 40,
    "ret_1_0 + " * 60 + "size", "abs(" * 10 + "size" + ")" * 10, "",
])
def test_grammar_rejects_escapes_and_out_of_grammar(bad):
    with pytest.raises(G.GrammarError):
        G.parse(bad)


@pytest.mark.parametrize("ok", ["ret_1_0", "rank(ret_12_1) - rank(rvol_252d)", "-zscore(size) / 2", "ts_std_6(lag_3(be_me)) * 0.5",
                                "log1p(abs(ami_252d)) + sign(at_gr1)"])
def test_grammar_accepts_valid(ok):
    G.parse(ok)


def test_proposer_is_deterministic_distinct_and_valid():
    a, b = R.propose(40, seed=7), R.propose(40, seed=7)
    assert a == b and len(set(a)) == 40 and a != R.propose(40, seed=8)
    for t in a:
        G.parse(t)


def make_panel(n_months=30, n_stocks=60, seed=0):
    rng = np.random.default_rng(seed)
    d = pd.date_range("2022-01-31", periods=n_months, freq="ME")
    df = pd.DataFrame([(i, t) for t in d for i in range(n_stocks)], columns=["isin", "trade_date"])
    for c in G.COLUMNS:
        df[c] = rng.normal(size=len(df))
    df["fwd"] = 0.05 * df["ret_1_0"] + rng.normal(0, 0.1, len(df))  # planted signal: ret_1_0 predicts next month
    df["isin"] = "S" + df["isin"].astype(str)
    return df


def test_loop_logs_every_trial_and_looks_oos_once_per_is_pass(tmp_path):
    panel = make_panel()
    props = ["ret_1_0", "size", "rank(ret_1_0) - rank(size)", "ret_1_0 + 7", "__import__('os')", "ret_1_0 ret_1_0"]
    rep = R.run_loop(panel, tmp_path / "rd", proposals=props)
    rows = [json.loads(x) for x in (tmp_path / "rd" / "trials.jsonl").read_text().splitlines()]
    assert len(rows) == len(props) == rep["proposals"] and all(r["hash"] for r in rows)
    assert [r["status"] for r in rows if r["expr"] in ("ret_1_0 + 7", "__import__('os')")] == ["rejected_grammar"] * 2
    passed = [r for r in rows if r["oos"] is not None or r["status"] in ("accepted", "rejected_oos")]
    assert rep["oos_evaluations"] == len(passed) >= 1 and rows[0]["status"] == "accepted" and rows[0]["oos"]["mean_rank_ic"] > 0
    assert rep["accepted"][0]["expr"] == "ret_1_0" and rep["n_trials_total"] == len(props)
    R.run_loop(panel, tmp_path / "rd", proposals=["size"])  # a later run appends; the DSR trial count keeps growing
    assert len((tmp_path / "rd" / "trials.jsonl").read_text().splitlines()) == len(props) + 1


def test_worker_timeout_is_a_logged_result_not_a_crash(tmp_path):
    p = tmp_path / "p.parquet"
    make_panel().to_parquet(p)
    r = R.run_worker(p, "ret_1_0", ["2022-06-30"], timeout_s=0.01)
    assert r["ok"] is False and "timeout" in r["error"]
