"""Paper compiler: tree, refusals, booktabs tables, manifest hashes, results.json == section outputs. Render is mocked."""
import hashlib
import json
import shutil

import numpy as np
import pandas as pd
import pytest

from egxlab.research import paper_build as PB

SHA = "ab" * 32
STAT = {"mean": 0.01, "t_nw": 2.5, "t_ewc": 2.1}
SORT = {**{q: STAT for q in ("Q1", "Q2", "Q3", "Q4", "Q5", "Q5-Q1")}, "months": 12}
FM = {"lambda": {"const": 0.01, "z_ret_1_0": -0.02}, "se": {"const": 0.01, "z_ret_1_0": 0.005},
      "t": {"const": 1.0, "z_ret_1_0": -4.1}, "p": {"const": 0.3, "z_ret_1_0": 0.001}, "avg_rsquared": 0.01, "n_periods": 20,
      "n_entities": 30, "nw_lags": "auto"}
CRASH_M = {"n_days": 100, "crash_days": 10, "base_rate": 0.1, "episodes": 4, "episodes_caught": 1, "recall": 0.25,
           "recall_wilson95": [0.05, 0.7], "alarm_days": 5, "false_alarm_days": 3, "false_alarm_rate": 0.03, "precision": 0.4,
           "median_lead_sessions": 9.0, "auc": 0.55, "brier": 0.1, "brier_baseline_unconditional": 0.09}
VAR = {"n_origins": 50, "ic": 0.031, "ic_t_nw": 2.0, "rank_ic": 0.02, "rank_ic_t_nw": 1.5, "ls_mean": 0.001,
       "ls_sharpe_per_origin": 0.2, "ls_sharpe_annualised": 0.7, "mse": 0.001, "dsr": 0.12}
HOR = {"variants": {"catboost_a": VAR, "zero": {**VAR, "ic": None, "ls_sharpe_annualised": None, "dsr": None}}, "pbo": 0.4,
       "pbo_variants": ["catboost_a"], "mcs_mse": {"included": ["catboost_a", "zero"], "n_origins": 50},
       "mcs_neg_rank_ic": {"included": ["catboost_a"], "n_origins": 50}, "spa_vs_zero_mse": {"lower": 0.3, "consistent": 0.7, "upper": 0.8}}


def _w(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj), encoding="utf-8")


def make_snapshot(home):
    snap = home / "derived" / "research_snapshot_20260101T000000Z"
    days = pd.bdate_range("2023-09-01", "2023-11-30")
    rng = np.random.default_rng(1)
    rows = [{"trade_date": d, "isin": f"S{i}", "tier_t": "C" if d < pd.Timestamp("2023-10-01") else "B", "flags": "NO_CPI,NO_FX" if i else "",
             "rf": 0.0004, "ret_nominal": r, "ret_real": r, "ret_usd": r, "ret_excess": r - 0.0004}
            for d in days for i, r in enumerate(rng.normal(0, 0.01, 4))]
    rows.append({**rows[0], "ret_nominal": 9.0, "ret_excess": 9.0})  # over the sanity cap: kept out of the proxy market
    snap.mkdir(parents=True)
    pd.DataFrame(rows).to_parquet(snap / "returns.parquet")
    pd.DataFrame({"x": [1]}).to_parquet(snap / "consensus.parquet")
    _w(snap / "manifest.json", {"snapshot_id": snap.name, "snapshot_sha256": SHA, "knowledge_ts": "2026-01-01T00:00:00+00:00",
                                "rule_version": "consensus/3", "row_counts": {"returns": len(rows)}, "code_git_commit": "c0ffee",
                                "input_batches": [{"file": "a", "sha256": "1"}], "excluded_batches": []})
    for t in PB.TIERS:
        f = snap / f"factors/tier_{t}_excess"
        _w(f / "coverage.json", {"rows": 100, "months": 12, "assets": 5, "tier_rows": {t: 100}, "characteristics": {}})
        _w(f / "fama_macbeth.json", {"ret_1_0": FM, "beta_dimson_252d": {**FM, "lambda": {"const": 0.0, "z_beta_dimson_252d": -0.02}, "se": {"const": 0.01, "z_beta_dimson_252d": 0.005}, "t": {"const": 1.0, "z_beta_dimson_252d": -4.1}, "p": {"const": 0.3, "z_beta_dimson_252d": 0.001}}, "size": {"status": "TOO_FEW_MONTHS", "months": 0},
                                     "beta_dimson_252d_shanken": {"lambda": {"beta_dimson_252d": -0.02}, "t_shanken": {"beta_dimson_252d": -3.9}}})
        _w(f / "sort_summary.json", {"ret_1_0": SORT, "size": {"status": "TOO_FEW_MONTHS", "months": 0}})
        _w(f / "manifest.json", {"input_snapshot_sha256": SHA, "label": "RESEARCH_ONLY"})
        d = pd.date_range("2023-01-31", periods=6, freq="ME")
        pd.DataFrame({"trade_date": d, **{q: 0.01 for q in ("Q1", "Q2", "Q3", "Q4", "Q5", "Q5-Q1")},
                      "characteristic": "ret_1_0"}).to_parquet(f / "sorts.parquet")
    per = {"drop_15pct": {"2008-01..2023-09": {"logistic": CRASH_M}, "2023-10..present": {"logistic": CRASH_M}}}
    _w(snap / "crash_warning/diagnostics.json", {
        "proxy": "LAKEHOUSE_EW_PROXY", "not_egx30": True, "note": "few episodes", "thresholds": per,
        "params": {"max_abs_ret": 0.5, "horizon": 60, "drops": [0.15], "periods": [["2008-01..2023-09", "a", "b"], ["2023-10..present", "c", "d"]]}})
    _w(snap / "crash_warning/manifest.json", {})
    pd.DataFrame({"proxy_index": np.linspace(1, 2, 5), "score_15": 0.3, "alarm_15": [0, 0, 1, 0, 0]},
                 index=pd.Index(pd.bdate_range("2023-01-02", periods=5), name="trade_date")).to_parquet(snap / "crash_warning/signals.parquet")
    lab = snap / "model_lab" / "20260101T010000Z"
    _w(lab / "summary.json", {"label": "RESEARCH_ONLY", "n_trials": 2, "periods": {"full": {"1": HOR, "5": HOR}}})
    _w(lab / "manifest.json", {"n_trials": 2})
    (snap / "model_lab/trials.jsonl").write_text(json.dumps({"variant": "catboost_a", "params": {"family": "catboost"}}) + "\n", encoding="utf-8")
    acc = {"expr": "ret_1_0", "tier": "B", "status": "accepted", "oos": {"n_months": 9, "mean_ic": 0.1, "mean_rank_ic": 0.07, "t_rank_ic": 1.7, "mean_spread": 0.03}}
    (snap / "factor_rd").mkdir()
    (snap / "factor_rd/trials.jsonl").write_text(json.dumps(acc) + "\n" + json.dumps({**acc, "status": "rejected_is", "oos": None}) + "\n", encoding="utf-8")
    _w(snap / "lineage/dag.json", {"nodes": [{"name": "a"}]})
    _w(snap / "lineage/dvc.json", {"dvc_md5": "x"})
    (home / "exclusions.jsonl").write_text(json.dumps({"batch_id": "b1", "excluded_at": "2026-01-01T00:00:00+00:00", "reason": "bad"}) + "\n", encoding="utf-8")
    return snap


@pytest.fixture
def built(tmp_path, monkeypatch):
    pytest.importorskip("maketables")
    snap = make_snapshot(tmp_path)
    monkeypatch.setattr(PB, "render", lambda out, q: {"quarto": "mock", "typst": "mock"})
    return tmp_path, snap, PB.build(tmp_path, snap, tmp_path / "paper")


def test_build_creates_tree_and_tables(built):
    _, _, out = built
    for f in ("_quarto.yml", "index.qmd", "references.bib", "results.json", "MANIFEST.json", "figures/crash_signal.pdf", "figures/model_ic.svg"):
        assert (out / f).is_file(), f
    for name in [p.stem for p in (out / "tables").glob("*.tex")]:
        tex = (out / "tables" / f"{name}.tex").read_text(encoding="utf-8")
        assert all(k in tex for k in (r"\toprule", r"\midrule", r"\bottomrule")), name
        assert (out / "tables" / f"{name}.html").is_file()
    assert len(list((out / "tables").glob("*.tex"))) == 9
    assert "-3.90" in (out / "tables/t4_fm.html").read_text(encoding="utf-8")
    assert "tier C" in (out / "index.qmd").read_text(encoding="utf-8")
    assert SHA in (out / "footer.typ").read_text(encoding="utf-8")


def test_refuses_missing_section_and_overwrite(tmp_path, built):
    home, snap, out = built
    with pytest.raises(FileExistsError):
        PB.build(home, snap, out)
    (snap / "crash_warning/diagnostics.json").unlink()
    shutil.rmtree(snap / "lineage")
    with pytest.raises(FileNotFoundError) as e:
        PB.build(home, snap, home / "other")
    assert "crash_warning/diagnostics.json" in str(e.value) and "lineage/dag.json" in str(e.value)
    assert not (home / "other").exists()


def test_manifest_hashes_match_files(built):
    _, snap, out = built
    m = json.loads((out / "MANIFEST.json").read_text(encoding="utf-8"))
    assert m["snapshot_sha256"] == SHA and m["tools"] == {"quarto": "mock", "typst": "mock"}
    for rel, h in m["paper_files"].items():
        assert hashlib.sha256((out / rel).read_bytes()).hexdigest() == h
    for rel, h in m["inputs"].items():
        assert hashlib.sha256((snap / rel).read_bytes()).hexdigest() == h
    assert "model_lab/20260101T010000Z/summary.json" in m["inputs"] and "MANIFEST.json" not in m["paper_files"]


def test_results_json_equals_section_outputs(built):
    _, snap, out = built
    R = json.loads((out / "results.json").read_text(encoding="utf-8"))
    fm = json.loads((snap / "factors/tier_C_excess/fama_macbeth.json").read_text())
    assert R["factors"]["C"]["fama_macbeth"]["ret_1_0"]["lambda"]["z_ret_1_0"] == fm["ret_1_0"]["lambda"]["z_ret_1_0"]
    assert R["crash"]["thresholds"]["drop_15pct"]["2008-01..2023-09"]["logistic"]["recall"] == 0.25
    assert R["models"]["summary"]["periods"]["full"]["1"]["pbo"] == 0.4
    assert R["universe"]["rows_over_cap_excluded_from_market"] == 1 and R["exclusions"][0]["batch_id"] == "b1"
    assert R["factor_rd"]["n_trials"] == 2 and R["factor_rd"]["by_status"] == {"accepted": 1, "rejected_is": 1}
    assert "-2.000" in (out / "tables/t4_fm.html").read_text(encoding="utf-8")  # lambda -0.02 shown in %


def test_rejects_factors_from_another_snapshot(tmp_path):
    pytest.importorskip("maketables")
    snap = make_snapshot(tmp_path)
    _w(snap / "factors/tier_B_excess/manifest.json", {"input_snapshot_sha256": "other"})
    with pytest.raises(ValueError, match="different snapshot"):
        PB.build(tmp_path, snap, tmp_path / "p", run_render=False)


@pytest.mark.slow
def test_real_quarto_renders_html(tmp_path):
    pytest.importorskip("maketables")
    if not PB.QUARTO.is_file():
        pytest.skip("portable quarto not installed")
    out = PB.build(tmp_path, make_snapshot(tmp_path), tmp_path / "paper")
    assert (out / "_manuscript" / "index.html").is_file()
