import json, sqlite3, sys, collections
from pathlib import Path
R = Path(r"C:\Users\mofah\Desktop\AQR-EGX\data")
def con(h): return sqlite3.connect(f"file:{(R / h / 'egxlab.sqlite').as_posix()}?mode=ro", uri=True)
v12, v13 = con("research_home_v12_calendar_20261018"), con("research_home_v14_eventsource_20261018")
r12 = json.load(open(r"C:\Users\mofah\Desktop\AQR-EGX\docs\evidence\research_home_v12_2026-10-18\v12_result.json", encoding="utf-8"))
r13 = json.load(open(sys.argv[1], encoding="utf-8"))
out = {"v12_suitable": r12["matrix_close_only_suitable"], "v13_suitable": r13["matrix_close_only_suitable"]}
# data equality: same set of (source, symbol, raw_sha256) captures staged
def caps(c): return sorted(set(c.execute("select source, source_symbol, raw_sha256 from staged_series").fetchall()))
out["same_raw_inputs"] = caps(v12) == caps(v13)
out["raw_inputs_v12_v13"] = [len(caps(v12)), len(caps(v13))]
rows = []
for isin in r12["matrix_close_only_suitable"]:
    sel = collections.Counter(); reasons = collections.Counter(); old = collections.Counter()
    for (pl,) in v13.execute("select payload from staged_series where isin=? and source='EGX_PUBLIC_BETA'", (isin,)):
        pv = json.loads(pl)["provenance"]; es = pv.get("event_selection") or {}
        sel[(es.get("status"), pv.get("basis_status"))] += 1
        for cnd in es.get("candidates", []):
            for rs in cnd.get("reasons", []): reasons[rs] += 1
    for (pl,) in v12.execute("select payload from staged_series where isin=? and source='EGX_PUBLIC_BETA'", (isin,)):
        pv = json.loads(pl)["provenance"]; old[(pv.get("basis_status"), pv.get("event_source"))] += 1
    sym = v13.execute("select source_symbol from staged_series where isin=? limit 1", (isin,)).fetchone()
    rows.append({"isin": isin, "symbol": sym[0] if sym else None, "v12_basis_event_source": {f"{k[0]} / {k[1]}": v for k, v in old.items()},
                 "v13_selection_basis": {f"{k[0]} / {k[1]}": v for k, v in sel.items()}, "v13_candidate_reasons": dict(reasons)})
out["per_isin"] = rows
Path(sys.argv[2]).write_text(json.dumps(out, indent=1), encoding="utf-8")
print("same raw inputs:", out["same_raw_inputs"], out["raw_inputs_v12_v13"], "| v13 suitable:", len(out["v13_suitable"]))
for r in rows: print(r["isin"], r["symbol"], "|", r["v13_selection_basis"], "|", r["v13_candidate_reasons"], "| v12:", list(r["v12_basis_event_source"])[:1])
