"""Owner-approved (2026-10-18): NEW comparison home with event-source/1 (step 1, after review repairs), same collector state and corrected calendar as v12. Collection import only; the
collector is read through the app's own routes and fingerprinted before and after. Existing homes are not touched."""
import json, subprocess, sys, sqlite3, collections
from datetime import datetime, timezone
from pathlib import Path
REPO = Path(r"C:\Users\mofah\Desktop\AQR-EGX")
HOME = REPO / "data" / "research_home_v14_eventsource_20261018"
COL = Path(r"C:\Users\mofah\Documents\ChatGPT\AQR\outputs\egx_collection_v1")
EXE = Path(r"C:\Users\mofah\AppData\Local\egx-py312\Scripts\egxlab.exe")
OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
assert not HOME.exists(), "use a new home"
sys.path.insert(0, str(REPO / "src"))
from egxlab.staging import collector_bridge as B
from egxlab.staging.core import EgxCalendar
out = {"started_utc": datetime.now(timezone.utc).isoformat(), "home": str(HOME), "calendar": EgxCalendar.load().fingerprint()}
fp0 = B.fingerprint_inputs(COL)
p = subprocess.run([str(EXE), "--mode", "real", "--home", str(HOME), "staging", "import-collection", "--collector-root", str(COL / "data"),
                    "--summary-out", str(OUT / "import_collection_summary.json")], capture_output=True, text=True, encoding="utf-8", cwd=REPO)
out["import"] = {"rc": p.returncode, "stdout_tail": p.stdout[-3000:], "stderr_tail": p.stderr[-2000:]}
fp1 = B.fingerprint_inputs(COL)
out["collector_unchanged"] = fp0 == fp1
db = next(HOME.glob("*.sqlite"))
c = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
out["issues_by_kind"] = dict(collections.Counter(k for (k,) in c.execute("select kind from staged_issues")))
dc = [dict(zip(("isin","session","evidence"), r)) for r in c.execute("select isin, session, evidence from staged_issues where kind='DATE_CONFLICT'")]
out["date_conflicts"] = [{"isin": d["isin"], "session": d["session"], "why": json.loads(d["evidence"]).get("evidence", {}).get("why")} for d in dc]
f = collections.Counter()
for (ev,) in c.execute("select evidence from staged_issues where kind='SESSION_LABEL_UNVERIFIED' and session='2026-10-07'"):
    e = json.loads(ev); f[(e.get("finding"), e.get("status"), e.get("history_at_candidate"))] += 1
out["oct7_label_findings"] = {" / ".join(map(str, k)): v for k, v in f.items()}
out["series"] = c.execute("select count(*) from staged_series").fetchone()[0]
c.close()
from egxlab.db.store import Store
from egxlab.staging.matrix import usage_matrix
ro = Store.open_readonly(db)
try:
    rows = usage_matrix(ro, now=datetime.now(timezone.utc), calendar=EgxCalendar.load())
finally:
    ro.close()
out["matrix_close_only_suitable"] = sorted({r["ticker"] or r["isin"] for r in rows if r["research_close_only"] == "SUITABLE_LIMITED"})
out["matrix_comi_infi"] = [{k: r.get(k) for k in ("isin","ticker","source","series_id","research_close_only","recommendation")} | {"why_close": (r.get("why") or {}).get("research_close_only") if isinstance(r.get("why"), dict) else r.get("why_close")}
                           for r in rows if r["isin"] in ("EGS60121C018", "EGS01041C010") and r["source"] == "EGX_PUBLIC_BETA" and r.get("current_derivative")]
out["finished_utc"] = datetime.now(timezone.utc).isoformat()
(OUT / "v14_result.json").write_text(json.dumps(out, indent=1, default=str), encoding="utf-8")
print(json.dumps({k: out[k] for k in ("collector_unchanged", "issues_by_kind", "oct7_label_findings", "matrix_close_only_suitable")}, indent=1, default=str))
print("date_conflicts:", len(out["date_conflicts"]), "import rc", out["import"]["rc"])
