"""T-019 disclosure regression tests for ``egxlab.quant.regression`` (``regression-study/2``).

D-e option (a): disclose and caveat only. These tests were written BEFORE the production text changed and were
observed failing on ``regression-study/1`` for the intended reason (missing key / missing phrase / version). They
pin the owner's selected scope verbatim:

* D1  the headline model is selected on the test window it is scored on, with no adjustment for that selection;
* D2  the ``beats_baseline_ic_ci`` flag is anti-conservative and is NOT a test of superiority; the measured null
      rates and the limited calibration scope are stated, and overlap — not selection alone — drives most of the
      excess; the calibration question stays OPEN;
* D3  ``elastic_net`` is the NAIVE Zou-Hastie form and the paper's corrected estimate is (1 + lambda_2) x these
      coefficients;
* D4  the resampler is the stationary bootstrap of Politis & Romano (1994);
* D5  ``l1_ratio`` 0 = ridge only with alpha_ridge = n * alpha;
* N1  every numeric output is unchanged on a fixed fixture captured from the unmodified base engine
      (``tests/fixtures/regression_t019_baseline.json``, captured through verify.ps1 before the edit).

Synthetic data only. No expected numeric value is taken from the new engine: the numeric fixture was captured from
the base commit.
"""
from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from egxlab.quant import regression as R
from egxlab.quant.panel import ResearchPanel, sun_thu_sessions
from egxlab.quant.workbench import validate_params

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "regression_t019_baseline.json"
ALL_MODELS = ["baseline_zero", "baseline_mean", "baseline_previous", "ols", "ridge", "lasso", "elastic_net"]


def _panel(seed: int = 424242, T: int = 420, n_assets: int = 4, sd: float = 0.012) -> ResearchPanel:
    rng = np.random.default_rng(seed)
    rets = rng.normal(0.0004, sd, (T - 1, n_assets))
    close = 100.0 * np.exp(np.vstack([np.zeros(n_assets), np.cumsum(np.log1p(rets), axis=0)]))
    names = ["TGT"] + [f"P{i}" for i in range(1, n_assets)]
    idx = pd.Index(sun_thu_sessions(date(2024, 1, 7), T), name="session")
    df = pd.DataFrame(close, index=idx, columns=names)
    return ResearchPanel("SYNTHETIC", df, pd.DataFrame(False, index=idx, columns=names))


def _params(**kw):
    base = {"n_boot": 200, "block_len": 20, "min_train_rows": 60, "horizon": 5, "alpha": 0.05, "l1_ratio": 0.5,
            "models": list(ALL_MODELS)}
    return validate_params(R.SPEC, {**base, **kw})


@pytest.fixture(scope="module")
def result():
    return R.run(_panel(), _params(), 11, None)


def _records(df: pd.DataFrame) -> list[dict]:
    return json.loads(df.reset_index().to_json(orient="records", date_format="iso"))


def _l1_help() -> str:
    return next(p.help for p in R.SPEC.params if p.name == "l1_ratio").lower()


# ==================================================================================================== version
def test_VERSION1_the_engine_version_is_regression_study_2():
    assert R.VERSION == "regression-study/2"
    assert R.SPEC.version == R.VERSION


# ==================================================================================================== D1: selection
def test_DE1_the_summary_states_the_headline_selection_rule_and_that_it_is_not_corrected(result):
    s = result.summary
    assert "headline_selection" in s, "the summary must carry the headline-selection disclosure"
    text = str(s["headline_selection"]).lower()
    assert "test window" in text, "the rule must say the selection happens on the test window"
    assert "highest" in text, "the rule must say what is maximised"
    assert "candidate" in text and "baseline" in text, "both the candidate and the baseline selection must be named"
    assert "interval" in text, "the text must say the interval is the winner's"
    assert ("not corrected" in text) or ("not adjusted" in text), "the lack of a selection adjustment must be stated"
    assert "4" in text, "the number of requested candidates must be stated"
    doc = R.__doc__.lower()
    assert "selection" in doc and "test window" in doc, "the module docstring must disclose the selection"
    assert ("not adjusted" in doc) or ("not corrected" in doc)
    lim = " ".join(R.SPEC.limitations).lower()
    assert "test window" in lim and (("not adjusted" in lim) or ("not corrected" in lim))


def test_DE1b_with_one_candidate_the_text_says_the_candidate_side_selects_nothing():
    s = R.run(_panel(), _params(models=["baseline_zero", "baseline_mean", "baseline_previous", "ols"]), 11,
              None).summary
    text = str(s["headline_selection"]).lower()
    assert "1 candidate" in text, text
    assert "selects nothing" in text, "one candidate: the candidate side selects nothing (the baseline side still does)"
    assert "baseline" in text


# ==================================================================================================== D2: caveat
def test_DE2_the_beats_flag_carries_the_measured_false_positive_caveat_and_the_calibration_scope(result):
    s = result.summary
    assert "beats_baseline_ic_ci_note" in s, "the summary must carry the flag's caveat"
    text = str(s["beats_baseline_ic_ci_note"]).lower()
    compact = re.sub(r"\s*=\s*", "=", text)
    assert "not a test of superiority" in text
    assert "anti-conservative" in text
    assert "overlap" in text, "overlapping targets must be named as a driver"
    assert "selection" in text, "selection must be named too (it is not the only driver)"
    for token in ("0.72", "0.33", "0.95", "2.5"):
        assert token in text, f"the measured figure {token} must be quoted"
    assert "baseline_previous" in text
    assert "h=20" in compact and "n_boot=200" in compact and "h=5" in compact
    assert "t-014" in text and "sel_probe" in text, "the figures must carry their provenance"
    assert "not re-measured" in text, "a figure not reproduced here must say so"
    assert "open" in text, "the calibration question must stay OPEN"
    lim = " ".join(R.SPEC.limitations).lower()
    assert "anti-conservative" in lim and "not a test of superiority" in lim
    assert "0.72" in lim and "h=20" in re.sub(r"\s*=\s*", "=", lim)


def test_DE2b_the_flag_value_itself_is_unchanged_and_still_the_selected_difference(result):
    s = result.summary
    assert s["beats_baseline_ic_ci"] == (s["ic_diff_ci_low"] > 0)   # the defect pin's definition, unchanged


# ==================================================================================================== D3: naive EN
def test_EN1_the_naive_elastic_net_and_the_one_plus_l2_correction_are_disclosed_in_every_user_visible_text(result):
    corpus = " ".join([R.__doc__, R.SPEC.summary, " ".join(R.SPEC.limitations), str(R.SPEC.purpose)]).lower()
    assert "naive elastic net" in corpus
    assert "zou" in corpus and "hastie" in corpus
    assert "(1 + lambda_2)" in corpus
    assert "corrected" in corpus
    assert "naive elastic net" in _l1_help()
    assert "naive" in _l1_help()
    X = np.random.default_rng(3).normal(size=(40, 2))
    y = X @ np.array([0.4, -0.2]) + 0.1
    note = R.fit_model("elastic_net", X, y, X[:2], alpha=0.05, l1_ratio=0.5)["note"].lower()
    assert "naive" in note and "(1 + lambda_2)" in note
    bases = [r["basis"].lower() for r in _records(result.artifacts["coefficients"]) if r["model"] == "elastic_net"]
    assert bases and all("naive" in b for b in bases), "the recorded coefficient basis must carry the label too"
    assert "elastic_net" in R.MODEL_IDS, "the model id must not be renamed"


# ==================================================================================================== D4: bootstrap
def test_BS1_the_docstring_names_the_stationary_bootstrap_of_politis_and_romano(result):
    doc = R.__doc__.lower()
    assert "stationary" in doc and "block bootstrap" in doc
    assert "politis" in doc and "romano" in doc
    assert "1994" in doc
    assert "stationary block bootstrap" in str(result.summary["bootstrap"])   # existing summary value unchanged


# ==================================================================================================== D5: l1_ratio
def test_LR1_the_l1_ratio_help_states_the_ridge_alpha_scaling():
    help_ = _l1_help()
    assert "1 = lasso" in help_ and "0 = ridge" in help_
    assert re.search(r"n\s*\*\s*alpha", help_), "the ridge equivalence is only at alpha_ridge = n * alpha"
    assert "only" in help_, "the help must not present 0 = ridge as unconditional"


# ==================================================================================================== N1: invariance
def _strip_text(records: list[dict], drop: tuple[str, ...]) -> list[dict]:
    return [{k: v for k, v in r.items() if k not in drop} for r in records]


def test_NUM1_fixed_fixture_numeric_outputs_match_the_base_engine(result):
    fx = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert fx["panel"] == {"seed": 424242, "T": 420, "n_assets": 4, "sd": 0.012}
    assert fx["params"] == {"n_boot": 200, "block_len": 20, "min_train_rows": 60, "horizon": 5, "alpha": 0.05,
                            "l1_ratio": 0.5, "seed": 11}
    # summary: every captured key keeps its value (additive keys are allowed)
    for k, v in fx["summary"].items():
        assert result.summary.get(k) == v, f"summary[{k!r}] moved: {result.summary.get(k)!r} != {v!r}"
    a = result.artifacts
    for name in ("metrics", "error_differential", "scaler", "predictions"):
        assert _records(a[name]) == fx[name], f"{name} moved"
    # coefficients: the numeric columns are unchanged; the only text that may move is the elastic-net fit note
    cur = _records(a["coefficients"])
    assert _strip_text(cur, ("basis",)) == _strip_text(fx["coefficients"], ("basis",))
    for old, new in zip(fx["coefficients"], cur):
        if old["model"] != "elastic_net":
            assert new["basis"] == old["basis"], f"{old['model']}/{old['feature']}: an unrelated fit note moved"
