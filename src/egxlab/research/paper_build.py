"""One-command reproducible paper compiler (T-150 B17): research snapshot -> Quarto manuscript (HTML + Typst PDF).

Every number in the paper is read from the section outputs of ONE research snapshot into ``results.json``; tables and prose
are functions of that file (never typed by hand, never produced by an LLM). The build refuses missing sections and an
existing output folder, writes booktabs ``.tex`` / ``.html`` tables (maketables), vector figures (matplotlib), a
``MANIFEST.json`` with input hashes, and then runs the portable Quarto. RESEARCH_ONLY: software evidence, not an edge.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path

import numpy as np
import pandas as pd

from egxlab.lakehouse.research_snapshot import PREFIX, _git_head
from egxlab.research.paper_readiness import DISCLOSED_LIMITATIONS, NON_EQUIVALENCE_STATEMENT

QUARTO = Path("C:/Users/mofah/AppData/Local/quarto-1.11.9/bin/quarto.exe")
SPLIT = "2023-10-01"  # before: Yahoo-only history (tier C); the same split the crash and model sections use
PERIODS = {"pre_2023_10": "2000..2023-09 (Yahoo-only)", "from_2023_10": "2023-10..present", "full": "full sample"}
NUMERAIRES = (("ret_nominal", "Nominal EGP"), ("ret_real", "Real EGP (CPI)"), ("ret_usd", "USD"), ("ret_excess", "Excess over T-bill"))
TIERS = ("B", "C")
SECTION_FILES = (
    "manifest.json", "returns.parquet", "consensus.parquet",
    "crash_warning/diagnostics.json", "crash_warning/signals.parquet", "crash_warning/manifest.json",
    "model_lab/trials.jsonl", "factor_rd/trials.jsonl", "lineage/dag.json", "lineage/dvc.json",
    *(f"factors/tier_{t}_excess/{f}" for t in TIERS
      for f in ("coverage.json", "fama_macbeth.json", "sort_summary.json", "sorts.parquet", "manifest.json")),
)
MODEL_FILES = ("summary.json", "manifest.json")
BIB = r"""@article{fama1973, author = {Fama, Eugene F. and MacBeth, James D.}, title = {Risk, Return, and Equilibrium: Empirical Tests}, journal = {Journal of Political Economy}, year = {1973}, volume = {81}, number = {3}, pages = {607--636}, doi = {10.1086/260061}}
@article{neweywest1987, author = {Newey, Whitney K. and West, Kenneth D.}, title = {A Simple, Positive Semi-Definite, Heteroskedasticity and Autocorrelation Consistent Covariance Matrix}, journal = {Econometrica}, year = {1987}, volume = {55}, number = {3}, pages = {703--708}, doi = {10.2307/1913610}}
@article{shanken1992, author = {Shanken, Jay}, title = {On the Estimation of Beta-Pricing Models}, journal = {Review of Financial Studies}, year = {1992}, volume = {5}, number = {1}, pages = {1--33}, doi = {10.1093/rfs/5.1.1}}
@article{dimson1979, author = {Dimson, Elroy}, title = {Risk Measurement When Shares Are Subject to Infrequent Trading}, journal = {Journal of Financial Economics}, year = {1979}, volume = {7}, number = {2}, pages = {197--226}, doi = {10.1016/0304-405X(79)90013-8}}
@article{amihud2002, author = {Amihud, Yakov}, title = {Illiquidity and Stock Returns: Cross-Section and Time-Series Effects}, journal = {Journal of Financial Markets}, year = {2002}, volume = {5}, number = {1}, pages = {31--56}, doi = {10.1016/S1386-4181(01)00024-6}}
@article{lesmond1999, author = {Lesmond, David A. and Ogden, Joseph P. and Trzcinka, Charles A.}, title = {A New Estimate of Transaction Costs}, journal = {Review of Financial Studies}, year = {1999}, volume = {12}, number = {5}, pages = {1113--1141}, doi = {10.1093/rfs/12.5.1113}}
@article{jensen2023, author = {Jensen, Theis Ingerslev and Kelly, Bryan and Pedersen, Lasse Heje}, title = {Is There a Replication Crisis in Finance?}, journal = {Journal of Finance}, year = {2023}, volume = {78}, number = {5}, pages = {2465--2518}, doi = {10.1111/jofi.13249}}
@article{hansen2011, author = {Hansen, Peter R. and Lunde, Asger and Nason, James M.}, title = {The Model Confidence Set}, journal = {Econometrica}, year = {2011}, volume = {79}, number = {2}, pages = {453--497}, doi = {10.3982/ECTA5771}}
@article{hansen2005, author = {Hansen, Peter R.}, title = {A Test for Superior Predictive Ability}, journal = {Journal of Business \& Economic Statistics}, year = {2005}, volume = {23}, number = {4}, pages = {365--380}, doi = {10.1198/073500105000000063}}
@article{bailey2014, author = {Bailey, David H. and {L{\'o}pez de Prado}, Marcos}, title = {The Deflated Sharpe Ratio: Correcting for Selection Bias, Backtest Overfitting, and Non-Normality}, journal = {Journal of Portfolio Management}, year = {2014}, volume = {40}, number = {5}, pages = {94--107}, doi = {10.3905/jpm.2014.40.5.094}}
@article{bailey2017, author = {Bailey, David H. and Borwein, Jonathan M. and {L{\'o}pez de Prado}, Marcos and Zhu, Qiji Jim}, title = {The Probability of Backtest Overfitting}, journal = {Journal of Computational Finance}, year = {2017}, volume = {20}, number = {4}, pages = {39--69}, doi = {10.21314/JCF.2016.322}}
@article{hamilton1989, author = {Hamilton, James D.}, title = {A New Approach to the Economic Analysis of Nonstationary Time Series and the Business Cycle}, journal = {Econometrica}, year = {1989}, volume = {57}, number = {2}, pages = {357--384}, doi = {10.2307/1912559}}
"""


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _jsonl(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def latest_snapshot(home: Path) -> Path:
    snaps = sorted((home / "derived").glob(PREFIX + "*"))
    snaps = [s for s in snaps if s.is_dir()]
    if not snaps:
        raise FileNotFoundError(f"no research snapshot under {home / 'derived'}")
    return snaps[-1]


def model_lab_dir(snap: Path) -> Path | None:
    runs = sorted(p for p in (snap / "model_lab").glob("*") if p.is_dir() and all((p / f).is_file() for f in MODEL_FILES))
    return runs[-1] if runs else None


def missing_sections(snap: Path) -> list[str]:
    miss = [f for f in SECTION_FILES if not (snap / f).is_file()]
    if model_lab_dir(snap) is None:
        miss.append("model_lab/<run>/(" + ", ".join(MODEL_FILES) + ")")
    return miss


def inputs(snap: Path) -> list[Path]:
    lab = model_lab_dir(snap)
    return [snap / f for f in SECTION_FILES] + [lab / f for f in MODEL_FILES]


def collect(snap: Path, home: Path) -> dict:
    """Read every section output of ONE snapshot into the results dict that all tables and prose are built from."""
    man = _json(snap / "manifest.json")
    for t in TIERS:  # a section built from another snapshot would silently mix inputs
        fm = _json(snap / f"factors/tier_{t}_excess/manifest.json")
        if fm["input_snapshot_sha256"] != man["snapshot_sha256"]:
            raise ValueError(f"factors tier {t} were built from a different snapshot")
    crash = _json(snap / "crash_warning/diagnostics.json")
    cap = crash["params"]["max_abs_ret"]
    r = pd.read_parquet(snap / "returns.parquet", columns=["trade_date", "isin", "tier_t", "flags", "rf", "ret_nominal",
                                                          "ret_real", "ret_usd", "ret_excess"])
    cut = pd.Timestamp(SPLIT)
    ok = r["ret_nominal"].abs() <= cap  # same sanity cap as the crash section: splits/data errors are not market moves
    universe = {"rows": int(len(r)), "first_date": str(r["trade_date"].min().date()), "last_date": str(r["trade_date"].max().date()),
                "rows_over_cap_excluded_from_market": int((~ok).sum()), "cap": cap, "periods": {}}
    for p, m in (("pre_2023_10", r["trade_date"] < cut), ("from_2023_10", r["trade_date"] >= cut)):
        g = r[m].groupby("tier_t")["isin"].agg(rows="size", assets="nunique")
        universe["periods"][p] = {t: {"rows": int(x.rows), "assets": int(x.assets), "share": float(x.rows / m.sum())}
                                  for t, x in g.iterrows()}
    tok = r["flags"].astype(str).str.split(",").explode().str.split(":").str[0]
    universe["flags"] = {k: int(v) for k, v in tok[tok != ""].value_counts().items()}
    market = {}
    for p, m in (("pre_2023_10", r["trade_date"] < cut), ("from_2023_10", r["trade_date"] >= cut), ("full", r["trade_date"] == r["trade_date"])):
        d = r[m & ok].groupby("trade_date")[["rf"] + [c for c, _ in NUMERAIRES]].mean()
        market[p] = {}
        for c in ["rf"] + [c for c, _ in NUMERAIRES]:
            s = d[c].dropna()
            market[p][c] = {"n_days": int(len(s)), "ann_mean": _num(s.mean() * 252), "ann_vol": _num(s.std() * np.sqrt(252))}
    factors = {}
    for t in TIERS:
        f = snap / f"factors/tier_{t}_excess"
        factors[t] = {"coverage": _json(f / "coverage.json"), "fama_macbeth": _json(f / "fama_macbeth.json"),
                      "sorts": _json(f / "sort_summary.json"), "manifest": _json(f / "manifest.json")}
    lab = model_lab_dir(snap)
    mtr = _jsonl(snap / "model_lab/trials.jsonl")
    models = {"run": lab.name, "summary": _json(lab / "summary.json"), "manifest": _json(lab / "manifest.json"),
              "n_trials_logged": len(mtr), "family": {t["variant"]: t["params"]["family"] for t in mtr}}
    rd = _jsonl(snap / "factor_rd/trials.jsonl")
    acc = [{"expr": t["expr"], "tier": t["tier"], **{k: (t["oos"] or {}).get(k) for k in
            ("n_months", "mean_ic", "mean_rank_ic", "t_rank_ic", "mean_spread")}} for t in rd if t["status"] == "accepted"]
    status: dict[str, int] = {}
    for t in rd:
        status[t["status"]] = status.get(t["status"], 0) + 1
    exfile = home / "exclusions.jsonl"
    dag = _json(snap / "lineage/dag.json")
    return {
        "snapshot": {k: man[k] for k in ("snapshot_id", "snapshot_sha256", "knowledge_ts", "rule_version", "row_counts",
                                         "code_git_commit")} | {"n_input_batches": len(man["input_batches"]),
                                                                "n_excluded_batches": len(man["excluded_batches"])},
        "universe": universe, "market": market, "factors": factors, "crash": crash, "models": models,
        "factor_rd": {"n_trials": len(rd), "by_status": status, "accepted": acc},
        "exclusions": _jsonl(exfile) if exfile.is_file() else [],
        "lineage": {"n_nodes": len(dag["nodes"]), **_json(snap / "lineage/dvc.json")},
        "limitations": list(DISCLOSED_LIMITATIONS), "non_equivalence": NON_EQUIVALENCE_STATEMENT,
    }


# ---------------------------------------------------------------- formatting and tables

def _num(x):
    return None if np.isnan(x) else float(x)


def _pct(x, d: int = 2) -> str:
    return _f(None if x is None else x * 100, d)


def _f(x, d: int = 4) -> str:
    return "n/a" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{x:.{d}f}"


def _tex(s: str) -> str:
    return re.sub(r"([_&%#$])", r"\\\1", s)


def tables(R: dict) -> dict[str, tuple[str, pd.DataFrame, str]]:
    """name -> (caption, frame of preformatted strings indexed by row label, note)."""
    T: dict[str, tuple[str, pd.DataFrame, str]] = {}
    U = R["universe"]["periods"]
    rows = {}
    for t in ("A", "B", "C"):
        row = {}
        for p in ("pre_2023_10", "from_2023_10"):
            x = U[p].get(t)
            row[f"{PERIODS[p]} rows"] = f"{x['rows']:,}" if x else "0"
            row[f"{PERIODS[p]} share"] = _f(x["share"] * 100 if x else 0.0, 1) + "%"
            row[f"{PERIODS[p]} assets"] = f"{x['assets']}" if x else "0"
        rows[f"Tier {t}"] = row
    T["t1_universe"] = ("Universe by consensus tier and period (return observations)", pd.DataFrame(rows).T,
                        "Tier A: three or more agreeing sources; B: two; C: a single source or an official bar over a disagreement (rule " + R["snapshot"]["rule_version"] + ").")
    rows = {}
    for p in ("pre_2023_10", "from_2023_10", "full"):
        for c, lab in (("rf", "T-bill (daily rate)"), *NUMERAIRES):
            x = R["market"][p][c]
            rows[f"{PERIODS[p]}: {lab}"] = {"Days": f"{x['n_days']:,}", "Mean (ann., %)": _pct(x["ann_mean"]),
                                           "Vol (ann., %)": _pct(x["ann_vol"])}
    T["t2_market"] = ("Equal-weighted proxy market by numeraire (not the EGX30)", pd.DataFrame(rows).T,
                      f"Daily cross-sectional mean over names with data, |nominal return| <= {R['universe']['cap']}; annualised "
                      "with 252 days. No market caps in the snapshot, so no value-weighted market.")
    rows = {}
    for t in TIERS:
        for ch, s in R["factors"][t]["sorts"].items():
            if s.get("months", 0) == 0 or "Q1" not in s:  # no data (fundamentals characteristics)
                continue
            rows[f"{ch} (tier {t})"] = {**{q: _pct(s[q]["mean"]) for q in ("Q1", "Q2", "Q3", "Q4", "Q5")},
                                        "Q5-Q1": _pct(s["Q5-Q1"]["mean"]), "t NW": _f(s["Q5-Q1"]["t_nw"], 2),
                                        "t EWC": _f(s["Q5-Q1"]["t_ewc"], 2), "Months": str(s["months"])}
    T["t3_sorts"] = ("Quintile sorts, monthly mean excess return in % (Q5-Q1 with Newey-West and EWC t)",
                     pd.DataFrame(rows).T, "Characteristics with no data (size, be_me, ope_be, at_gr1) are omitted.")
    rows = {}
    for t in TIERS:
        for ch, v in R["factors"][t]["fama_macbeth"].items():
            if "se" not in v or ch == "joint":  # skips TOO_FEW_MONTHS characteristics, the joint model and Shanken records
                continue
            k = f"z_{ch}"
            sh = R["factors"][t]["fama_macbeth"].get(f"{ch}_shanken")
            rows[f"{ch} (tier {t})"] = {"lambda (%)": _pct(v["lambda"][k], 3), "t NW": _f(v["t"][k], 2),
                                        "p": _f(v["p"][k], 3), "t Shanken": _f(sh["t_shanken"].get(ch), 2) if sh and "t_shanken" in sh else "n/a",
                                        "Periods": str(v["n_periods"]), "Assets": str(v["n_entities"])}
    T["t4_fm"] = ("Fama-MacBeth monthly premia on z-scored characteristics", pd.DataFrame(rows).T,
                  "Shanken t is a separate regression on the raw Dimson beta against the equal-weighted market factor; it exists only for that characteristic.")
    rows = {}
    for dk, per in R["crash"]["thresholds"].items():
        for p, mods in per.items():
            for m, x in mods.items():
                rows[f"{dk} | {p} | {m}"] = {"Ep.": str(x["episodes"]), "Hit": str(x["episodes_caught"]),
                                             "Recall": _f(x["recall"], 3), "Wilson 95%": f"[{_f(x['recall_wilson95'][0], 3)}, {_f(x['recall_wilson95'][1], 3)}]",
                                             "AUC": _f(x["auc"], 3), "Brier": _f(x.get("brier"), 4),
                                             "Brier unc.": _f(x.get("brier_baseline_unconditional"), 4)}
    T["t5_crash"] = ("Crash-warning diagnostics on the equal-weighted proxy (walk-forward)", pd.DataFrame(rows).T,
                     R["crash"]["note"] + " Ep. = crash episodes; Hit = episodes caught; Brier unc. = unconditional-base-rate Brier.")
    full = R["models"]["summary"]["periods"]["full"]
    variants = sorted({v for h in full.values() for v in h["variants"]})
    rows = {}
    for v in variants:
        row = {"Family": R["models"]["family"].get(v, "baseline")}
        for h in sorted(full, key=int):
            row[f"IC h={h}"] = _f(full[h]["variants"].get(v, {}).get("ic"), 4)
        for h in sorted(full, key=int):
            row[f"Sharpe h={h}"] = _f(full[h]["variants"].get(v, {}).get("ls_sharpe_annualised"), 2)
        rows[v] = row
    T["t6_ablation"] = ("TSFM vs factor-rank vs GBM ablation, full sample (rank correlation of forecast with realised excess return)",
                        pd.DataFrame(rows).T, "IC = cross-sectional correlation; Sharpe = annualised long-short Sharpe of the top/bottom ranked.")
    rows = {}
    for p, hs in R["models"]["summary"]["periods"].items():
        for h in sorted(hs, key=int):
            x = hs[h]
            best = max(((v, d["dsr"]) for v, d in x["variants"].items() if d.get("dsr") is not None), key=lambda a: a[1], default=("n/a", None))
            spa = x["spa_vs_zero_mse"]
            rows[f"{p} | h={h}"] = {"PBO": _f(x["pbo"], 3), "SPA p (lower/cons./upper)": "/".join(_f(spa[k], 3) for k in ("lower", "consistent", "upper")),
                                    "MCS(MSE) kept": f"{len(x['mcs_mse']['included'])}", "Max DSR": _f(best[1], 4)}
    T["t7_robust"] = ("Robustness: PBO, SPA vs zero forecast, model confidence set, deflated Sharpe ratio", pd.DataFrame(rows).T,
                      f"DSR deflated over {R['models']['n_trials_logged']} logged trials.")
    rows = {f"{a['expr']} (tier {a['tier']})": {"OOS months": str(a["n_months"]), "Mean IC": _f(a["mean_ic"], 4),
                                                 "Mean rank IC": _f(a["mean_rank_ic"], 4), "t rank IC": _f(a["t_rank_ic"], 2),
                                                 "Mean spread (%)": _pct(a["mean_spread"])}
            for a in R["factor_rd"]["accepted"]} or {"none accepted": {"OOS months": "0"}}
    T["t8_rd"] = (f"Factor R&D: accepted candidates out of {R['factor_rd']['n_trials']} trials", pd.DataFrame(rows).T,
                  "Out-of-sample statistics of the candidates that passed the in-sample screen. By status: " +
                  ", ".join(f"{k} {v}" for k, v in sorted(R["factor_rd"]["by_status"].items())) + ".")
    fl = sorted(R["universe"]["flags"].items(), key=lambda kv: -kv[1])[:12]
    T["t9_flags"] = ("Data-quality flags on return observations (top 12)", pd.DataFrame({"Rows": [f"{v:,}" for _, v in fl]}, index=[k for k, _ in fl]),
                     "A row can carry several flags.")
    return T


def write_tables(R: dict, out: Path) -> dict[str, tuple[str, str]]:
    """Write tables/<name>.tex (booktabs) and .html; return name -> (typst, html) sources for the manuscript."""
    from maketables import MTable

    (out / "tables").mkdir()
    src = {}
    for name, (cap, df, note) in tables(R).items():
        tex = MTable(df.map(_tex).rename(columns=_tex).rename(index=_tex), caption=_tex(cap), notes=_tex(note)).make(type="tex")
        html = MTable(df, caption=cap, notes=note).make(type="html")
        html = re.sub(r'id="[A-Za-z]+"', f'id="{name}"', html)
        html = re.sub(r"#[A-Za-z]{10}\b", "#" + name, html)  # great_tables draws a random id; make the file deterministic
        typst = MTable(df, caption=cap, notes=note).make(type="typst")
        (out / "tables" / f"{name}.tex").write_text(tex, encoding="utf-8")
        (out / "tables" / f"{name}.html").write_text(html, encoding="utf-8")
        src[name] = (typst, f"<p><b>{cap}</b></p>\n{html}")
    return src


# ---------------------------------------------------------------- figures

def write_figures(snap: Path, R: dict, out: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    (out / "figures").mkdir()

    def save(fig, name):
        fig.tight_layout()
        fig.savefig(out / "figures" / f"{name}.pdf", metadata={"CreationDate": None, "ModDate": None, "Producer": None})
        fig.savefig(out / "figures" / f"{name}.svg", metadata={"Date": None})
        plt.close(fig)

    sc = pd.read_parquet(snap / "factors/tier_C_excess/sorts.parquet")
    sc["trade_date"] = pd.to_datetime(sc["trade_date"])
    fig, ax = plt.subplots(figsize=(7, 3.6))
    for ch, g in sc.groupby("characteristic"):
        g = g.sort_values("trade_date").dropna(subset=["Q5-Q1"])
        if len(g):
            ax.plot(g["trade_date"], g["Q5-Q1"].cumsum() * 100, label=ch, lw=1)
    ax.set(ylabel="cumulative sum of monthly Q5-Q1 excess return (%)", title="Factor portfolios, tier C")
    ax.legend(fontsize=6, ncol=2)
    save(fig, "cumulative_factors")
    s = R["factors"]["C"]["sorts"]
    chars = [c for c, v in s.items() if v.get("months", 0) > 0 and "Q1" in v]
    fig, ax = plt.subplots(figsize=(7, 3.6))
    for i, q in enumerate(("Q1", "Q2", "Q3", "Q4", "Q5")):
        ax.bar(np.arange(len(chars)) + i * 0.16, [np.nan if s[c][q]["mean"] is None else s[c][q]["mean"] * 100 for c in chars], 0.16, label=q)
    ax.set_xticks(np.arange(len(chars)) + 0.32, chars, rotation=30, ha="right", fontsize=7)
    ax.set(ylabel="mean monthly excess return (%)", title="Quintile means, tier C")
    ax.legend(fontsize=6, ncol=5)
    save(fig, "quantile_spreads")
    sg = pd.read_parquet(snap / "crash_warning/signals.parquet")
    sg.index = pd.to_datetime(sg.index)
    fig, ax = plt.subplots(figsize=(7, 3.6))
    ax.plot(sg.index, sg["proxy_index"], lw=0.8, color="k")
    ax.set_yscale("log")
    ax.set(ylabel="LAKEHOUSE_EW_PROXY (log, not EGX30)", title="Crash signal (15% drop) vs proxy index")
    al = sg[sg["alarm_15"] == 1]
    ax.scatter(al.index, al["proxy_index"], s=4, color="r", label="logistic alarm", zorder=3)
    ax2 = ax.twinx()
    ax2.plot(sg.index, sg["score_15"], lw=0.4, color="tab:blue", alpha=0.6)
    ax2.set_ylabel("walk-forward score")
    ax.legend(fontsize=6, loc="upper left")
    save(fig, "crash_signal")
    full = R["models"]["summary"]["periods"]["full"]
    hs = sorted(full, key=int)
    names = [v for v in sorted({v for h in hs for v in full[h]["variants"]}) if any(full[h]["variants"][v].get("ic") is not None for h in hs if v in full[h]["variants"])]
    fig, ax = plt.subplots(figsize=(7, 3.6))
    for i, h in enumerate(hs):
        ax.bar(np.arange(len(names)) + i * 0.27, [full[h]["variants"].get(v, {}).get("ic") or 0 for v in names], 0.27, label=f"h={h}")
    ax.set_xticks(np.arange(len(names)) + 0.27, names, rotation=45, ha="right", fontsize=5)
    ax.set(ylabel="IC", title="Model lab: IC by horizon (full sample)")
    ax.legend(fontsize=6)
    save(fig, "model_ic")


# ---------------------------------------------------------------- manuscript text

def _sig(t) -> str:
    return "n/a" if t is None else ("|t| >= 2" if abs(t) >= 2 else "|t| < 2")


def prose(R: dict, t: dict, commit: str) -> str:
    S, C = R["snapshot"], R["crash"]
    cov = {k: R["factors"][k]["coverage"] for k in TIERS}
    ex = "\n".join(f"- batch `{e['batch_id']}` ({e['excluded_at'][:10]}): {e['reason']}" for e in R["exclusions"]) or "- none recorded."
    sorts_c = R["factors"]["C"]["sorts"]
    head = []
    for ch, s in sorts_c.items():
        if s.get("months", 0) > 0 and "Q5-Q1" in s:
            head.append(f"- {ch}: Q5-Q1 mean {_pct(s['Q5-Q1']['mean'])}% per month, t NW {_f(s['Q5-Q1']['t_nw'], 2)} ({_sig(s['Q5-Q1']['t_nw'])}), {s['months']} months.")
    (pk0, pk1) = [x[0] for x in C["params"]["periods"]]
    p = C["thresholds"][f"drop_{int(C['params']['drops'][0] * 100)}pct"]
    pre, post = p[pk0]["logistic"], p[pk1]["logistic"]
    spa_min = min(x["spa_vs_zero_mse"]["consistent"] for hs in R["models"]["summary"]["periods"].values() for x in hs.values())
    ms = R["models"]["summary"]["periods"]["full"]
    hz = sorted(ms, key=int)
    mrows = "\n".join(f"- horizon {h}: PBO {_f(ms[h]['pbo'], 3)}, SPA vs zero forecast p {_f(ms[h]['spa_vs_zero_mse']['consistent'], 3)} (consistent)." for h in hz)

    def block(name):
        typ, html = t[name]
        return (f"\n::: {{.content-visible when-format=\"typst\"}}\n```{{=typst}}\n{typ}\n```\n:::\n\n"
                f"::: {{.content-visible when-format=\"html\"}}\n```{{=html}}\n{html}\n```\n:::\n")

    def fig(name, cap):
        return f"\n![{cap}](figures/{name}.svg){{#fig-{name}}}\n"

    p_pre = pk0
    return f"""---
title: "Equity factors, crash warning and forecasting models on the Egyptian Exchange: a reproducible research snapshot"
subtitle: "RESEARCH_ONLY. Software evidence, not investment validation."
bibliography: references.bib
---

**Provenance.** Snapshot `{S['snapshot_id']}` (sha256 `{S['snapshot_sha256']}`), knowledge time {S['knowledge_ts']},
consensus rule {S['rule_version']}, built from {S['n_input_batches']} input batches ({S['n_excluded_batches']} batches excluded).
Paper commit `{commit}`. Every number below is read from `results.json`, which is generated from that snapshot.

**Evidence status.** {NON_EQUIVALENCE_STATEMENT}

# Abstract

This paper reports, for one frozen research snapshot of EGX daily bars
({R['universe']['rows']:,} return observations, {R['universe']['first_date']} to {R['universe']['last_date']}), cross-sectional factor
sorts and Fama-MacBeth regressions [@fama1973], a walk-forward crash-warning diagnostic, a sealed model-lab comparison of
time-series foundation models, factor ranks and gradient boosting, and the multiple-testing statistics that qualify them.

# Data

Prices come from consensus tiers A (three or more agreeing sources), B (two) and C (a single source, mostly Yahoo history) under rule
{S['rule_version']}; see Table 1. Returns are shown in nominal EGP, real EGP, USD and in excess of the Egyptian T-bill; the excess
numeraire is the one used for factors and models. Before 2023-10 the history is Yahoo-only (tier C); the paper
therefore reports sub-periods separately.
{block('t1_universe')}
{block('t2_market')}

# Methods

Characteristics are 12-1 momentum, 1-0 reversal, 252-day realised volatility, the share of zero-trade days [@lesmond1999],
the Amihud illiquidity ratio [@amihud2002], a Dimson beta [@dimson1979] and an FX beta, in the style of @jensen2023.
Stocks are sorted into quintiles each month; the Q5-Q1 spread is tested with Newey-West [@neweywest1987] and EWC t-statistics.
Fama-MacBeth premia use Newey-West standard errors, with a Shanken correction [@shanken1992] where available. The crash-warning
section uses a filtered two-state Markov regime probability [@hamilton1989] among its features. Forecast models are compared with
the model confidence set [@hansen2011], a superior-predictive-ability test [@hansen2005], the deflated Sharpe ratio [@bailey2014]
and the probability of backtest overfitting [@bailey2017].

# Results

## Factor sorts and premia

Characteristic coverage: tier B has {cov['B']['rows']:,} stock-months ({cov['B']['months']} months, {cov['B']['assets']} assets); tier C has
{cov['C']['rows']:,} ({cov['C']['months']} months, {cov['C']['assets']} assets).
{block('t3_sorts')}
{block('t4_fm')}

Tier C Q5-Q1 summary:

{chr(10).join(head)}
{fig('cumulative_factors', 'Cumulative factor portfolios (tier C).')}
{fig('quantile_spreads', 'Quintile mean returns (tier C).')}

## Crash warning

Proxy: `{C['proxy']}` (not the EGX30: {str(C['not_egx30']).lower()}). {C['note']} For a {int(C['params']['drops'][0] * 100)}% drawdown within
{C['params']['horizon']} sessions, the logistic warning in {p_pre} caught {pre['episodes_caught']} of {pre['episodes']} episodes
(recall {_f(pre['recall'], 3)}, AUC {_f(pre['auc'], 3)}); from 2023-10 it caught {post['episodes_caught']} of {post['episodes']}
(recall {_f(post['recall'], 3)}).
{block('t5_crash')}
{fig('crash_signal', 'Crash signal versus the proxy index.')}

## Model lab

Run `{R['models']['run']}`, {R['models']['summary']['n_trials']} trials, label {R['models']['summary']['label']}.
{block('t6_ablation')}
{fig('model_ic', 'Information coefficient by horizon and model (full sample).')}

## Robustness and multiple testing

{mrows}
{block('t7_robust')}
{block('t8_rd')}

# Data quality and exclusions

{block('t9_flags')}
Excluded batches (append-only exclusions log):

{ex}

Return observations above the sanity cap of {R['universe']['cap']} in absolute nominal return are left out of the proxy market
({R['universe']['rows_over_cap_excluded_from_market']:,} rows).

# Limitations

- **Tier coverage.** Tier C holds {_f(R['universe']['periods']['pre_2023_10'].get('C', {}).get('share', 0) * 100, 1)}% of observations before 2023-10 and
  {_f(R['universe']['periods']['from_2023_10'].get('C', {}).get('share', 0) * 100, 1)}% since; tier B factor results rest on only {cov['B']['months']} months.
- **Yahoo-only before 2023-10.** The pre-2023-10 history has one source; vendor revisions are not dated
  (snapshot note: vendor_revisions_dated = false), and delisting returns are not in the snapshot (survivorship).
- **Proxy market.** The market is an equal-weighted proxy of the snapshot universe, not the EGX30 (not in the lake); there is no
  value-weighted market because the snapshot has no market capitalisation.
- **Empty fundamentals factors.** size, be_me, ope_be and at_gr1 have no observations; no fundamentals factor is evaluated.
- **Null crash and model results.** Crash episodes are few (see the Wilson intervals; post-2023-10 logistic recall is {_f(post['recall'], 3)}
  on {post['episodes']} episodes). The smallest SPA p-value (consistent) of any model set against the zero forecast, over all periods and
  horizons, is {_f(spa_min, 3)}. Where a result is null it is reported as found, and no skill is claimed.
- **Owner-supplied assumptions.** Fees (`owner-flat-egp2`, EGP 2 per executed order, OWNER_MODEL) and execution rules are the owner's modelling
  assumptions, not verified exchange or broker tariffs; they are not applied to the signal statistics above.
- **Exclusions.** The batches listed above are excluded from the snapshot and so from every result.
{chr(10).join('- ' + x for x in R['limitations'])}

# References

::: {{#refs}}
:::
"""


QUARTO_YML = """project:
  type: manuscript
manuscript:
  article: index.qmd
format:
  html:
    theme: cosmo
    include-after-body: footer.html
  typst:
    include-in-header: footer.typ
    papersize: a4
"""


class RenderError(RuntimeError):
    """Quarto failed; the folder is kept so render.log survives."""


def render(out: Path, quarto: Path) -> dict:
    """Run quarto (html + typst pdf); return tool versions. Fails loudly, keeping stdout/stderr in render.log."""
    q = str(quarto)
    ver = {"quarto": subprocess.run([q, "--version"], capture_output=True, text=True).stdout.strip(),
           "typst": (lambda r: (r.stdout + r.stderr).strip())(subprocess.run([q, "typst", "--version"], capture_output=True, text=True))}
    # Rendered from a short temp copy: Quarto's Sass compile fails ("Cannot open file vendor/rfs") under the long snapshot path.
    tmp = Path(tempfile.mkdtemp(prefix="qr"))
    try:
        shutil.copytree(out, tmp / "p")
        r = subprocess.run([q, "render"], cwd=tmp / "p", capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode == 0:
            shutil.copytree(tmp / "p" / "_manuscript", out / "_manuscript")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    (out / "render.log").write_text(f"returncode {r.returncode}\n--- stdout\n{r.stdout}\n--- stderr\n{r.stderr}", encoding="utf-8")
    if r.returncode != 0:
        raise RenderError(f"quarto render failed ({r.returncode}); see {out / 'render.log'}\n{r.stderr[-1500:]}")
    return ver


def _versions() -> dict:
    out = {}
    for p in ("maketables", "great-tables", "matplotlib", "pandas", "numpy"):
        try:
            out[p] = metadata.version(p)
        except metadata.PackageNotFoundError:
            out[p] = None
    return out


def build(home: Path | str, snapshot: Path | str | None = None, out: Path | str | None = None,
          quarto: Path | str | None = None, run_render: bool = True) -> Path:
    home = Path(home)
    snap = Path(snapshot) if snapshot else latest_snapshot(home)
    miss = missing_sections(snap)
    if miss:
        raise FileNotFoundError(f"snapshot {snap.name} is missing required section outputs: {miss}")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = Path(out) if out else snap / "paper" / stamp
    if out.exists():
        raise FileExistsError(f"refusing to overwrite {out}")
    R = collect(snap, home)
    out.mkdir(parents=True)
    try:
        return _write(R, snap, home, out, quarto, run_render)
    except RenderError:
        raise
    except BaseException:  # never leave a half-written paper behind: the next run would refuse the folder
        shutil.rmtree(out, ignore_errors=True)
        raise


def _write(R: dict, snap: Path, home: Path, out: Path, quarto, run_render: bool) -> Path:
    commit = _git_head() or "unknown"
    sha = R["snapshot"]["snapshot_sha256"]
    (out / "results.json").write_text(json.dumps(R, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    src = write_tables(R, out)
    write_figures(snap, R, out)
    (out / "references.bib").write_text(BIB, encoding="utf-8")
    (out / "_quarto.yml").write_text(QUARTO_YML, encoding="utf-8")
    (out / "index.qmd").write_text(prose(R, src, commit), encoding="utf-8")
    foot = f"snapshot_sha256 {sha} | commit {commit}"
    (out / "footer.html").write_text(f'<footer><p style="font-size:70%;text-align:center">{foot}</p></footer>\n', encoding="utf-8")
    (out / "footer.typ").write_text(f'#set page(footer: align(center, text(size: 7pt)[{foot}]))\n', encoding="utf-8")
    files = sorted(p for p in out.rglob("*") if p.is_file())
    h = hashlib.sha256()
    for p in files:
        h.update(p.relative_to(out).as_posix().encode() + b"\0" + _sha(p).encode() + b"\n")
    manifest = {"snapshot_sha256": sha, "snapshot_id": R["snapshot"]["snapshot_id"], "git_commit": commit,
                "inputs": {p.relative_to(snap).as_posix(): _sha(p) for p in inputs(snap)},
                "exclusions_jsonl_sha256": _sha(home / "exclusions.jsonl") if (home / "exclusions.jsonl").is_file() else None,
                "packages": _versions(), "paper_files": {p.relative_to(out).as_posix(): _sha(p) for p in files},
                "paper_sha256": h.hexdigest()}
    if run_render:
        q = Path(quarto) if quarto else (QUARTO if QUARTO.is_file() else Path(shutil.which("quarto") or "quarto"))
        manifest["tools"] = render(out, q)
        manifest["rendered"] = {p.relative_to(out).as_posix(): _sha(p) for p in sorted((out / "_manuscript").glob("index.*"))}
    (out / "MANIFEST.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return out
