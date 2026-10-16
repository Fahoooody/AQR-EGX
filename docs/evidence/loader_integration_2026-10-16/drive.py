"""Real-data loader integration run (offline). Creates a NEW home; reads the collector only through the app's routes."""
import hashlib, json, subprocess, sys
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(r"C:\Users\mofah\Desktop\AQR-EGX")
HOME = REPO / "data" / "research_home_v11_candidate_20261016"
COL = Path(r"C:\Users\mofah\Documents\ChatGPT\AQR\outputs\egx_collection_v1")
V4 = Path(r"C:\Users\mofah\Documents\ChatGPT\AQR\outputs\egx_price_integration_candidate_v4_20261016")
REVIEW = Path(r"C:\Users\mofah\Documents\ChatGPT\AQR\outputs\review_price_candidate_7c2f830_20261016_ce365137")
EXE = Path(r"C:\Users\mofah\AppData\Local\egx-py312\Scripts\egxlab.exe")
OUT = Path(sys.argv[1])
assert not HOME.exists(), "use a new home"
from egxlab.staging import collector_bridge as B

def tree(root):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.rglob("*")) if p.is_file()}

def run(*args):
    p = subprocess.run([str(EXE), *args], capture_output=True, text=True, encoding="utf-8", cwd=REPO)
    rec = {"args": list(args), "rc": p.returncode, "stderr_tail": p.stderr[-2000:]}
    try:
        rec["json"] = json.loads(p.stdout)
    except ValueError:
        rec["stdout_tail"] = p.stdout[-4000:]
    return rec

out = {"started_utc": datetime.now(timezone.utc).isoformat(), "home": str(HOME)}
fp0, v40 = B.fingerprint_inputs(COL), tree(V4)
steps = {}
steps["import_collection"] = run("--mode", "real", "--home", str(HOME), "staging", "import-collection",
                                 "--collector-root", str(COL / "data"), "--summary-out", str(OUT / "import_collection_summary.json"))
pc = ["staging", "price-candidate"]
steps["candidate_import_1"] = run(*pc, "import", "--review-home", str(HOME))
steps["candidate_import_2"] = run(*pc, "import", "--review-home", str(HOME))
steps["verify_raw_1"] = run(*pc, "verify-raw", "--review-home", str(HOME), "--collector-root", str(COL))
steps["verify_raw_2"] = run(*pc, "verify-raw", "--review-home", str(HOME), "--collector-root", str(COL))
steps["candidate_import_3"] = run(*pc, "import", "--review-home", str(HOME))
steps["reconcile_1"] = run(*pc, "reconcile", "--review-home", str(HOME))
steps["reconcile_2"] = run(*pc, "reconcile", "--review-home", str(HOME))
steps["provenance_1"] = run(*pc, "provenance", "--review-home", str(HOME), "--reviewed-checkpoint",
                            "7c2f83030a9a493dc9703997c7fb87c61a956aa1", "--review-dir", str(REVIEW))
steps["provenance_2"] = run(*pc, "provenance", "--review-home", str(HOME), "--reviewed-checkpoint",
                            "7c2f83030a9a493dc9703997c7fb87c61a956aa1", "--review-dir", str(REVIEW))
steps["status"] = run(*pc, "status", "--review-home", str(HOME))
fp1, v41 = B.fingerprint_inputs(COL), tree(V4)
out["collector_inputs_unchanged"] = B.compare_fingerprints(fp0, fp1)
out["v4_files"] = len(v40); out["v4_unchanged"] = v40 == v41
out["steps"] = steps
out["finished_utc"] = datetime.now(timezone.utc).isoformat()
(OUT / "real_run.json").write_text(json.dumps(out, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
print(json.dumps({k: (v.get("rc") if isinstance(v, dict) else v) for k, v in steps.items()}))
print(json.dumps(out["collector_inputs_unchanged"])[:600], out["v4_unchanged"])
