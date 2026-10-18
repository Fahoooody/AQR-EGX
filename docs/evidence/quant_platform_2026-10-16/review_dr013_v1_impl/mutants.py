"""Reviewer mutants: each edits ONE line in the scratch copy, runs test_ca_notice.py, restores. Never touches the repo."""
import os
import subprocess
import sys
from pathlib import Path

T = Path(__file__).parent / "tree"
CA, NE = T / "src/egxlab/ops/ca_notice.py", T / "src/egxlab/staging/notice_events.py"
M = {
    "M2 overlap <= becomes <": (NE, "abs((e - eff).days) <= EVENT_OVERLAP_DAYS", "abs((e - eff).days) < EVENT_OVERLAP_DAYS"),
    "M4 no bar cross-check": (NE, 'if len(out) != 1 or out[0]["bar_before"] != prev.isoformat() or out[0]["first_bar_on_or_after"] != eff.isoformat():',
                              "if len(out) != 1:"),
    "M16 out check case-sensitive": (CA, "parts = [p.name.lower() for p in (out, *out.parents)]", "parts = [p.name for p in (out, *out.parents)]"),
    "M17 out not resolved": (CA, "out = Path(out).resolve()", "out = Path(out)"),
    "M18 store opened writable": (CA, "store = Store.open_readonly(store_path)", "store = Store.open(store_path)"),
    "M23 reverse split a<c unchecked": (CA, "(action_type == \"REVERSE_SPLIT\" and not a < c)", "False"),
    "M24 revoke ignored": (CA, 'return last if last and last["kind"] == "REGISTER" else None', "return last"),
    "M27 derived prev not X": (NE, 'live[key] = (v, base, min((d for d in days if d > x), default=None), "RESEARCH_ASSUMPTION", x)',
                               'live[key] = (v, base, min((d for d in days if d > x), default=None), "RESEARCH_ASSUMPTION", max((d for d in days if d <= x), default=None))'),
    "M37 STALE flag ignored": (NE, 'if "STALE" in f.upper() or "QUARANTIN" in f.upper()', 'if "QUARANTIN" in f.upper()'),
    "M38 ISIN check vs page": (CA, "isin.lower() not in lq", "isin.lower() not in page"),
}
only = sys.argv[1:]
env = {**os.environ, "PYTHONPATH": f"{T / 'src'};{T}"}
for name, (path, old, new) in M.items():
    if only and not any(name.startswith(o) for o in only):
        continue
    src = path.read_text(encoding="utf-8")
    assert src.count(old) == 1, (name, src.count(old))
    path.write_text(src.replace(old, new), encoding="utf-8")
    try:
        r = subprocess.run([sys.executable, "-m", "pytest", "-x", "-q", "-o", "addopts=", "-p", "no:cacheprovider", "tests/unit/test_ca_notice.py"],
                           cwd=T, env=env, capture_output=True, text=True, timeout=900)
        last = (r.stdout.strip().splitlines() or ["?"])[-1]
        print(f"{name}: {'SURVIVED' if r.returncode == 0 else 'KILLED'} ({last})", flush=True)
    finally:
        path.write_text(src, encoding="utf-8")
