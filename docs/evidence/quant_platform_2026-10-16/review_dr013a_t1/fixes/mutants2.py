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
    "R14 whole-URL check removed": (TR, "if norm_text(url) in flat or (h and", "if (h and"),
    "RF1 fragment check removed": (TR, '(h and (f"://{h}" in flat or f"{h}/" in flat))', "False"),
    "RF1a only host-slash": (TR, 'f"://{h}" in flat or f"{h}/" in flat', 'f"{h}/" in flat'),
    "RF1b only scheme-host": (TR, 'f"://{h}" in flat or f"{h}/" in flat', 'f"://{h}" in flat'),
    "RF2a GetConsoleMode skipped": (TR, "return bool(ctypes.windll.kernel32.GetConsoleMode(", "return True or bool(ctypes.windll.kernel32.GetConsoleMode("),
    "RF2b revoke phrase skipped": (TR, "_typed(_input, f\"Type exactly '{phrase}' to revoke: \", phrase)", "pass"),
    "RF2c revoke gate skipped": (TR, 'unverified again unless a later VERIFY exists."""\n    _interactive(_isatty)', 'unverified again unless a later VERIFY exists."""\n    pass'),
    "RF2d EOF not caught": (TR, "except (EOFError, KeyboardInterrupt) as e:", "except ZeroDivisionError as e:"),
    "RF2e Ctrl-C not caught": (TR, "except (EOFError, KeyboardInterrupt) as e:", "except EOFError as e:"),
    "RF3 write-time registry check off": (CN, 'if registry["entry_id"] not in transcript_state(root)["registry"]:', "if False:"),
    "RF4 retry after supersedes": (TR, "    if again:  ", "    if again and not supersedes:  "),
    "RF6 BOM check off": (TR, "if text[:1] == chr(0xFEFF):", "if False:"),
    "RM05 shas not bound": (TR, 'and (v["text_sha256"], v["render_sha256"], v["source_sha256"]) == (t["text_sha256"], t["render_sha256"], t["source_sha256"])', ""),
    "RM15 registry first not latest": (TR, 'latest[(e["isin"], e["host"])] = e', 'latest.setdefault((e["isin"], e["host"]), e)'),
    "RM18 supersede other page": (TR, 'or old["page"] != page:', ":"),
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
