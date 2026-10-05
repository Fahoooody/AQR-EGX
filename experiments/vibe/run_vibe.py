"""Drive Vibe-Trading's own loader, factor registry and backtest runner on the fixtures. Run with the Vibe venv:

    <venv>/bin/python experiments/vibe/run_vibe.py --checkout <vibe checkout> --label default|adapted --work <dir> --out <json>

No network, no API keys: HOME is redirected to the work dir, the local CSV bridge is the only data source.
Each factor pass and each backtest is executed twice; output hashes are compared (determinism).
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pandas as pd
import yaml

HERE = Path(__file__).resolve().parent
FIX = HERE / "fixtures"
ap = argparse.ArgumentParser()
ap.add_argument("--checkout", required=True); ap.add_argument("--label", required=True)
ap.add_argument("--work", required=True); ap.add_argument("--out", required=True)
a = ap.parse_args()
CK = Path(a.checkout).resolve() / "agent"
WORK = Path(a.work).resolve() / a.label
WORK.mkdir(parents=True, exist_ok=True)
HOME = WORK / "home"
os.environ["HOME"] = str(HOME)
os.environ["VIBE_TRADING_ALLOWED_RUN_ROOTS"] = str(WORK)
sys.path.insert(0, str(CK)); os.chdir(CK)
RULES = json.loads((FIX / "hand_rules.json").read_text())


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:16]


def write_sources(tag: str, bars: pd.DataFrame, adjust_split: bool = False) -> Path:
    """Per-symbol CSVs + the documented ~/.vibe-trading/data-bridge/config.yaml."""
    d = WORK / "csv" / tag; d.mkdir(parents=True, exist_ok=True)
    entries = []
    for sec, g in bars.groupby("security_id"):
        g = g.copy()
        if adjust_split and sec == "HFC":                    # back-adjust before the 2:1 ex-date
            ex = pd.read_csv(FIX / "hand_corporate_actions.csv")["ex_date"].iloc[0]
            m = g["session"] < ex
            for c in ("open", "high", "low", "close"):
                g.loc[m, c] = g.loc[m, c] / 2
            g.loc[m, "volume"] = g.loc[m, "volume"] * 2
        g = g.rename(columns={"session": "date"})[["date", "open", "high", "low", "close", "volume", "value_traded"]]
        p = d / f"{sec}.csv"; g.to_csv(p, index=False)
        entries.append({"symbol": f"{sec}.EG", "type": "csv", "path": str(p)})
    cfgdir = HOME / ".vibe-trading" / "data-bridge"; cfgdir.mkdir(parents=True, exist_ok=True)
    (cfgdir / "config.yaml").write_text(yaml.safe_dump({"sources": entries}))
    return d


result: dict = {"label": a.label, "checkout": str(CK.parent)}
# ----------------------------------------------------------------------------- (a) factors
def factors_pass(tag: str) -> dict:
    demo = pd.read_csv(FIX / "demo_bars.csv")
    write_sources("demo", demo)
    import importlib
    for m in [m for m in sys.modules if m.startswith(("backtest.loaders.local_loader", "src.factors.zoo"))]:
        sys.modules.pop(m)
    from backtest.loaders.local_loader import DataLoader
    from backtest.runner import _build_price_panel
    from src.factors.registry import Registry
    codes = [f"{s}.EG" for s in sorted(demo.security_id.unique())]
    data_map = DataLoader().fetch(codes, "2024-01-01", "2026-12-31", interval="1D")
    panel = _build_price_panel(data_map)
    reg = Registry(zoo_root=HERE / "vibe_zoo")
    health = reg.health()
    out_dir = WORK / f"factors_{tag}"; out_dir.mkdir(exist_ok=True)
    info = {"loaded": len(reg.list()), "load_errors": [str(e) for e in health.get("errors", [])][:3] if isinstance(health, dict) else str(health)[:300],
            "panel_columns": sorted(panel), "compute_errors": {}, "hashes": {}}
    for aid in reg.list():
        try:
            df = reg.compute(aid, panel)
        except Exception as exc:                                  # record, do not hide
            info["compute_errors"][aid] = f"{type(exc).__name__}: {exc}"[:200]
            continue
        df.columns = [c.replace(".EG", "") for c in df.columns]
        df.index = pd.to_datetime(df.index).date
        df.to_csv(out_dir / f"{aid.replace('egx_', '')}.csv")
        info["hashes"][aid] = sha(out_dir / f"{aid.replace('egx_', '')}.csv")
    return info

try:
    f1, f2 = factors_pass("run1"), factors_pass("run2")
    result["factors"] = {**f1, "deterministic_across_two_runs": f1["hashes"] == f2["hashes"] and bool(f1["hashes"]),
                         "dir": str(WORK / "factors_run1")}
except Exception as exc:
    result["factors"] = {"fatal": f"{type(exc).__name__}: {exc}"[:400]}

# ----------------------------------------------------------------------------- (b) backtests
SIGNAL = '''import pandas as pd

class SignalEngine:
    SCHED = {sched}

    def generate(self, data_map):
        out = {{}}
        for code, df in data_map.items():
            s = pd.Series(0.0, index=df.index)
            pts = self.SCHED.get(code.split(".")[0], [])
            dates = pd.to_datetime([p[0] for p in pts])
            for i, d0 in enumerate(dates):
                end = dates[i + 1] if i + 1 < len(dates) else None
                m = (df.index > d0) | (df.index == d0)
                if end is not None:
                    m = m & (df.index < end)
                s[m] = float(pts[i][1])
            out[code] = s
        return out
'''
RUNNER = "import sys; from pathlib import Path; from backtest.runner import main; main(Path(sys.argv[1]))"


def run_backtest(name: str, sc: dict, bars: pd.DataFrame, sessions: list[str], rep: int) -> dict:
    write_sources(name, bars, adjust_split=sc["adjusted"])
    rd = WORK / "runs" / f"{name}_{rep}"; (rd / "code").mkdir(parents=True, exist_ok=True)
    sched = {c: [[sessions[i], w] for i, w in sc["sched"][c]] for c in sc["sched"]}
    (rd / "code" / "signal_engine.py").write_text(SIGNAL.format(sched=json.dumps(sched)))
    cfg = {"codes": [f"{c}.EG" for c in sc["codes"]], "start_date": sessions[0], "end_date": sessions[-1], "source": "local",
           "interval": "1D", "initial_cash": sc["cash"], "position_adjustment": "hold"}
    if a.label == "adapted":
        cfg.update({"egx_commission_rate": float(RULES["commission"]["rate"]), "egx_commission_min": float(RULES["commission"]["min"]),
                    "egx_exchange_fee_rate": float(RULES["exchange_fee"]["rate"]), "egx_tax_sell_rate": float(RULES["tax"]["sell_rate"]),
                    "egx_tax_buy_rate": float(RULES["tax"]["buy_rate"]), "egx_lot": RULES["lot"],
                    "egx_settlement_lag_sessions": RULES["settlement_lag_sessions"], "egx_slippage": 0.0})
    (rd / "config.json").write_text(json.dumps(cfg))
    p = subprocess.run([sys.executable, "-c", RUNNER, str(rd)], capture_output=True, text=True, timeout=300,
                       env={**os.environ, "PYTHONPATH": str(CK)})
    art = rd / "artifacts"
    res = {"returncode": p.returncode, "stderr_tail": p.stderr[-400:], "stdout_tail": p.stdout[-300:]}
    if (art / "fills.jsonl").exists():
        res["fills"] = [json.loads(l) for l in (art / "fills.jsonl").read_text().splitlines()]
        eq = pd.read_csv(art / "equity.csv", index_col=0)
        res["equity"] = {str(k)[:10]: float(v) for k, v in eq["equity"].items()}
        res["hashes"] = {n: sha(art / n) for n in ("fills.jsonl", "equity.csv", "trades.csv")}
    return res


bars = pd.read_csv(FIX / "hand_bars.csv")
sessions = sorted(bars.session.unique())
bt = {}
for name, sc in json.loads((FIX / "scenarios.json").read_text()).items():
    if name.startswith("_"):
        continue
    r1, r2 = run_backtest(name, sc, bars, sessions, 1), run_backtest(name, sc, bars, sessions, 2)
    r1["deterministic_across_two_runs"] = ("hashes" in r1 and r1["hashes"] == r2.get("hashes"))
    bt[name] = r1
result["backtests"] = bt
Path(a.out).write_text(json.dumps(result, indent=1, default=str))
print("wrote", a.out)
