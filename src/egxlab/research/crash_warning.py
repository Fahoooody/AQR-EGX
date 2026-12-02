"""Crash-warning and regime model on a LAKEHOUSE_EW_PROXY market series, with walk-forward out-of-sample diagnostics.

Research only; not investment validation. The market series is an equal-weighted index of the A/B/C-tier stocks in a
research snapshot (the snapshot carries no market cap, so there is no value-weighted variant). It is NOT the EGX30:
EGX30 history is not in the lake. Before 2023-10 the history is Yahoo-only (tier C), so results are reported per period.

Crash definition `crash/1`: starting at session t, the index suffers a drawdown (from its running peak inside the window
[t, t+horizon]) of at least `drop`. Labels look forward by construction; features never do:
  * every feature at t is computed from data <= t (rolling windows; GARCH and Markov parameters are fitted only on
    sessions before the month that contains t, then applied forward);
  * the Markov-switching probability is the FILTERED one. Smoothed probabilities use the future and are never read.
Models are refitted monthly on rows whose labels were fully observed `embargo` (>= horizon) sessions before the test
month. Event counts are small: diagnostics report them with Wilson intervals and claim no significance.
"""
from __future__ import annotations

import hashlib
import json
import warnings
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import NamedTuple

import numpy as np
import pandas as pd

PROXY_LABEL = "LAKEHOUSE_EW_PROXY"


@dataclass(frozen=True)
class CrashParams:
    version: str = "crash/1"
    horizon: int = 60                  # sessions
    drops: tuple = (0.15, 0.10, 0.20)
    min_stocks: int = 20               # sessions with fewer priced stocks are dropped from the proxy
    max_abs_ret: float = 0.5           # |ret| above this is treated as an unadjusted action or bad print
    start: str = "2003-01-01"          # 2000-2002 proxy sessions are mostly zero-return (234 exact-zero sessions in 2001)
    min_train: int = 750               # sessions of history before the first model fit
    embargo: int = 60                  # sessions between the last training label's session and the test month
    alarm_quantile: float = 0.9        # logistic alarm: score above this quantile of the in-sample scores
    rule_prob: float = 0.5             # threshold rule, fixed ex ante and never tuned: P(high vol) > rule_prob ...
    rule_breadth: float = 0.3          # ... and breadth below this
    periods: tuple = (("2008-01..2023-09", "2008-01-01", "2023-09-30"), ("2023-10..present", "2023-10-01", "2100-01-01"))

    def __post_init__(self):
        if self.embargo < self.horizon:
            raise ValueError("embargo must cover the label horizon")


FEATURES = ["garch_vol", "rv_ratio", "breadth50", "adv10", "fx20", "amihud_ratio", "p_high_vol"]


class Panel(NamedTuple):
    r: pd.Series        # proxy index return, indexed by session
    W: pd.DataFrame     # session x isin returns (NaN where not priced)
    illiq: pd.Series    # cross-sectional median Amihud illiquidity per session
    fx_log: pd.Series   # log daily change of EGP per USD (NaN where unknown)


def build_panel(returns: pd.DataFrame, consensus: pd.DataFrame, p: CrashParams = CrashParams()) -> tuple[Panel, dict]:
    """Panel from a research snapshot's returns/consensus frames. Returns are used as they are known at trade_date."""
    d = returns[["isin", "trade_date", "ret", "ret_usd", "gap_days"]].copy()
    n0 = int(d["ret"].notna().sum())
    d = d[d["ret"].notna() & (d["gap_days"] <= 7) & (d["ret"].abs() <= p.max_abs_ret)]
    W = d.pivot_table(index="trade_date", columns="isin", values="ret")
    enough = W.notna().sum(axis=1) >= p.min_stocks
    W = W[enough & (W.index >= pd.Timestamp(p.start))]
    r = W.mean(axis=1)
    c = consensus.set_index(["isin", "trade_date"])
    dv = (c["close"] * c["volume"]).where(c["volume"] > 0)
    ill = (W.abs() / dv.unstack("isin").reindex(index=W.index, columns=W.columns)).median(axis=1)
    fx = d.assign(x=np.log((1 + d["ret"]) / (1 + d["ret_usd"]))).groupby("trade_date")["x"].median()
    fx = fx.reindex(W.index)
    info = {"returns_used": int(len(d)), "returns_excluded": n0 - int(len(d)), "sessions": int(len(W)), "first_session": str(W.index[0].date()),
            "sessions_dropped_few_stocks": int((~enough & (enough.index >= pd.Timestamp(p.start))).sum()), "median_stocks_per_session": float(W.notna().sum(axis=1).median())}
    return Panel(r, W, ill, fx), info


# ---- label ---------------------------------------------------------------------------------------------------------
def label_crashes(r: pd.Series, drop: float, horizon: int) -> pd.DataFrame:
    """y_t = 1 if the max drawdown of the index inside sessions [t, t+horizon] is >= drop; NaN where the window is not
    fully observed. `peak` is the position of the window peak preceding the deepest drawdown."""
    idx = (1 + r).cumprod().to_numpy()
    n = len(idx)
    y, peak = np.full(n, np.nan), np.full(n, np.nan)
    for t in range(n - horizon):
        w = idx[t:t + horizon + 1]
        run = np.maximum.accumulate(w)
        dd = 1 - w / run
        k = int(dd.argmax())
        y[t] = float(dd[k] >= drop)
        peak[t] = t + int(w[:k + 1].argmax())
    return pd.DataFrame({"y": y, "peak": peak}, index=r.index)


# ---- features ------------------------------------------------------------------------------------------------------
def _months(index: pd.DatetimeIndex, start: int):
    """Yield (month_start_pos, month_end_pos_exclusive) for months starting at or after position `start`."""
    key = index.to_period("M")
    first = np.flatnonzero(np.r_[True, key[1:] != key[:-1]])
    ends = np.r_[first[1:], len(index)]
    for s, e in zip(first, ends):
        if s >= start:
            yield int(s), int(e)


def _garch_and_regime(r: pd.Series, min_train: int) -> pd.DataFrame:
    """Monthly-refit GARCH(1,1) conditional vol and FILTERED Markov-switching high-vol probability. Parameters are fitted
    on sessions strictly before the month, then run forward through the month (both recursions are causal)."""
    from arch import arch_model
    from scipy.signal import lfilter
    from statsmodels.tsa.regime_switching.markov_regression import MarkovRegression

    x = 100.0 * r.to_numpy()
    out = pd.DataFrame(np.nan, index=r.index, columns=["garch_vol", "p_high_vol"])
    prev, failed = None, 0
    for s, e in _months(r.index, min_train):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            g = arch_model(x[:s], mean="Constant", vol="GARCH", p=1, q=1).fit(disp="off", show_warning=False)
            # own recursion instead of arch's fix(): its backcast depends on the whole sample (a small look-ahead).
            # sigma2_t = omega + alpha*eps2_{t-1} + beta*sigma2_{t-1}, started at the variance of the training sample.
            mu, om, al, be = g.params.iloc[:4] if hasattr(g.params, "iloc") else g.params[:4]
            eps2 = (x[:e] - mu) ** 2
            drive = om + al * np.r_[x[:s].var(), eps2[:-1]]
            s2 = lfilter([1.0], [1.0, -be], drive, zi=[be * x[:s].var()])[0]
            out.iloc[s:e, 0] = np.sqrt(s2[s:e]) / 100.0
            try:
                m = MarkovRegression(x[:s], k_regimes=2, trend="c", switching_variance=True)
                res = m.fit(disp=False, **({"start_params": prev} if prev is not None else {}))
                if not res.mle_retvals["converged"] or min(res.params[-2:]) < 1e-6:
                    raise RuntimeError("Markov fit did not converge or is degenerate")
                prev = res.params
                hi = int(np.argmax([res.params[-2], res.params[-1]]))  # last two params: sigma2[0], sigma2[1]
                # filter() runs the Hamilton filter only; filtered_marginal_probabilities use data <= t. No smoothing.
                f = MarkovRegression(x[:e], k_regimes=2, trend="c", switching_variance=True).filter(res.params)
                out.iloc[s:e, 1] = np.asarray(f.filtered_marginal_probabilities)[s:e, hi]
            except Exception:  # a failed Markov fit leaves the probability missing for the month, never a guess
                failed += 1
    out.attrs["markov_failed_months"], out.attrs["months"] = failed, len(list(_months(r.index, min_train)))
    return out


def build_features(panel: Panel, p: CrashParams = CrashParams()) -> pd.DataFrame:
    r, W = panel.r, panel.W
    f = _garch_and_regime(r, p.min_train)
    g_attrs = dict(f.attrs)
    f["rv_ratio"] = r.rolling(20, min_periods=20).std() / r.rolling(250, min_periods=200).std()
    price = (1 + W.fillna(0)).cumprod().where(W.notna().cummax())   # per-stock synthetic price, defined once listed
    f["breadth50"] = ((price > price.rolling(50, min_periods=40).mean()) & W.notna()).sum(axis=1) / W.notna().sum(axis=1)
    f["adv10"] = ((W > 0).sum(axis=1) / W.notna().sum(axis=1)).rolling(10, min_periods=10).mean()
    f["fx20"] = panel.fx_log.rolling(20, min_periods=15).sum()
    f["amihud_ratio"] = panel.illiq.rolling(20, min_periods=15).mean() / panel.illiq.rolling(250, min_periods=200).mean()
    f = f[FEATURES]
    f.attrs.update(g_attrs)
    return f


# ---- walk-forward models -------------------------------------------------------------------------------------------
def walk_forward(feat: pd.DataFrame, lab: pd.DataFrame, p: CrashParams = CrashParams()) -> pd.DataFrame:
    """Per test month: logistic regression (statsmodels GLM, ridge) fitted on rows with pos <= month_start - embargo - 1,
    whose labels end before the test month. Also the fixed threshold rule. Returns score, alarm and rule_alarm columns."""
    import statsmodels.api as sm

    X = feat.dropna()
    pos = pd.Series(np.arange(len(feat)), index=feat.index)
    out = pd.DataFrame({"score": np.nan, "alarm": np.nan, "rule_alarm": np.nan}, index=feat.index)
    ok = feat["p_high_vol"].notna() & feat["breadth50"].notna()
    out.loc[ok, "rule_alarm"] = ((feat["p_high_vol"] > p.rule_prob) & (feat["breadth50"] < p.rule_breadth))[ok].astype(float)
    for s, e in _months(feat.index, p.min_train):
        # a row's label ends at pos+horizon <= pos+embargo, so pos+embargo < s means it was observed before the month
        train = X[(pos[X.index] + p.embargo < s) & lab["y"].reindex(X.index).notna()]
        y = lab["y"].reindex(train.index)
        test = X[(pos[X.index] >= s) & (pos[X.index] < e)]
        if len(test) == 0 or y.sum() < 1 or y.sum() == len(y):
            continue
        mu, sd = train.mean(), train.std().replace(0, 1.0)
        A = sm.add_constant((train - mu) / sd, has_constant="add")
        m = sm.GLM(y, A, family=sm.families.Binomial()).fit_regularized(alpha=1e-3, L1_wt=0.0)
        pr = lambda Z: 1 / (1 + np.exp(-(sm.add_constant((Z - mu) / sd, has_constant="add") @ m.params)))
        thr = float(np.quantile(pr(train), p.alarm_quantile))
        sc = pr(test)
        out.loc[test.index, "score"] = sc
        out.loc[test.index, "alarm"] = (sc > thr).astype(float)
    return out


# ---- diagnostics ---------------------------------------------------------------------------------------------------
def _wilson(k: int, n: int) -> list | None:
    if n == 0:
        return None
    from statsmodels.stats.proportion import proportion_confint
    lo, hi = proportion_confint(k, n, method="wilson")
    return [round(float(lo), 3), round(float(hi), 3)]


def episodes(y: pd.Series, peak: pd.Series) -> list[tuple[int, int, int]]:
    """Maximal runs of y == 1 as (first_pos, last_pos, peak_pos of the first window)."""
    v = y.to_numpy()
    out, i = [], 0
    while i < len(v):
        if v[i] == 1:
            j = i
            while j + 1 < len(v) and v[j + 1] == 1:
                j += 1
            out.append((i, j, int(peak.iloc[i])))
            i = j + 1
        else:
            i += 1
    return out


def evaluate(y: pd.Series, peak: pd.Series, alarm: pd.Series, score: pd.Series | None = None,
             sel: pd.Series | None = None) -> dict:
    """All inputs share one full session index (`peak` is a position in it); `sel` marks the evaluated period. Rows with a
    missing y or alarm are excluded. An episode is caught if an alarm falls in [first positive day, window peak];
    lead = peak - first such alarm."""
    from sklearn.metrics import brier_score_loss, roc_auc_score

    pos = pd.Series(np.arange(len(y)), index=y.index)
    keep = y.notna() & alarm.notna() & (sel if sel is not None else True)
    yk, ak = y[keep].astype(int), alarm[keep].astype(int)
    tp, fp = int(((ak == 1) & (yk == 1)).sum()), int(((ak == 1) & (yk == 0)).sum())
    neg = int((yk == 0).sum())
    eps = episodes(y.where(keep), peak)
    caught, leads = 0, []
    a_pos = pos[keep][ak == 1].to_numpy()
    for first, _, pk in eps:
        hit = a_pos[(a_pos >= first) & (a_pos <= pk)]
        if len(hit):
            caught += 1
            leads.append(int(pk - hit[0]))
    res = {"n_days": int(len(yk)), "crash_days": int(yk.sum()), "base_rate": round(float(yk.mean()), 4) if len(yk) else None,
           "episodes": len(eps), "episodes_caught": caught, "recall": round(caught / len(eps), 3) if eps else None,
           "recall_wilson95": _wilson(caught, len(eps)), "alarm_days": tp + fp, "false_alarm_days": fp,
           "false_alarm_rate": round(fp / neg, 4) if neg else None, "precision": round(tp / (tp + fp), 4) if tp + fp else None,
           "median_lead_sessions": float(np.median(leads)) if leads else None}
    if score is not None and yk.nunique() == 2:
        sk = score[keep]
        res["auc"] = round(float(roc_auc_score(yk, sk)), 4)
        res["brier"] = round(float(brier_score_loss(yk, sk)), 4)
        res["brier_baseline_unconditional"] = round(float(brier_score_loss(yk, np.full(len(yk), yk.mean()))), 4)
    elif yk.nunique() == 2:
        res["auc"] = round(float(roc_auc_score(yk, ak)), 4)   # binary alarm as its own score
    return res


def diagnostics(wf: pd.DataFrame, lab: pd.DataFrame, p: CrashParams) -> dict:
    out = {}
    for name, a, b in p.periods:
        sel = pd.Series((wf.index >= pd.Timestamp(a)) & (wf.index <= pd.Timestamp(b)), index=wf.index)
        # both models are scored on the same days: those where the logistic had a fitted score
        out[name] = {m: evaluate(lab["y"], lab["peak"], wf[al].where(wf["score"].notna()), wf["score"] if m == "logistic" else None, sel)
                     for m, al in (("logistic", "alarm"), ("threshold_rule", "rule_alarm"))}
    return out


# ---- run -----------------------------------------------------------------------------------------------------------
def run(snapshot_dir, p: CrashParams = CrashParams()) -> dict:
    snap = Path(snapshot_dir)
    out = snap / "crash_warning"
    if out.exists():
        raise FileExistsError(f"{out} exists; crash_warning outputs are never overwritten")
    sm = json.loads((snap / "manifest.json").read_text(encoding="utf-8"))
    ret = pd.read_parquet(snap / "returns.parquet", columns=["isin", "trade_date", "ret", "ret_usd", "gap_days"])
    cons = pd.read_parquet(snap / "consensus.parquet", columns=["isin", "trade_date", "close", "volume"])
    panel, info = build_panel(ret, cons, p)
    feat = build_features(panel, p)
    info.update(feat.attrs)
    sig = feat.copy()
    sig["proxy_index"] = (1 + panel.r).cumprod()
    diag = {"proxy": PROXY_LABEL, "not_egx30": True, "crash_definition": p.version, "params": asdict(p), "panel": info,
            "note": "Few independent crash episodes: read counts and Wilson intervals, not point estimates. No significance claimed.",
            "thresholds": {}}
    for drop in p.drops:
        lab = label_crashes(panel.r, drop, p.horizon)
        wf = walk_forward(feat, lab, p)
        tag = f"{int(round(drop * 100))}"
        for c in ("y", "peak"):
            sig[f"{c}_{tag}"] = lab[c]
        for c in wf:
            sig[f"{c}_{tag}"] = wf[c]
        diag["thresholds"][f"drop_{tag}pct"] = diagnostics(wf, lab, p)
    out.mkdir(parents=True)
    sig.to_parquet(out / "signals.parquet")
    (out / "diagnostics.json").write_text(json.dumps(diag, indent=2, default=str), encoding="utf-8")
    files = {n: hashlib.sha256((out / n).read_bytes()).hexdigest() for n in ("signals.parquet", "diagnostics.json")}
    man = {"snapshot_id": sm["snapshot_id"], "snapshot_sha256": sm["snapshot_sha256"], "knowledge_ts": sm["knowledge_ts"],
           "crash_definition": p.version, "proxy": PROXY_LABEL, "params": asdict(p), "output_sha256": files}
    (out / "manifest.json").write_text(json.dumps(man, indent=2, default=str), encoding="utf-8")
    return diag
