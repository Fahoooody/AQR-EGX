"""T-148 B16: Hamilton lineage equals the direct B8 computation; DVC hashing in a tmp home; MLflow local store."""
import json
import re
import numpy as np
import pandas as pd
import pytest

from egxlab.quant import egx_factors as F
from egxlab.research import lineage as L
from tests.unit import test_egx_factors as T

pytest.importorskip("hamilton")


@pytest.fixture
def small(monkeypatch):
    for k, v in dict(WIN=20, MONTH=5, MIN_OBS=15, MIN_AMI=5, MIN_BETA=10, MIN_MKT=2).items():
        monkeypatch.setattr(F, k, v)


def test_hamilton_columns_equal_direct_b8_computation(tmp_path, small):
    rng = np.random.default_rng(3)
    r = {f"S{i}": rng.normal(0, 0.02, len(T.CAL)) for i in range(6)}
    r["S0"][[30, 33]] = 0.0
    snap, home = T.snapshot(tmp_path, r, {"S1": np.full(len(T.CAL), 50.0)})
    ch, _ = T.chars(snap, home)
    dr, cols = L.characteristics_via_dag(snap, home, T.KTS)
    assert not ch.empty and set(cols) == set(F.CHARS)
    for c in F.CHARS:
        pd.testing.assert_series_equal(cols[c].reset_index(drop=True), ch[c].reset_index(drop=True), check_names=False)


def test_dag_export_lists_nodes_and_function_hashes(tmp_path, small):
    rng = np.random.default_rng(4)
    snap, _ = T.snapshot(tmp_path, {f"S{i}": rng.normal(0, 0.02, len(T.CAL)) for i in range(3)})
    d = json.loads(L.write_dag(L.build_driver(), snap).read_text())
    by = {n["name"]: n for n in d["nodes"]}
    assert set(F.CHARS) | {"characteristics", "forward_returns"} <= set(by)
    assert "characteristics" in by["ret_12_1"]["depends_on"] and re.fullmatch(r"[0-9a-f]{64}", by["ret_12_1"]["function_sha256"])
    assert set(d["wrapped_b8_function_sha256"]) == {"characteristics", "forward_returns"}


def test_dvc_md5_is_stable_for_identical_content_and_confined_to_home(tmp_path):
    pytest.importorskip("dvc")
    mds = []
    for name in ("h1", "h2"):
        home = tmp_path / name
        (home / "derived" / "snap").mkdir(parents=True)
        (home / "derived" / "snap" / "a.txt").write_text("alpha")
        mds.append(L.dvc_track(home, home / "derived" / "snap"))
    assert mds[0] == mds[1] and mds[0].endswith(".dir")
    (tmp_path / "h1" / "derived" / "snap" / "a.txt").write_text("beta")
    assert L.dvc_track(tmp_path / "h1", tmp_path / "h1" / "derived" / "snap") != mds[0]
    with pytest.raises(ValueError):
        L.dvc_track(tmp_path / "h1", tmp_path)


def test_log_run_writes_local_file_store(tmp_path):
    pytest.importorskip("mlflow")
    art = tmp_path / "a.txt"
    art.write_text("x")
    rid = L.log_run("t", {"seed": 1}, {"m": 2}, [art], tracking_dir=tmp_path / "ml")
    assert rid and any((tmp_path / "ml").rglob("a.txt"))
