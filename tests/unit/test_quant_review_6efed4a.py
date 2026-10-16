"""Regressions for the independent review of 6efed4a (N1-N8, N10). Each test failed before its fix."""
from __future__ import annotations

import threading
from datetime import date

import numpy as np
import pandas as pd
import pytest

from egxlab.quant import fixed_income as FI
from egxlab.quant import frontier as FR
from egxlab.quant import momentum as M
from egxlab.quant import options as O
from egxlab.quant import workbench as QW
from egxlab.quant.experiments import QuantHome, new_record
from egxlab.quant.panel import synthetic_panel


def test_n1_demo_replay_runs_because_the_ledger_applies_the_demo_actions(tmp_path):
    from egxlab.db.store import Store
    from egxlab.ingest.demo import build_demo
    s = Store.open(tmp_path / "d" / "egx.sqlite")
    try:
        build_demo(s, seed=7, sessions=300)
    finally:
        s.close()
    ro = Store.open_readonly(tmp_path / "d" / "egx.sqlite")
    try:
        rec, _ = QW.run_experiment(QuantHome(tmp_path / "q"), "momentum", panel_spec={"kind": "demo"},
                                   params={"lookback": 40, "skip": 2, "rebalance": 10, "holdout_sessions": 0,
                                           "n_folds": 3, "min_train": 40, "liq_window": 5}, seed=1, demo_store=ro)
    finally:
        ro.close()
    assert rec.status == "SUCCEEDED", rec.error


def test_n2_american_implied_vol_works_with_the_default_binomial_engine():
    m = O.Market(spot=100.0, vol=0.25, rate=0.05, dividend_yield=0.0, valuation=date(2026, 10, 15),
                 expiry=date(2027, 4, 15), day_count="act365")
    px = O.price(m, "put", 100.0, exercise="american")
    iv = O.implied_vol(m, "put", 100.0, px, exercise="american")
    assert iv == pytest.approx(0.25, abs=1e-4)


def test_n4_theta_is_per_model_year_fraction_under_30_360():
    def theta(d: date) -> float:
        m = O.Market(spot=100.0, vol=0.2, rate=0.05, dividend_yield=0.0, valuation=d, expiry=date(2027, 6, 15),
                     day_count="30_360")
        return O.greeks(m, "call", 100.0)["theta"]
    a, b = theta(date(2026, 10, 29)), theta(date(2026, 10, 30))
    assert a < 0 and b < 0 and b == pytest.approx(a, rel=0.05)


def test_n5_fx_forward_refuses_meaningless_inputs():
    with pytest.raises(ValueError):
        FI.fx_forward(50.0, 0.05, -2.0, 365, "simple", "act365", date(2026, 10, 15))
    with pytest.raises(ValueError):
        FI.fx_forward(50.0, 0.05, 0.2, 1, "continuous", "30_360", date(2026, 10, 30))


def test_n6_family_ignores_the_start_date_of_the_same_generated_source():
    a = synthetic_panel(seed=3, n_assets=4, n_sessions=100, start=date(2024, 1, 7))
    b = synthetic_panel(seed=3, n_assets=4, n_sessions=100, start=date(2024, 1, 8))
    assert M.family_for(a, "cross_sectional") == M.family_for(b, "cross_sectional")


def test_n7_concurrent_identical_saves_leave_one_verified_record(tmp_path):
    q = QuantHome(tmp_path / "q")
    out = []

    def save(i: int) -> None:
        rec = new_record(experiment_id="qx_same", engine="e", engine_version="1", origin="SYNTHETIC", label="l",
                         params={}, status="SUCCEEDED", code_revision="r")
        out.append(q.save(rec, {"t": pd.DataFrame({"a": [i]})}))
    ts = [threading.Thread(target=save, args=(i,)) for i in range(6)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert sum(new for _, new in out) == 1 and len(q.list()) == 1
    q.table("qx_same", "t")                                    # the stored artifact matches its recorded sha256


def test_n8_identity_covers_shared_modules_and_imported_engines():
    files = set(QW.implementation("momentum")["files"])
    assert {"contracts.py", "config.py", "db/store.py"} <= files
    assert "quant/options.py" in set(QW.implementation("fixed_income")["files"])


def test_n10_hrp_uses_the_chosen_covariance_estimator():
    panel = synthetic_panel(seed=8, n_assets=5, n_sessions=90, corr=0.2)
    p = QW.validate_params(FR.SPEC, {"objective": "hrp", "covariance": "sample"})
    q = QW.validate_params(FR.SPEC, {"objective": "hrp", "covariance": "ledoit_wolf"})
    from egxlab.quant.costs import CostAssumptions
    a = FR.run(panel, p, 0, CostAssumptions()).artifacts["weights"]["selected"]
    b = FR.run(panel, q, 0, CostAssumptions()).artifacts["weights"]["selected"]
    assert not np.allclose(a.to_numpy(), b.to_numpy())


def test_n3_the_ml_api_accepts_decimal_parameters():
    from egxlab.api.contracts import MLRunIn
    r = MLRunIn(dataset_id="mld_" + "0" * 20, model_id="lightgbm", params={"learning_rate": 0.1, "subsample": 0.8})
    assert r.params["learning_rate"] == 0.1
