"""Lineage for the factor pipeline (T-148 B16): Hamilton DAG export, DVC content hashes, MLflow run logging.

DVC runs only inside a lakehouse home (``dvc init --no-scm``), never pushes, and nothing is added to the git repository.
Needs sf-hamilton, dvc and mlflow (the research venv); each is imported where used.
"""
from __future__ import annotations

import hashlib
import inspect
import json
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from egxlab.quant import egx_factors as F
from egxlab.research import lineage_nodes

MLFLOW_DIR = Path("C:/Users/mofah/Documents/ChatGPT/AQR/outputs/mlflow")


def build_driver():
    from hamilton import driver

    return driver.Builder().with_modules(lineage_nodes).build()


def characteristics_via_dag(snapshot_dir, home, knowledge_ts: datetime, min_tier: str = "B"):
    """(driver, one Series per characteristic column) computed through the Hamilton DAG."""
    dr = build_driver()
    out = dr.execute(list(F.CHARS), inputs=dict(snapshot_dir=str(snapshot_dir), home=Path(home), knowledge_ts=knowledge_ts, min_tier=min_tier))
    return dr, out


def dag_description(dr) -> dict:
    """Node list with dependencies and a SHA-256 of each node function's source; the wrapped B8 functions are hashed too."""
    nodes = []
    for name, n in sorted(dr.graph.nodes.items()):
        src = "".join(inspect.getsource(f) for f in n.originating_functions or ())
        nodes.append({"name": name, "depends_on": sorted(d.name for d in n.dependencies),
                      "function_sha256": hashlib.sha256(src.encode()).hexdigest()})
    wrapped = {f.__name__: hashlib.sha256(inspect.getsource(f).encode()).hexdigest() for f in (F.characteristics, F.forward_returns)}
    return {"module": lineage_nodes.__name__, "nodes": nodes, "wrapped_b8_function_sha256": wrapped}


def write_dag(dr, snapshot_dir) -> Path:
    p = Path(snapshot_dir) / "lineage" / "dag.json"
    p.parent.mkdir(exist_ok=True)
    p.write_text(json.dumps(dag_description(dr), indent=2), encoding="utf-8")
    return p


def _dvc(home: Path, *args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "DVC_NO_ANALYTICS": "1", "DVC_SITE_CACHE_DIR": str(home / ".dvc" / "site_cache")}
    return subprocess.run([sys.executable, "-m", "dvc", *args], cwd=home, env=env, capture_output=True, text=True, check=True)


def dvc_track(home, target) -> str:
    """``dvc init --no-scm`` once in ``home`` (a lakehouse home, never the repo), then ``dvc add`` ``target`` (inside it).
    Returns the content md5 recorded in the ``.dvc`` file. Never pushes; no remote is configured."""
    home, target = Path(home).resolve(), Path(target).resolve()
    target.relative_to(home)  # refuses anything outside the home
    if not (home / ".dvc").exists():
        _dvc(home, "init", "--no-scm")
        _dvc(home, "config", "core.analytics", "false")
        _dvc(home, "config", "core.check_update", "false")
    _dvc(home, "add", str(target.relative_to(home)))
    return re.search(r"md5:\s*(\w+(?:\.dir)?)", Path(str(target) + ".dvc").read_text(encoding="utf-8")).group(1)


def log_run(name: str, params: dict, metrics: dict, artifacts=(), tracking_dir=MLFLOW_DIR) -> str:
    """One MLflow run in the local file store; returns the run id."""
    os.environ.setdefault("MLFLOW_ALLOW_FILE_STORE", "true")  # the owner chose the local file store; MLflow 3 gates it
    import mlflow

    client = mlflow.MlflowClient(tracking_uri=Path(tracking_dir).resolve().as_uri())
    exp = client.get_experiment_by_name("egx_factor_rd") or client.get_experiment(client.create_experiment("egx_factor_rd"))
    run = client.create_run(exp.experiment_id, run_name=name)
    for k, v in params.items():
        client.log_param(run.info.run_id, k, v)
    for k, v in metrics.items():
        client.log_metric(run.info.run_id, k, float(v))
    for a in artifacts:
        client.log_artifact(run.info.run_id, str(a))
    client.set_terminated(run.info.run_id)
    return run.info.run_id
