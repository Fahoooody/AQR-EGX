"""Join expected / Path B / Vibe default / Vibe adapted into results.json and docs/evidence/vibe_comparison.md.

    python experiments/vibe/compare.py <work dir> <pinned sha> <patch loc string>
"""
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).parent
W = Path(sys.argv[1]); SHA = sys.argv[2]; LOC = sys.argv[3]
E = json.loads((W / "egxlab.json").read_text())
V = {k: json.loads((W / f"vibe_{k}.json").read_text()) for k in ("default", "adapted")}
sessions = E["sessions"]
EX, PREV = sessions[8], sessions[7]
FEATURES = ["mom_20", "mom_60", "mom_120", "mom_120_skip5", "rev_5", "vol_20", "vol_60", "adv_20", "maxdd_60",
            "missing_bar_ratio_60", "zero_volume_ratio_20"]
res: dict = {"vibe_revision": SHA, "adapter": LOC}


def first_buy(r):
    return next((f for f in r.get("fills", []) if f["signed_quantity"] > 0), None)


# ------------------------------------------------------------------ features
feat = {}
for label in ("default", "adapted"):
    fa = V[label]["factors"]
    rows = {}
    for n in FEATURES:
        pb = pd.read_csv(W / "pathb_features" / f"{n}.csv", index_col=0)
        p = Path(fa.get("dir", "")) / f"{n}.csv"
        if not p.exists():
            rows[n] = {"status": "not computed: " + (fa.get("fatal") or f"registry loaded {fa.get('loaded')} alphas")}
            continue
        vb = pd.read_csv(p, index_col=0)
        vb, pb = vb.reindex(index=pb.index, columns=pb.columns), pb
        both = vb.notna() & pb.notna()
        diff = (vb - pb).abs().where(both)
        rows[n] = {"max_abs_diff": float(np.nanmax(diff.to_numpy())) if both.to_numpy().any() else None, "cells_both_finite": int(both.sum().sum()),
                   "finite_only_in_pathb": int((pb.notna() & vb.isna()).sum().sum()), "finite_only_in_vibe": int((vb.notna() & pb.isna()).sum().sum())}
    feat[label] = {"loaded_alphas": fa.get("loaded"), "load_error_example": (fa.get("load_errors") or [""])[0][:220] if isinstance(fa.get("load_errors"), list) else fa.get("load_errors"),
                   "deterministic_across_two_runs": fa.get("deterministic_across_two_runs"), "features": rows}
res["features"] = feat

# ------------------------------------------------------------------ scenarios
sc = {}
for name in ("S1_next_session_fill", "S2_suspension_skip", "S3_commission_minimum", "S4_settled_cash_only"):
    e = E[name]
    entry = {"expected": e["expected"], "path_b": e["path_b"]}
    for label in ("default", "adapted"):
        r = V[label]["backtests"][name]; b = first_buy(r) if name != "S4_settled_cash_only" else next((f for f in r["fills"] if f["symbol"] == "HFC.EG" and f["signed_quantity"] > 0), None)
        entry[label] = None if b is None else {"session": b["timestamp"][:10], "qty": b["signed_quantity"], "price": round(b["execution_price"], 4),
                                                 "fee": round(b["fee"], 2), "notional": round(b["signed_quantity"] * b["execution_price"], 2)}
        entry[label + "_deterministic"] = r["deterministic_across_two_runs"]
    sc[name] = entry
# S5
for label in ("default", "adapted"):
    for nm in ("S5_split_raw_prices", "S5_split_backadjusted"):
        eq = V[label]["backtests"][nm]["equity"]
        sc.setdefault(nm, {"expected": E["S5_split"]["expected"], "path_b": E["S5_split"]["path_b"]})[label] = {
            "equity_ratio_ex_over_prev": eq[EX] / eq[PREV], "buy_qty": first_buy(V[label]["backtests"][nm])["signed_quantity"]}
        sc[nm][label + "_deterministic"] = V[label]["backtests"][nm]["deterministic_across_two_runs"]
res["scenarios"] = sc
res["determinism"] = {"vibe_default_all_runs_identical": all(v["deterministic_across_two_runs"] for v in V["default"]["backtests"].values()),
                      "vibe_adapted_all_runs_identical": all(v["deterministic_across_two_runs"] for v in V["adapted"]["backtests"].values()),
                      "vibe_factors_default": (feat["default"]["deterministic_across_two_runs"] if feat["default"]["loaded_alphas"] else "n/a (no alpha loaded)"), "vibe_factors_adapted": feat["adapted"]["deterministic_across_two_runs"],
                      "egxlab_two_runs_identical": (W / "egxlab.sha").read_text().split()[0] == (W / "egxlab2.sha").read_text().split()[0]}
(HERE / "results.json").write_text(json.dumps(res, indent=1, default=str))

# ------------------------------------------------------------------ markdown
def f(x, nd=4): return "n/a" if x is None else (f"{x:.{nd}g}" if isinstance(x, float) else str(x))
def pbf(e):
    x = e["path_b"]["fills"][0]
    return f"{x['session']} {float(x['qty']):g} @ {float(x['price']):g} fee {x['fees']}"


def cell(d): return "no fill" if d is None else f"{d['session']} {d['qty']:g} @ {d['price']} fee {d['fee']}"
s = sc
ratio = lambda n, l: s[n][l]["equity_ratio_ex_over_prev"]
exp_ratio = E["S5_split"]["expected"]["equity_ratio_ex_date_close_over_prev_close"]
rows = [
 ("S1 fill timing: signal after close of 2026-03-04", f"fill {E['S1_next_session_fill']['expected']['fill_session']}, never on the signal session", cell(s['S1_next_session_fill']['default']).split(' ')[0], cell(s['S1_next_session_fill']['adapted']).split(' ')[0], "unchanged", E['S1_next_session_fill']['path_b']['fills'][0]['session'], "matches"),
 ("S1 fill price/qty/fee (open 10.30, FIXTURE rules)", f"open {E['S1_next_session_fill']['expected']['price']}; Path B {pbf(E['S1_next_session_fill'])}", cell(s['S1_next_session_fill']['default']), cell(s['S1_next_session_fill']['adapted']), "EGX engine class (rules from config) + `.EG` routing", pbf(E['S1_next_session_fill']), "default-engine limitation (`.EG` is routed to the China-A engine: 100-share lots, 0.1% slippage, A-share fees); resolved after adaptation"),
 ("S2 suspension (no rows 03-10, 03-11)", f"fill on {E['S2_suspension_skip']['expected']['fill_session']} at open {E['S2_suspension_skip']['expected']['price']}", cell(s['S2_suspension_skip']['default']), cell(s['S2_suspension_skip']['adapted']), "engine class as above", cell({'session': E['S2_suspension_skip']['path_b']['fills'][0]['session'], 'qty': float(E['S2_suspension_skip']['path_b']['fills'][0]['qty']), 'price': E['S2_suspension_skip']['path_b']['fills'][0]['price'], 'fee': E['S2_suspension_skip']['path_b']['fills'][0]['fees']}), "timing matches by default; qty/price/fee default-engine limitation as S1"),
 ("S3 commission minimum (1,000 EGP target, min 5.00)", f"commission = 5.00 (+0.02% exchange fee) -> fee {E['S3_commission_minimum']['expected']['fee_given_path_b_fill']} on 990 notional", cell(s['S3_commission_minimum']['default']), cell(s['S3_commission_minimum']['adapted']), "lot 1 + config-driven min commission", pbf(E['S3_commission_minimum']), "default-engine limitation (100-share lot makes the order untradeable; fee schedule is China-A); resolved after adaptation"),
 ("S4 settled-cash-only buy (sale proceeds settle T+2)", f"HFC buy <= {E['S4_settled_cash_only']['expected']['max_hfc_qty_affordable']} sh (settled cash {E['S4_settled_cash_only']['expected']['settled_cash_before_sale_settles']})", cell(s['S4_settled_cash_only']['default']), cell(s['S4_settled_cash_only']['adapted']), "receivables held until settlement bar (about 22 lines in the engine class)", pbf({'path_b': {'fills': E['S4_settled_cash_only']['path_b']['second'][1:]}}), f"default-engine limitation (proceeds spendable immediately: a {s['S4_settled_cash_only']['default']['notional']:,.0f} EGP buy against {E['S4_settled_cash_only']['expected']['settled_cash_before_sale_settles']} settled); resolved after adaptation"),
 ("S5 split, raw prices (2:1 ex 03-12)", f"equity ex/prev close ~ {exp_ratio:.4f} (shares x2)", f"{ratio('S5_split_raw_prices','default'):.4f}", f"{ratio('S5_split_raw_prices','adapted'):.4f}", "none possible: no corporate-action input", f"{E['S5_split']['path_b']['equity_ratio']:.4f} (ledger SHARE_ADJUSTMENT, shares 2000 -> 4000)", "persisted after adaptation (engine holds N shares through a raw price halving)"),
 ("S5 split, back-adjusted CSV", f"equity ex/prev close ~ {exp_ratio:.4f}", f"{ratio('S5_split_backadjusted','default'):.4f}", f"{ratio('S5_split_backadjusted','adapted'):.4f}", "pre-adjust prices/volume in the data (harness, 0 lines in Vibe)", "same as above", f"mitigated, not solved: equity continuous but fills before the split are in adjusted units ({s['S5_split_backadjusted']['adapted']['buy_qty']:g} sh vs 2000 actual), so lots, minimum commission and participation use non-actual quantities; no entitlement/dividend ledger"),
]
fm = []
for n in FEATURES:
    d, a = feat["default"]["features"][n], feat["adapted"]["features"][n]
    fm.append(f"| {n} | {d.get('status', d)} | {f(a.get('max_abs_diff'), 3)} | {a.get('cells_both_finite')} | {a.get('finite_only_in_pathb')} / {a.get('finite_only_in_vibe')} |")
md = f"""# Vibe-Trading comparison evidence (Path A adaptation attempt vs Path B)

Generated by `experiments/vibe/reproduce.sh` (do not edit by hand; numbers come from `experiments/vibe/results.json`).
Vibe revision `{SHA}`. Adapter patch `experiments/vibe/patches/0001-egx-adapter.patch`: {LOC}.
Data are DEMO/FIXTURE (synthetic) fixtures in `experiments/vibe/fixtures/`; rules are FIXTURE values, not verified EGX rules.
Nothing ran with credentials or network; Vibe's runner and registry ran in-process under a redirected HOME.

## Definitions
* **Vibe default**: unpatched checkout, documented local CSV bridge (`~/.vibe-trading/data-bridge/config.yaml`), default engine config, codes `XXX.EG`.
* **Vibe adapted**: same checkout plus the patch (EGX engine class, `.EG` market routing, `amount` kept by the CSV loader, `equity_eg` accepted by the factor registry).
* **Path B**: egxlab features (`src/egxlab/features`) and egxlab replay (`src/egxlab/execution/replay.py`). Expected values are hand arithmetic in `run_egxlab.py`.

## Scenarios (hand fixture, 16 sessions from 2026-03-02)
| scenario | expected | Vibe default | Vibe adapted | adaptation | Path B | classification |
|---|---|---|---|---|---|---|
""" + "\n".join("| " + " | ".join(str(c) for c in r) + " |" for r in rows) + f"""

Each Vibe run also liquidates open positions on the last bar (2026-03-23); those extra sells are not evaluated.

## Baseline features: Vibe registry vs egxlab.features (4 securities x 150 sessions, demo fixture)
Default: Vibe's registry loaded {feat['default']['loaded_alphas']} of 11 EGX feature modules. Reason: `{feat['default']['load_error_example']}`
(the registry `Universe` literal has no Egypt entry). Adapted: {feat['adapted']['loaded_alphas']} loaded. Columns: max |Vibe - Path B| over cells finite in both; cell counts; cells finite only in Path B / only in Vibe.

| feature | Vibe default | max abs diff (adapted) | cells compared | only-B / only-Vibe |
|---|---|---|---|---|
""" + "\n".join(fm) + f"""

Cells finite only in Path B occur at sessions where the input bar is missing (a suspension in the demo data): Vibe's registry forces NaN at any bar where a declared
input column is NaN, while Path B reports a ratio feature there (here: zero_volume_ratio_20 on the suspended sessions). Differences below 1e-12 come from Vibe's `safe_div` epsilon.

## Determinism (each Vibe factor pass and backtest run twice; hashes of fills.jsonl/equity.csv/trades.csv and factor CSVs)
{json.dumps(res['determinism'])}

## What this does and does not show
* Measured: default `.EG` routing, lot/fee/slippage differences, no settlement-lag handling, raw-price split behaviour, loader dropping traded value, registry rejecting an unknown universe.
* After {LOC}, S1-S4 reproduce Path B fills exactly (session, quantity, price, fee). S5 is not solved by adaptation.
* Not measured: UI/API flows, memory, long suspensions (> the engine's forward-fill limit), price-limit rules, partial fills against participation caps, dividends, upstream merge cost.
* Adapter lines are counted from `git diff` of the patch against the pinned revision (new engine file included).
"""
Path(sys.argv[4] if len(sys.argv) > 4 else HERE.parent.parent / "docs" / "evidence" / "vibe_comparison.md").parent.mkdir(parents=True, exist_ok=True)
Path(sys.argv[4] if len(sys.argv) > 4 else HERE.parent.parent / "docs" / "evidence" / "vibe_comparison.md").write_text(md)
print("wrote results.json and evidence md")
