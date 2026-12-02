"""Sandboxed autonomous factor R&D loop (T-148 B16), after RD-Agent(Q). RESEARCH_ONLY: software evidence, not an edge.

No LLM computes anything. Hypotheses are expressions in the whitelisted grammar of ``factor_rd_worker`` (the primary guard:
``ast`` allow-list, no eval of raw text, no imports). A proposer (deterministic, seeded; or any iterable of expression TEXT,
for instance from an LLM, which goes through the same parser) emits candidates; each is evaluated in a separate
``python -I`` subprocess with a timeout, a temp cwd and a stripped environment. The OS sandbox is NOT enforced: Windows
offers no network or filesystem confinement here and Docker is not available, so the worker could in principle read what the
user account can read. That is why only grammar-validated text ever reaches it and why ``sandbox.py`` stays disabled.

Protocol. Selection uses the in-sample (IS) months only. A candidate passing the IS threshold gets exactly ONE
out-of-sample (OOS) evaluation on a later window, separated from IS by a one-month embargo (the forward return of the last
IS month is the first OOS month). Every trial, accepted or not, is appended to ``<out_dir>/trials.jsonl``. DSR uses the total
trial count in that file (all runs), PBO is CSCV over the IS spread series of every evaluated candidate.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd

from egxlab.quant import egx_factors as F
from egxlab.research import factor_rd_worker as G
from egxlab.research.stats import dsr_from_returns, probability_of_backtest_overfitting, sharpe_ratio

WORKER = Path(G.__file__)
IC_MIN, T_MIN, MIN_IS_MONTHS, MIN_USABLE = 0.03, 2.0, 8, 20  # IS acceptance: |mean rank IC|, |t|, months; names per month
MAX_DEPTH = 3


def expr_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def _gen(rng: random.Random, d: int) -> str:
    if d == 0 or rng.random() < 0.2:
        return rng.choice(G.COLUMNS)
    if rng.random() < 0.5:
        b = _gen(rng, d - 1) if rng.random() < 0.7 else repr(rng.choice(G.CONSTS))
        return f"({_gen(rng, d - 1)} {rng.choice('+-*/')} {b})"
    return f"{rng.choice(G.FUNCS)}({_gen(rng, d - 1)})"


def propose(n: int, seed: int, max_depth: int = MAX_DEPTH) -> list[str]:
    """``n`` distinct grammar-valid expressions (depth <= ``max_depth``), a pure function of ``seed``."""
    rng, out, seen = random.Random(seed), [], set()
    while len(out) < n:
        try:
            t = G.ast.unparse(G.parse(_gen(rng, rng.randint(1, max_depth))))
        except G.GrammarError:
            continue
        if t not in seen:
            seen.add(t)
            out.append(t)
    return out


def load_panel(snapshot_dir, min_tier: str = "B", numeraire: str = "excess") -> pd.DataFrame:
    """Characteristics of the canonical snapshot (factors/tier_<tier>_<numeraire>) plus the next month's return ``fwd``."""
    d = Path(snapshot_dir)
    ch = pd.read_parquet(d / "factors" / f"tier_{min_tier}_{numeraire}" / "characteristics.parquet")
    fw = F.forward_returns(d, numeraire=numeraire, min_tier=min_tier).stack(future_stack=True).rename("fwd").reset_index()
    fw.columns = ["trade_date", "isin", "fwd"]
    ch = ch.assign(trade_date=pd.to_datetime(ch["trade_date"]).astype("datetime64[ns]"))
    for c in G.COLUMNS:
        ch[c] = pd.to_numeric(ch[c], errors="coerce")
    return ch.merge(fw.assign(trade_date=fw["trade_date"].astype("datetime64[ns]")), on=["isin", "trade_date"], how="left")


def split_dates(panel: pd.DataFrame, is_frac: float = 2 / 3) -> tuple[list[str], list[str]]:
    """IS = first ``is_frac`` of the months with a usable cross-section; OOS = the months after a one-month embargo."""
    n = panel.dropna(subset=["fwd"]).groupby("trade_date").size()
    ds = [d.strftime("%Y-%m-%d") for d in n.index[n >= MIN_USABLE]]
    k = int(len(ds) * is_frac)
    return ds[:k], ds[k + 1:]


def run_worker(panel_path: Path, expr: str, dates: list[str], sign: float = 1.0, timeout_s: float = 60) -> dict:
    """One isolated evaluation. A timeout, a crash or bad output is a result with ok False, never an exception."""
    env = {k: os.environ[k] for k in ("SYSTEMROOT", "TEMP", "TMP") if k in os.environ}
    with tempfile.TemporaryDirectory() as tmp:
        job = Path(tmp) / "job.json"
        job.write_text(json.dumps({"panel": str(panel_path), "expr": expr, "dates": dates, "sign": sign}), encoding="utf-8")
        # Popen + tree kill: the venv's python.exe is a launcher, so killing only it would leave the real worker running
        proc = subprocess.Popen([sys.executable, "-I", str(WORKER), str(job)], cwd=tmp, env=env,
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            proc.wait(timeout=timeout_s)
            return json.loads(Path(str(job) + ".out.json").read_text(encoding="utf-8"))
        except subprocess.TimeoutExpired:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True, check=False) if os.name == "nt" else proc.kill()
            proc.wait()
            return {"ok": False, "error": f"timeout after {timeout_s}s"}
        except (OSError, ValueError) as e:
            return {"ok": False, "error": f"worker failed: {type(e).__name__}"}


def _trials(path: Path, tier: str) -> list[dict]:
    """Logged trials of one tier: tiers have different month grids, so they are never pooled."""
    rows = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x] if path.exists() else []
    return [r for r in rows if r.get("tier") == tier]


def _sr(series: dict) -> float:
    return float(sharpe_ratio(np.array([np.nan if v is None else v for v in series["spread"]], dtype=float)))


def run_loop(panel: pd.DataFrame, out_dir, *, n_proposals: int = 200, seed: int = 0, proposals: Iterable[str] | None = None,
             timeout_s: float = 60, mlflow_dir=None, run_name: str = "factor_rd", tier: str = "B") -> dict:
    """Evaluate every proposal; log every trial; return counts, accepted factors (IS/OOS, DSR) and PBO."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    log = out / "trials.jsonl"
    is_dates, oos_dates = split_dates(panel)
    status, mine, n_oos = {}, [], 0
    with tempfile.TemporaryDirectory() as tmp:
        pp = Path(tmp) / "panel.parquet"
        panel.to_parquet(pp, index=False)
        for text in (proposals if proposals is not None else propose(n_proposals, seed)):
            rec = {"expr": text, "tier": tier, "seed": seed, "status": None, "is": None, "oos": None, "error": None}
            try:
                rec["expr"] = text = G.ast.unparse(G.parse(text))
                r = run_worker(pp, text, is_dates, timeout_s=timeout_s)
                if not r["ok"]:
                    rec.update(status="error", error=r["error"])
                else:
                    rec["is"] = r
                    m, t = r["mean_rank_ic"], r["t_rank_ic"]
                    if r["n_months"] < MIN_IS_MONTHS or m is None or t is None or abs(m) < IC_MIN or abs(t) < T_MIN:
                        rec["status"] = "rejected_is"
                    else:
                        sign = 1.0 if m > 0 else -1.0
                        n_oos += 1  # the single OOS look of this candidate
                        o = run_worker(pp, text, oos_dates, sign, timeout_s)
                        rec["oos"] = o if o["ok"] else None
                        rec["error"] = None if o["ok"] else o["error"]
                        good = o["ok"] and o["mean_rank_ic"] is not None and o["mean_rank_ic"] > 0
                        rec["status"] = "accepted" if good else "rejected_oos"
                        rec["sign"] = sign
            except G.GrammarError as e:
                rec.update(status="rejected_grammar", error=str(e))
            rec["hash"] = expr_hash(rec["expr"])
            with log.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec) + "\n")
            mine.append(rec)
            status[rec["status"]] = status.get(rec["status"], 0) + 1
    trials = _trials(log, tier)  # all runs: the DSR trial count must include every variant ever tried on this snapshot
    evald = [t for t in trials if t["is"]]
    srs = [_sr(t["is"]["series"]) for t in evald]
    srs = [s for s in srs + [-x for x in srs] if s == s]  # selection is on |IC|, so both signs of every expression were tried
    rep = {"proposals": sum(status.values()), "status": status, "oos_evaluations": n_oos, "n_trials_total": len(trials),
           "is_months": len(is_dates), "oos_months": len(oos_dates), "accepted": [], "pbo": None}
    for t in mine:
        if t["status"] == "accepted":
            ret = np.array([np.nan if v is None else v * t["sign"] for v in t["is"]["series"]["spread"]], dtype=float)
            d = dsr_from_returns(ret[~np.isnan(ret)], srs, n_trials=len(trials))
            rep["accepted"].append({"expr": t["expr"], "hash": t["hash"], "sign": t["sign"], "is_rank_ic": t["is"]["mean_rank_ic"],
                                    "oos_rank_ic": t["oos"]["mean_rank_ic"], "is_sharpe": d.sr, "dsr": d.dsr,
                                    "sr0": d.sr0})
    M = np.array([[np.nan if v is None else v for v in t["is"]["series"]["spread"]] for t in evald], dtype=float).T
    M = M[:, (np.isfinite(M).sum(0) >= MIN_IS_MONTHS) & (np.nanstd(M, axis=0) > 0)]
    M = np.nan_to_num(np.hstack([M, -M]))  # both signs are variants; a missing month is a flat 0
    if M.shape[1] >= 4 and M.shape[0] >= 8:
        p = probability_of_backtest_overfitting(M, n_splits=8)
        rep["pbo"], rep["pbo_candidates"] = p.pbo, M.shape[1] // 2
    if mlflow_dir is not None:
        from egxlab.research.lineage import log_run
        log_run(run_name, {"seed": seed, "proposals": rep["proposals"], "is_months": len(is_dates), "oos_months": len(oos_dates)},
                {"accepted": len(rep["accepted"]), "n_trials_total": len(trials), **({"pbo": rep["pbo"]} if rep["pbo"] is not None else {})},
                [log], tracking_dir=mlflow_dir)
    return rep
