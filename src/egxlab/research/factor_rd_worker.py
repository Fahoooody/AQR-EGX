"""Factor-expression grammar and its evaluator (T-148 B16). RESEARCH_ONLY.

Self-contained on purpose: it imports only the standard library, numpy and pandas, because the isolated worker runs it by
file path with ``python -I`` (``-I`` ignores PYTHONPATH, so ``egxlab`` itself is not importable there). The grammar is the
primary safety guard: raw text is parsed with ``ast`` and rejected unless every node is allow-listed, and the allowed nodes
are interpreted by ``_ev``; nothing is ever passed to ``eval``/``exec``, and there are no imports, attributes or names
other than characteristic columns and the listed functions.
"""
from __future__ import annotations

import ast
import json
import sys

import numpy as np
import pandas as pd

COLUMNS = ("ret_12_1", "ret_1_0", "rvol_252d", "zero_trades_252d", "ami_252d", "beta_dimson_252d", "beta_fx_252d",
           "size", "be_me", "ope_be", "at_gr1")
CONSTS = (0.5, 1, 2, 3, 10)
FUNCS = (("rank", "zscore", "log1p", "sign", "abs") + tuple(f"lag_{k}" for k in (1, 3, 6, 12))
         + tuple(f"ts_{s}_{k}" for s in ("mean", "std") for k in (3, 6, 12)))
OPS = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.Div: "/"}
MAX_LEN, MAX_DEPTH, MIN_N = 200, 5, 20


class GrammarError(ValueError):
    pass


def _check(n: ast.AST, depth: int = 0) -> None:
    if depth > MAX_DEPTH:
        raise GrammarError("expression too deep")
    if isinstance(n, ast.Constant):
        if type(n.value) not in (int, float) or n.value not in CONSTS:
            raise GrammarError(f"constant not in the fixed set {CONSTS}")
    elif isinstance(n, ast.Name):
        if n.id not in COLUMNS:
            raise GrammarError(f"unknown name {n.id!r}")
    elif isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
        _check(n.operand, depth + 1)
    elif isinstance(n, ast.BinOp) and type(n.op) in OPS:
        _check(n.left, depth + 1)
        _check(n.right, depth + 1)
    elif (isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in FUNCS
          and len(n.args) == 1 and not n.keywords):
        _check(n.args[0], depth + 1)
    else:
        raise GrammarError(f"node {type(n).__name__} is not allowed")


def parse(text: str) -> ast.Expression:
    """The validated AST of ``text``; GrammarError for anything outside the grammar. Needs at least one column."""
    if not isinstance(text, str) or len(text) > MAX_LEN:
        raise GrammarError("expression text missing or too long")
    try:
        tree = ast.parse(text.strip(), mode="eval")
    except (SyntaxError, ValueError, RecursionError, MemoryError) as e:
        raise GrammarError(f"cannot parse: {type(e).__name__}") from None
    _check(tree.body)
    if not any(isinstance(n, ast.Name) and n.id in COLUMNS for n in ast.walk(tree)):
        raise GrammarError("no characteristic column")
    return tree


def _fn(name: str, x: pd.DataFrame) -> pd.DataFrame:
    if name == "rank":
        return x.rank(axis=1, pct=True)
    if name == "zscore":
        return x.sub(x.mean(axis=1), axis=0).div(x.std(axis=1).replace(0, np.nan), axis=0)
    if name == "log1p":
        return np.log1p(x.where(x > -1))
    if name == "sign":
        return np.sign(x)
    if name == "abs":
        return x.abs()
    head, k = name.rsplit("_", 1)
    k = int(k)
    if head == "lag":
        return x.shift(k)
    roll = x.rolling(k, min_periods=k)
    return roll.mean() if head == "ts_mean" else roll.std()


def _ev(n: ast.AST, W: dict):
    if isinstance(n, ast.Constant):
        return np.float64(n.value)
    if isinstance(n, ast.Name):
        return W[n.id]
    if isinstance(n, ast.UnaryOp):
        return -_ev(n.operand, W)
    if isinstance(n, ast.BinOp):
        a, b = _ev(n.left, W), _ev(n.right, W)
        with np.errstate(all="ignore"):
            out = a + b if isinstance(n.op, ast.Add) else a - b if isinstance(n.op, ast.Sub) else a * b if isinstance(n.op, ast.Mult) else a / b
        return out.replace([np.inf, -np.inf], np.nan) if isinstance(out, pd.DataFrame) else out
    x = _ev(n.args[0], W)  # Call: validated to be one listed function with one argument
    if not isinstance(x, pd.DataFrame):
        raise GrammarError("function of a constant")
    with np.errstate(all="ignore"):
        return _fn(n.func.id, x)


def signal(text: str, W: dict) -> pd.DataFrame:
    out = _ev(parse(text).body, W)
    if not isinstance(out, pd.DataFrame):
        raise GrammarError("expression does not depend on a column")
    return out.replace([np.inf, -np.inf], np.nan)


def _month_stats(s: pd.Series, f: pd.Series):
    m = s.notna() & f.notna()
    if m.sum() < MIN_N:
        return np.nan, np.nan, np.nan
    s, f = s[m], f[m]
    if s.nunique() < 3:
        return np.nan, np.nan, np.nan
    r = s.rank(pct=True)
    hi, lo = f[r > 0.8], f[r <= 0.2]
    spread = hi.mean() - lo.mean() if len(hi) and len(lo) else np.nan
    return float(s.corr(f)), float(s.rank().corr(f.rank())), float(spread)


def evaluate(panel: pd.DataFrame, expr: str, dates: list[str], sign: float = 1.0) -> dict:
    """Monthly IC, rank IC and top-minus-bottom quintile spread on ``dates`` (times ``sign``). The signal at month t uses
    columns dated <= t only (lags and trailing windows look back); ``fwd`` is the next month's return."""
    W = {c: panel.pivot(index="trade_date", columns="isin", values=c).astype(float) for c in COLUMNS if c in panel}
    fwd = panel.pivot(index="trade_date", columns="isin", values="fwd").astype(float)
    sig = signal(expr, W).reindex(index=fwd.index, columns=fwd.columns)
    keep = [pd.Timestamp(d) for d in dates]
    rows = [_month_stats(sig.loc[d], fwd.loc[d]) if d in fwd.index else (np.nan,) * 3 for d in keep]
    a = np.array(rows, dtype=float) * sign
    ok = ~np.isnan(a[:, 1])
    n = int(ok.sum())
    ric = a[ok, 1]
    t = float(ric.mean() / (ric.std(ddof=1) / np.sqrt(n))) if n > 2 and ric.std(ddof=1) > 0 else float("nan")
    nz = lambda v: None if v != v else float(v)  # noqa: E731  JSON has no NaN
    return {"n_months": n, "mean_ic": nz(np.nanmean(a[:, 0])) if n else None, "mean_rank_ic": nz(ric.mean()) if n else None,
            "t_rank_ic": nz(t), "mean_spread": nz(np.nanmean(a[:, 2])) if n else None,
            "series": {"dates": dates, "rank_ic": [nz(v) for v in a[:, 1]], "spread": [nz(v) for v in a[:, 2]]}}


if __name__ == "__main__":  # python -I factor_rd_worker.py <job.json>: reads the job, writes <job>.out.json
    job = json.load(open(sys.argv[1], encoding="utf-8"))
    try:
        res = evaluate(pd.read_parquet(job["panel"]), job["expr"], job["dates"], job.get("sign", 1.0))
        res["ok"] = True
    except Exception as e:  # noqa: BLE001  any failure is a logged trial, never a crash of the loop
        res = {"ok": False, "error": f"{type(e).__name__}: {e}"[:300]}
    json.dump(res, open(sys.argv[1] + ".out.json", "w", encoding="utf-8"))
