"""The legacy research path is unchanged by the shared execution definition (DR-009): ``simulate_variant`` and a whole
``run_hypothesis`` (without ``continuous``) of the committed runner (``git show HEAD:src/egxlab/research/runner.py``,
loaded as its own module) and of the working tree give identical results on the same DEMO store.

Usage: python legacy_equivalence.py <empty work dir> <out.json>. DEMO data built in the work dir; never writes to the
repository."""
import importlib.util
import json
import math
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(r"C:\Users\mofah\Desktop\AQR-EGX")
WORK, OUT = Path(sys.argv[1]), Path(sys.argv[2])
WORK.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(REPO))

from egxlab import marketdata as md  # noqa: E402
from egxlab.db.store import Store  # noqa: E402
from egxlab.features.spec import expr_from_formula  # noqa: E402
from egxlab.ingest.demo import build_demo  # noqa: E402
from egxlab.research import runner as RN  # noqa: E402
from tests.invariants.test_research_trials_complete import CFG, hyp  # noqa: E402

src = subprocess.run(["git", "-C", str(REPO), "show", "HEAD:src/egxlab/research/runner.py"], capture_output=True,
                     text=True, check=True, encoding="utf-8").stdout
(WORK / "old_runner.py").write_text(src, encoding="utf-8")
spec = importlib.util.spec_from_file_location("old_runner", WORK / "old_runner.py")
OLD = importlib.util.module_from_spec(spec)
sys.modules["old_runner"] = OLD                    # dataclasses resolve their module while it executes
spec.loader.exec_module(OLD)
head = subprocess.run(["git", "-C", str(REPO), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()

data = WORK / "demo.sqlite"
_now = md.utcnow
md.utcnow = lambda: datetime(2019, 1, 1, tzinfo=timezone.utc)   # DEMO bars recorded before every decision cutoff
with Store.open(data) as s:
    build_demo(s, sessions=260)
md.utcnow = _now


def same(a, b) -> bool:
    if isinstance(a, float) and isinstance(b, float):
        return (math.isnan(a) and math.isnan(b)) or a == b
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(same(a[k], b[k]) for k in a)
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    return a == b


def run_view(r):
    return {"obs": [d.isoformat() for d in r.obs], "ret": r.ret.tolist(), "turnover": r.turnover.tolist(),
            "participation": r.participation.tolist(), "n_fills": r.n_fills, "n_rejections": r.n_rejections,
            "unknowns": r.unknowns, "warnings": r.warnings, "rejections": r.rejections}


cases = []
expr = expr_from_formula(hyp().formula)
grid = [{}, {"top_k": 2, "rebalance": 3, "liq_window": 10}, {"top_k": 4, "price_basis": "close", "min_trade_frac": 0.02,
                                                              "cash_buffer": 0.1, "min_adv_egp": 2_000_000.0}]
for knowledge in ("available", "recorded"):
    cfg = {**RN.DEFAULT_CONFIG, **CFG, "knowledge": knowledge}
    with Store.open_readonly(data) as ro:
        old_ctx, new_ctx = OLD._Context(ro, expr, cfg), RN._Context(ro, expr, cfg)
        end = new_ctx.calendar[-1]
        for g in grid:
            p = {**RN.DEFAULT_PARAMS, **g}
            for mult in (1.0, 2.0):
                a, b = run_view(OLD.simulate_variant(old_ctx, p, end, mult)), run_view(RN.simulate_variant(new_ctx, p, end, mult))
                cases.append({"case": f"simulate_variant knowledge={knowledge} params={g} cost x{mult}",
                              "identical": same(a, b), "n_fills": b["n_fills"], "sessions": len(b["obs"])})
for label, mod in (("old", OLD), ("new", RN)):
    with Store.open_readonly(data) as ro, Store.open(WORK / f"trials_{label}.sqlite") as w:
        out = mod.run_hypothesis(ro, w, hyp(), config=CFG, seed=11, code_revision="equivalence")
        cases.append({"run": label, "trials": [(t.config.get("stage"), t.status.value, t.config_hash, t.metrics)
                                               for t in out.trials]})
old_run, new_run = cases[-2]["trials"], cases[-1]["trials"]
cases.append({"case": "run_hypothesis (no continuous): stages, statuses, config hashes and metrics",
              "identical": same(old_run, new_run), "trials": len(new_run)})
result = {"head": head, "all_identical": all(c.get("identical", True) for c in cases if "case" in c),
          "cases": [c for c in cases if "case" in c]}
OUT.write_text(json.dumps(result, indent=1, default=str), encoding="utf-8")
print(json.dumps({"all_identical": result["all_identical"], "n_cases": len(result["cases"])}))
