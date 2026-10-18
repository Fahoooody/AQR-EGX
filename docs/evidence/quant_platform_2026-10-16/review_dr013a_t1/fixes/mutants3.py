"""Copy src/ per mutant into this scratch folder, apply one edit, run test_ca_transcript + test_ca_notice with -x. Repo untouched."""
import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REPO = Path(r"C:\Users\mofah\Desktop\AQR-EGX")
HERE = Path(__file__).parent
PY = r"C:\Users\mofah\AppData\Local\egx-py312\Scripts\python.exe"
TR, CN = "egxlab/ops/ca_transcript.py", "egxlab/ops/ca_notice.py"
M = {
    "S1 squeeze off": (TR, "for x in (flat, squeezed)", "for x in (flat,)"),
    "S2 prefix off": (TR, " or any(h.startswith(c) for c in cut)", ""),
    "S3 L3 loop off": (CN, "try:\n                load_transcript_for_use(root, tid, capture_root)", "try:\n                pass"),
    "S4 whole-URL off": (TR, "if norm_text(url) in flat or (h and", "if (h and"),
    "S0 control": (TR, 'SCHEMA = "ca-transcript/1"', 'SCHEMA = "ca-transcript/1"  # noop'),
}


def run(name):
    d = HERE / ("mut_" + name.split()[0])
    shutil.rmtree(d, ignore_errors=True)
    shutil.copytree(REPO / "src", d / "src", ignore=shutil.ignore_patterns("__pycache__"))
    f, old, new = M[name]
    p = d / "src" / f
    s = p.read_text(encoding="utf-8")
    assert s.count(old) == 1, (name, s.count(old))
    p.write_text(s.replace(old, new), encoding="utf-8")
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONPATH": f"{d / 'src'}{os.pathsep}{REPO}"}
    r = subprocess.run([PY, "-m", "pytest", "-q", "-x", "-o", "addopts=", "-p", "no:cacheprovider", "--basetemp", str(d / "tmp"),
                        "tests/unit/test_ca_transcript.py", "tests/unit/test_ca_notice.py"], cwd=REPO, env=env,
                       capture_output=True, text=True)
    lines = r.stdout.strip().splitlines() or ["?"]
    failed = next((ln for ln in lines if ln.startswith("FAILED")), "")
    return name, "KILLED" if r.returncode else "SURVIVED", lines[-1], failed


with ThreadPoolExecutor(6) as ex:
    for name, st, last, failed in ex.map(run, sys.argv[1:] or list(M)):
        print(f"{st:8} {name}: {last} | {failed[:160]}")
