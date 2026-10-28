"""T-006 (T-004 finding F-4): an upstream covariance fitted on a later window than its consumer.

In a study the ``covariance`` member publishes ``covariance_cleaned`` estimated on ITS OWN first ``train_fraction`` of the
panel and ``epo`` consumes it while evaluating out of sample on ITS OWN later split. If the producer's window is longer
than the consumer's, the covariance contains the consumer's test rows. These tests pin the repair: the producer states
its estimation window, the study carries it as provenance, and the consumer refuses a covariance that is not shown to
lie inside its own training window. Expected windows are computed here from the panel, never read from engine output.
"""
from __future__ import annotations

import dataclasses
import warnings
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from egxlab.quant import study as S
from egxlab.quant import workbench as W
from egxlab.quant.experiments import QuantHome
from egxlab.quant.panel import synthetic_panel

warnings.filterwarnings("ignore", category=DeprecationWarning)

SPEC = {"kind": "synthetic", "seed": 8, "n_assets": 6, "n_sessions": 500}
FEED = [{"from": "covariance", "to": "epo", "port": "covariance_cleaned"}]


def _panel():
    return synthetic_panel(seed=8, n_assets=6, n_sessions=500)


def _iso(x) -> str:
    return pd.Timestamp(x).date().isoformat()


def _window(panel, tf):
    """(first, last, n) of the complete training returns, and the last training session before gap-dropping."""
    r = panel.returns().iloc[1:]
    n = int(len(r) * tf)
    rows = r.iloc[:n].dropna()
    return _iso(rows.index[0]), _iso(rows.index[-1]), len(rows), _iso(r.index[n - 1])


def _perturbed(panel, tf_epo, seed=1):
    """Same panel up to and including the close that ends epo's last training return; different afterwards."""
    n_train = int((len(panel.close) - 1) * tf_epo)      # returns.iloc[1:] has len(close) - 1 rows
    close = panel.close.copy()
    later = close.iloc[n_train + 1:]
    noise = np.random.default_rng(seed).uniform(0.85, 1.15, later.shape)
    close.iloc[n_train + 1:] = later.to_numpy() * noise
    out = dataclasses.replace(panel, close=close)
    # the perturbation must not touch any training return
    pd.testing.assert_frame_equal(panel.returns().iloc[1:n_train + 1], out.returns().iloc[1:n_train + 1])
    assert out.digest() != panel.digest()
    return out


def _run(tmp_path, name, tf_cov, tf_epo, monkeypatch=None, panel=None):
    home = QuantHome(tmp_path / name)
    preset, _ = S.save_preset(
        home, name=name, panel=SPEC, feeds=FEED,
        members=[{"engine": "covariance", "params": {"train_fraction": tf_cov}},
                 {"engine": "epo", "params": {"train_fraction": tf_epo, "long_only": False}}])
    if panel is not None:
        real = W.build_panel
        monkeypatch.setattr(W, "build_panel", lambda spec, **kw: panel if spec.get("kind") == "synthetic"
                            else real(spec, **kw))
    study, _ = S.run_study(home, preset)
    cov = next(m for m in study.members if m["engine"] == "covariance")
    epo = next(m for m in study.members if m["engine"] == "epo")
    return home, cov, epo


# ------------------------------------------------------------------------------------ (a) the L3 regression
def test_a_covariance_fitted_on_epos_test_rows_is_refused(tmp_path):
    panel = _panel()
    _, cov_m, epo_m = _run(tmp_path, "a", 0.9, 0.6)
    assert cov_m["status"] == "SUCCEEDED"
    _, cov_last, _, _ = _window(panel, 0.9)
    _, _, _, epo_last = _window(panel, 0.6)
    assert cov_last > epo_last
    assert epo_m["status"] == "REFUSED", (epo_m["status"], epo_m.get("error"))
    err = epo_m["error"]
    assert "training window" in err and cov_last in err and epo_last in err, err
    assert "oos_total_return" not in (epo_m.get("summary") or {})


# ---------------------------------------------------------------------- (b) future-data perturbation
@pytest.mark.parametrize("tf_cov", [0.5, 0.6])
def test_b_changing_unavailable_later_data_does_not_change_the_composed_epo_result(tmp_path, monkeypatch, tf_cov):
    panel = _panel()
    other = _perturbed(panel, 0.6)
    home_a, cov_a, epo_a = _run(tmp_path, "ba", tf_cov, 0.6)
    home_b, cov_b, epo_b = _run(tmp_path, "bb", tf_cov, 0.6, monkeypatch, other)
    assert epo_a["status"] == epo_b["status"] == "SUCCEEDED", (epo_a.get("error"), epo_b.get("error"))
    assert epo_a["summary"]["covariance_source"] == epo_b["summary"]["covariance_source"] == "upstream"
    # the producer's published covariance and the consumer's whole weights table are identical
    pd.testing.assert_frame_equal(home_a.table(cov_a["experiment_id"], "covariance_cleaned"),
                                  home_b.table(cov_b["experiment_id"], "covariance_cleaned"), check_exact=True)
    pd.testing.assert_frame_equal(home_a.table(epo_a["experiment_id"], "weights"),
                                  home_b.table(epo_b["experiment_id"], "weights"), check_exact=True)
    sa, sb = epo_a["summary"], epo_b["summary"]
    for k in ("in_sample_return_ann", "in_sample_vol_ann", "in_sample_sharpe", "cov_condition_number",
              "n_train_rows", "gamma", "gross_exposure"):
        assert sa[k] == sb[k], k
    for k in ("estimation_first_session", "estimation_last_session", "n_rows"):
        assert sa["upstream_provenance"]["covariance_cleaned"][k] == sb["upstream_provenance"]["covariance_cleaned"][k], k
    # control: the later rows really are different, so out-of-sample figures move
    assert sa["oos_total_return"] != sb["oos_total_return"]


def test_b_pre_repair_leak_with_a_longer_producer_window_is_now_refused_on_both_panels(tmp_path, monkeypatch):
    """Before T-006, with covariance train_fraction 0.9 and epo 0.6 the epo weights DEPENDED on the later rows (the
    leak). The message carries the measured difference when both runs succeed; after the repair both are refused."""
    panel = _panel()
    other = _perturbed(panel, 0.6)
    ha, _, epo_a = _run(tmp_path, "la", 0.9, 0.6)
    hb, _, epo_b = _run(tmp_path, "lb", 0.9, 0.6, monkeypatch, other)
    msg = f"statuses {epo_a['status']}/{epo_b['status']}"
    if epo_a["status"] == epo_b["status"] == "SUCCEEDED":
        wa = ha.table(epo_a["experiment_id"], "weights")["epo"]
        wb = hb.table(epo_b["experiment_id"], "weights")["epo"]
        msg += f"; PRE-REPAIR LEAK max|w_a - w_b| = {float(np.abs(wa - wb).max()):.6g}"
    assert epo_a["status"] == epo_b["status"] == "REFUSED", msg


# ----------------------------------------------------------------------- (c) provenance on acceptance
def test_c_accepted_composition_records_producer_and_window_provenance(tmp_path):
    panel = _panel()
    home, cov_m, epo_m = _run(tmp_path, "c", 0.5, 0.6)
    assert epo_m["status"] == "SUCCEEDED", epo_m.get("error")
    s = epo_m["summary"]
    prov = s["upstream_provenance"]["covariance_cleaned"]
    first, last, n, _ = _window(panel, 0.5)
    _, _, _, epo_last = _window(panel, 0.6)
    assert prov["experiment_id"] == cov_m["experiment_id"]
    assert prov["engine"] == "covariance" and prov["engine_version"] == cov_m["engine_version"]
    assert prov["panel_digest"] == panel.digest() == epo_m["panel_digest"] == cov_m["panel_digest"]
    assert (prov["estimation_first_session"], prov["estimation_last_session"], prov["n_rows"]) == (first, last, n)
    assert prov["estimation_last_session"] <= epo_last
    assert prov["artifact_digest"] == W._upstream_digest(home.table(cov_m["experiment_id"], "covariance_cleaned"))
    assert s["upstream_window_verified"] is True
    assert "upstream_window_unknown" not in s


# --------------------------------------------------------------- (d), (e) direct runs and forged provenance
def _covariance_and_provenance(tmp_path):
    home = QuantHome(tmp_path / "direct")
    rec, _ = W.run_experiment(home, "covariance", panel_spec=SPEC, params={"train_fraction": 0.5})
    assert rec.status == "SUCCEEDED", rec.error
    first, last, n, _ = _window(_panel(), 0.5)         # the window is computed here, not read from the engine
    prov = {"experiment_id": rec.experiment_id, "engine": "covariance", "engine_version": rec.engine_version,
            "panel_digest": rec.panel["digest"], "estimation_first_session": first,
            "estimation_last_session": last, "n_rows": n}
    cov = home.table(rec.experiment_id, "covariance_cleaned")
    prov["artifact_digest"] = W._upstream_digest(cov)
    return home, cov, prov


def test_d_a_direct_run_without_provenance_is_refused(tmp_path):
    home, cov, _ = _covariance_and_provenance(tmp_path)
    rec, _ = W.run_experiment(home, "epo", panel_spec=SPEC, params={"long_only": False},
                              upstream={"covariance_cleaned": cov})
    assert rec.status == "REFUSED", (rec.status, rec.error)
    assert "provenance" in rec.error


def test_e_provenance_for_a_different_panel_is_refused(tmp_path):
    home, cov, prov = _covariance_and_provenance(tmp_path)
    good, _ = W.run_experiment(home, "epo", panel_spec=SPEC, params={"long_only": False},
                               upstream={"covariance_cleaned": cov}, upstream_provenance={"covariance_cleaned": prov})
    assert good.status == "SUCCEEDED", good.error
    bad, _ = W.run_experiment(home, "epo", panel_spec=SPEC, params={"long_only": False},
                              upstream={"covariance_cleaned": cov},
                              upstream_provenance={"covariance_cleaned": {**prov, "panel_digest": "0" * 64}})
    assert bad.status == "REFUSED" and "panel" in bad.error, (bad.status, bad.error)


def test_h_provenance_paired_with_a_different_matrix_or_without_a_digest_is_refused(tmp_path):
    home, cov, prov = _covariance_and_provenance(tmp_path)
    kw = dict(panel_spec=SPEC, params={"long_only": False})
    scaled = W.run_experiment(home, "epo", upstream={"covariance_cleaned": cov * 1.01},
                              upstream_provenance={"covariance_cleaned": prov}, **kw)[0]
    assert scaled.status == "REFUSED" and "artifact_digest" in scaled.error and "differs" in scaled.error, scaled.error
    no_digest = {k: v for k, v in prov.items() if k != "artifact_digest"}
    missing = W.run_experiment(home, "epo", upstream={"covariance_cleaned": cov},
                               upstream_provenance={"covariance_cleaned": no_digest}, **kw)[0]
    assert missing.status == "REFUSED" and "no artifact_digest" in missing.error, missing.error


def test_e_provenance_with_a_late_or_missing_window_is_refused(tmp_path):
    home, cov, prov = _covariance_and_provenance(tmp_path)
    _, _, _, epo_last = _window(_panel(), 0.6)
    late = (date.fromisoformat(epo_last) + timedelta(days=1)).isoformat()
    for forged in ({**prov, "estimation_last_session": late}, {**prov, "estimation_last_session": None}):
        rec, _ = W.run_experiment(home, "epo", panel_spec=SPEC, params={"long_only": False},
                                  upstream={"covariance_cleaned": cov},
                                  upstream_provenance={"covariance_cleaned": forged})
        assert rec.status == "REFUSED", (forged, rec.status, rec.error)


# ---------------------------------------------------------------- (f) the producer states its window
def test_f_covariance_summary_states_its_estimation_window(tmp_path):
    panel = _panel()
    home = QuantHome(tmp_path / "f")
    for tf in (0.5, 0.9):
        rec, _ = W.run_experiment(home, "covariance", panel_spec=SPEC, params={"train_fraction": tf})
        first, last, n, _ = _window(panel, tf)
        assert rec.summary["estimation_first_session"] == first
        assert rec.summary["estimation_last_session"] == last
        assert rec.summary["n_train_rows"] == n


# ------------------------------------------------------------------------------------ (g) experiment identity
def test_g_a_composed_epo_run_is_a_different_experiment_from_a_standalone_one(tmp_path):
    home, cov, prov = _covariance_and_provenance(tmp_path)
    alone, _ = W.run_experiment(home, "epo", panel_spec=SPEC, params={"long_only": False})
    fed, _ = W.run_experiment(home, "epo", panel_spec=SPEC, params={"long_only": False},
                              upstream={"covariance_cleaned": cov}, upstream_provenance={"covariance_cleaned": prov})
    other, _ = W.run_experiment(home, "epo", panel_spec=SPEC, params={"long_only": False},
                                upstream={"covariance_cleaned": cov},
                                upstream_provenance={"covariance_cleaned": {**prov, "experiment_id": "x_other"}})
    assert alone.status == fed.status == other.status == "SUCCEEDED"
    assert len({alone.experiment_id, fed.experiment_id, other.experiment_id}) == 3
