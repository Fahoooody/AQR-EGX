"""Append macro series and corporate actions to a lakehouse home (idempotent: an identical batch is not written twice) and
write home/reports/macro_actions_build_<stamp>.json. Research only; reads the IMF files, enrichment files and the
collector read-only. Run: python -m egxlab.lakehouse.macro_build --home H --imf-dir D --enrichment-dir E --collector-root C [--fetch-fx]"""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from .sources import actions as A
from .sources import macro as M
from .store import Lakehouse


def _receipt(r) -> dict:
    return {"table": r.table, "source_id": r.source_id, "batch_id": r.batch_id, "rows": r.row_count, "created": r.created}


def build_macro_and_actions(home, *, imf_dir, enrichment_dir, collector_root, fx_raw=None, fetch_fx=False) -> Path:
    now = datetime.now(timezone.utc)
    stamp = now.strftime("%Y%m%dT%H%M%SZ")
    lake, imf_dir, enr = Lakehouse.create(Path(home)), Path(imf_dir), Path(enrichment_dir)
    report: dict = {"stamp": stamp, "macro": {}, "fx": {}, "actions": {}, "receipts": []}

    def put(table, rows, path, source_id):
        if rows.empty:
            return
        rcpt = lake.append(table, rows, source_id=source_id, source_path=str(path), source_sha256=M.file_meta(path)[0],
                           recorded_at=now)
        report["receipts"].append(_receipt(rcpt))

    macro = [(M.cpi_rows, "EGY_CPI.csv"), (M.tbill_rows, "EGY_MFS_IR.csv"), (M.usdegp_monthly_rows, "EGY_ER.csv")]
    fx_path = Path(fx_raw) if fx_raw else None
    if fetch_fx:
        fx_path = imf_dir.parent / "yahoo_fx" / f"EGP=X_{stamp}.json"
        try:
            report["fx"]["fetched_sha256"] = M.fetch_yahoo_fx(fx_path, now=now)
        except Exception as e:  # recorded, not fatal: the USD view then reads NaN + NO_FX
            fx_path, report["fx"]["fetch_error"] = None, f"{type(e).__name__}: {e}"
    frames = [(fn(imf_dir / name), imf_dir / name) for fn, name in macro]
    if fx_path:
        frames.append((M.yahoo_fx_rows(fx_path), fx_path))
        report["fx"]["raw_path"] = str(fx_path)
    for df, path in frames:
        for sid, g in df.groupby("series_id"):
            report["macro"][sid] = {"rows": len(g), "first": str(g["period_date"].min()), "last": str(g["period_date"].max()),
                                    "source_file": str(path)}
        for source_id, g in df.groupby("source_id"):
            put("macro_series", g.reset_index(drop=True), path, source_id)

    tmap = A.ticker_isin_map(Path(collector_root))
    report["actions"]["ticker_isin_map_size"] = len(tmap)
    parts = [(A.stockanalysis_actions(enr / "stockanalysis_dividends.json", tmap), enr / "stockanalysis_dividends.json"),
             (A.eodhd_actions(enr / "eodhd_splits.json", tmap), enr / "eodhd_splits.json"),
             (A.foudalens_actions(enr / "foudalens_corporate_actions.json", tmap), enr / "foudalens_corporate_actions.json"),
             (A.yahoo_actions(Path(collector_root)), Path(collector_root))]
    all_rows = []
    for (df, stats), path in parts:
        if df.empty:
            continue
        sid = df["source_id"].iloc[0]
        report["actions"][sid] = dict(stats)
        all_rows.append(df)
        rcpt = lake.append("corporate_actions", df, source_id=sid, source_path=str(path),
                           source_sha256=M.file_meta(path)[0] if path.is_file() else "collector-captures", recorded_at=now)
        report["receipts"].append(_receipt(rcpt))
    summary = json.loads((enr / "corporate_actions_summary.json").read_text(encoding="utf-8"))
    report["actions"]["ENRICHMENT_SUMMARY"] = {
        "rows": 0, "reason": "official_actions carry titles only (no ex-date, amount or ratio); past_events duplicate FOUDALENS",
        "official_dividend_or_split_announcements": sum(
            1 for o in summary.get("official_actions", []) if o.get("action_type") in ("CASH_DIVIDEND", "STOCK_DIVIDEND_BONUS", "STOCK_SPLIT"))}
    rec = A.reconcile_actions(pd.concat(all_rows, ignore_index=True)) if all_rows else pd.DataFrame(columns=["kind", "tier"])
    report["actions"]["reconciler"] = {f"{k}/{t}": int(n) for (k, t), n in rec.groupby(["kind", "tier"]).size().items()}

    out = Path(home) / "reports"
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"macro_actions_build_{stamp}.json"
    path.write_text(json.dumps(report, indent=2, sort_keys=True, default=str), encoding="utf-8")
    return path


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    for a in ("home", "imf-dir", "enrichment-dir", "collector-root"):
        ap.add_argument("--" + a, required=True)
    ap.add_argument("--fx-raw")
    ap.add_argument("--fetch-fx", action="store_true")
    a = ap.parse_args()
    print(build_macro_and_actions(a.home, imf_dir=a.imf_dir, enrichment_dir=a.enrichment_dir,
                                  collector_root=a.collector_root, fx_raw=a.fx_raw, fetch_fx=a.fetch_fx))
