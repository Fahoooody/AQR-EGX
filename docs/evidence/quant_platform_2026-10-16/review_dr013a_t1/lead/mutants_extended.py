"""Copy src/ per mutant into this scratch folder, apply one edit, run the two focused test files with -x. Repo untouched."""
import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REPO = Path(r"C:\Users\mofah\Desktop\AQR-EGX")
HERE = Path(__file__).parent
PY = r"C:\Users\mofah\AppData\Local\egx-py312\Scripts\python.exe"
TR, CN, NE = "egxlab/ops/ca_transcript.py", "egxlab/ops/ca_notice.py", "egxlab/staging/notice_events.py"
M = {
    "M01 other-capture check": (CN, 'if t["source_sha256"] != meta["sha256"]:', "if False:"),
    "M02 superseded allowed": (TR, "if transcript_id in gone:", "if False:"),
    "M03 ambiguity off": (TR, 'and x["page"] == t["page"] for x in trs):', 'and x["page"] == t["page"] and False for x in trs):'),
    "M04 revoke ignored": (TR, 'and v["verification_id"] not in revoked', ""),
    "M05 verify shas not bound": (TR, 'and (v["text_sha256"], v["render_sha256"], v["source_sha256"]) == (t["text_sha256"], t["render_sha256"], t["source_sha256"])', ""),
    "M06 presentation forms": (TR, "if any(0xFB50 <= ord(c)", "if False and any(0xFB50 <= ord(c)"),
    "M07 registry basis ignored": (TR, "and all(i in cur_t for i in e.get(\"transcript_ids\") or []) and all(i in cur_v for i in e.get(\"verification_ids\") or [])", ""),
    "M08 eval ignores verifications": (NE, 'or any(i not in st["verifications"] for i in v.get("verification_ids") or []))', ")"),
    "M09 phrase prefix": (TR, '.strip() != phrase:', '.strip()[:8] != phrase[:8]:'),
    "M10 bytes fallback": (CN, 'sources.append((text, {"kind": "TRANSCRIPT"', 'sources.append((page, {"kind": "CAPTURE_BYTES"})); sources.append((text, {"kind": "TRANSCRIPT"'),
    "M11 lineage vf hash": (TR, '"verifications_jsonl_sha256": sha(_dir(root) / "verifications.jsonl")', '"verifications_jsonl_sha256": None'),
    "M12 pdf-only": (TR, 'if meta.get("content_type") != "application/pdf":', "if False:"),
    "M13 text sha not checked": (TR, "    if _sha(data) != sha:\n", "    if False:\n"),
    "M14 url exclusion": (TR, "if norm_text(url) in flat or (h and", "if (h and"),
    "M14b fragment ://host": (TR, 'f"://{h}" in flat or ', ""),
    "M14c fragment host/": (TR, ' or f"{h}/" in flat', ""),
    "M23 bom message": (TR, "if text[:1] == chr(0xFEFF):", "if False:"),
    "M24 console check skipped": (TR, "            return bool(ctypes.windll.kernel32.GetConsoleMode(", "            return True or bool(ctypes.windll.kernel32.GetConsoleMode("),
    "M25 revoke no phrase": (TR, "_typed(_input, f\"Type exactly '{phrase}' to revoke: \", phrase)", "pass"),
    "M26 EOF not caught": (TR, "except (EOFError, KeyboardInterrupt) as e:", "except KeyboardInterrupt as e:"),
    "M27 F3 write-time registry": (CN, 'if registry["entry_id"] not in transcript_state(root)["registry"]:', "if False:"),
    "M28 retry after supersedes": (TR, "    if again:                                                              # an exact retry is a no-op", "    if again and not supersedes:"),
    "M29 already-superseded": (TR, 'if any(t.get("supersedes") == supersedes for t in trs):', "if False:"),
    "M15 registry not latest": (TR, "latest[(e[\"isin\"], e[\"host\"])] = e", "latest.setdefault((e[\"isin\"], e[\"host\"]), e)"),
    "M16 isatty default true": (TR, "if not (_isatty or _console_stdin)():", "if not (_isatty or (lambda: True))():"),
    "M17 qb not stored": (CN, "qb[field or what] = entry", "pass"),
    "M18 supersede other page": (TR, 'or old["page"] != page:', ":"),
    "M19 completeness": (TR, "if completeness_confirmed is not True:", "if completeness_confirmed is None:"),
    "M20 text_known_at = recorded": (CN, "return max([recorded_at, *known], key=datetime.fromisoformat)", "return recorded_at"),
    "M21 machine sha": (TR, '"machine_transcript_sha256": _sha(machine) if machine is not None else None', '"machine_transcript_sha256": None'),
    "M22 tsx supersession check order": (NE, 'elif st is not None and v.get("registry_entry_id") and v["registry_entry_id"] not in st["registry"]:', "elif False:"),
}


def run(name):
    d = HERE / ("mut_" + name.split()[0])
    shutil.rmtree(d, ignore_errors=True)
    shutil.copytree(REPO / "src", d / "src")
    f, old, new = M[name]
    p = d / "src" / f
    s = p.read_text(encoding="utf-8")
    assert s.count(old) == 1, (name, s.count(old))
    p.write_text(s.replace(old, new), encoding="utf-8")
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONPATH": f"{d / 'src'}{os.pathsep}{REPO}"}
    r = subprocess.run([PY, "-m", "pytest", "-q", "-x", "-o", "addopts=", "-p", "no:cacheprovider", "--basetemp", str(d / "tmp"),
                        "tests/unit/test_ca_transcript.py", "tests/unit/test_ca_notice.py"], cwd=REPO, env=env,
                       capture_output=True, text=True)
    last = (r.stdout.strip().splitlines() or ["?"])[-1]
    return name, "KILLED" if r.returncode else "SURVIVED", last


with ThreadPoolExecutor(6) as ex:
    for name, st, last in ex.map(run, sys.argv[1:] or list(M)):
        print(f"{st:8} {name}: {last}")
