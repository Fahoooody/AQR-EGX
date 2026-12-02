"""Phase 1 extras into a lakehouse home: insider/flow rows from owner-downloaded EGX bulletin PDFs, the TradingView ownership
snapshot, Yahoo index/CIB-GDR/gold series (one fetch per symbol with --fetch, else the newest saved raw file), the IMF discount
rate, derived GDR-implied USD/EGP and gold parity, and the securities status refresh. Append-only and idempotent; writes
home/reports/extras_build_<stamp>.json. Run: python -m egxlab.lakehouse.extras_build --home H --raw-dir R --imf-dir I
--enrichment-dir E --downloads-dir D [--collector-root C --expansion-root X] [--fetch]"""
import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from egxlab.staging.core import EgxCalendar

from .asof import bars_asof, macro_asof
from .sources import bulletins as B
from .sources import derived as D
from .sources import macro as M
from .sources import tv_fundamentals as TV
from .sources import yahoo_series as Y
from .sources.security_master import security_rows
from .store import Lakehouse

INDEX_PROBES = {"EGX30": ["^CASE30", "^EGX30"], "EGX70": ["^EGX70", "EGX70.CA"], "EGX100": ["^EGX100"]}
MACRO_SYMBOLS = [("CBKD.L", "LSE.CBKD.USD", "usd_per_gdr", "YAHOO_FX"), ("GC=F", "GLOBAL.GOLD.USD_OZ", "usd_per_oz", "YAHOO_MARKET")]


def _span(df: pd.DataFrame, col: str) -> dict:
    return {"rows": len(df), "first": str(df[col].min()), "last": str(df[col].max())} if len(df) else {"rows": 0}


def build_extras(home, *, raw_dir, imf_dir, enrichment_dir, downloads_dir, collector_root=None, expansion_root=None,
                 fetch=False, recorded_at: datetime | None = None) -> Path:
    now = recorded_at or datetime.now(timezone.utc)
    stamp = now.strftime("%Y%m%dT%H%M%SZ")
    lake, raw_dir = Lakehouse.create(Path(home)), Path(raw_dir)
    report: dict = {"stamp": stamp, "tables": {}, "probes_without_data": [], "errors": [], "receipts": []}

    def put(table, df, source_id, path, sha):
        if df.empty:
            return
        r = lake.append(table, df.reset_index(drop=True), source_id=source_id, source_path=str(path), source_sha256=sha,
                        recorded_at=now)
        report["receipts"].append({"table": table, "source_id": source_id, "batch_id": r.batch_id, "rows": r.row_count,
                                   "created": r.created})

    def count(key, df, col):
        report["tables"][key] = _span(df, col)

    con = lake.connect()
    try:
        sec = con.execute("SELECT isin, ticker, name FROM securities").df()
    finally:
        con.close()

    # 1. bulletins
    pdfs = [p for p in Path(downloads_dir).iterdir() if p.suffix.lower() == ".pdf"]
    ins, flows, seen = B.bulletin_rows(pdfs, B.name_to_isin(sec))
    ok = [s for s in seen if s["accepted"]]
    report["bulletins"] = {"pdfs_tried": len(seen), "accepted": ok, "refused": len(seen) - len(ok),
                           "availability_rule": B.AVAILABILITY_RULE, "isin_unmatched": int(ins["isin"].isna().sum()),
                           "insider_rows_by_group": {k: int(v) for k, v in ins.groupby("position_group").size().items()}}
    sha = hashlib.sha256("\n".join(s["sha256"] for s in ok).encode()).hexdigest()
    put("insider_trades", ins, "EGX_BULLETIN", downloads_dir, sha)
    put("market_flows", flows, "EGX_BULLETIN", downloads_dir, sha)
    count("insider_trades", ins, "session_date")
    count("market_flows", flows, "session_date")

    # 2. ownership snapshot
    tv = Path(enrichment_dir) / "tradingview_egypt_fundamentals.json"
    fund, report["fundamentals"] = TV.fundamentals_rows(tv, TV.ticker_to_isin(sec))
    put("fundamentals_snapshot", fund, "TRADINGVIEW_SCANNER", tv, M.file_meta(tv)[0])
    count("fundamentals_snapshot", fund, "as_of_date")

    # 3. Yahoo series (indices -> index_levels; GDR and gold -> macro_series)
    def raw_for(symbol):
        path = raw_dir / "yahoo_series" / f"{symbol}_{stamp}.json"
        if fetch:
            try:
                Y.fetch_chart(symbol, path, now=now)
            except Exception as e:  # recorded, not fatal
                report["errors"].append({"symbol": symbol, "error": f"{type(e).__name__}: {e}"})
                return None
            return path
        old = sorted((raw_dir / "yahoo_series").glob(f"{symbol}_*.json"))
        return old[-1] if old else None

    for index_id, candidates in INDEX_PROBES.items():
        for symbol in candidates:
            path = raw_for(symbol)
            df = Y.index_rows(path, index_id) if path else pd.DataFrame(columns=Y.INDEX_COLUMNS)
            if df.empty:
                report["probes_without_data"].append(symbol)
                continue
            put("index_levels", df, "YAHOO_INDEX", path, M.file_meta(path)[0])
            report["tables"][f"index_levels/{index_id}"] = {**_span(df, "trade_date"), "symbol": symbol}
            break
    for symbol, sid, unit, source_id in MACRO_SYMBOLS:
        path = raw_for(symbol)
        try:
            df = Y.macro_rows(path, sid, unit, source_id, "USD") if path else pd.DataFrame(columns=M.COLUMNS)
        except ValueError as e:  # wrong currency: refused, not converted
            report["errors"].append({"symbol": symbol, "error": str(e)})
            df = pd.DataFrame(columns=M.COLUMNS)
        if df.empty:
            report["probes_without_data"].append(symbol)
            continue
        put("macro_series", df, source_id, path, M.file_meta(path)[0])
        report["tables"][sid] = _span(df, "period_date")

    # 4. CBE discount rate (the other MFS_IR indicators have no label in the file)
    ir = Path(imf_dir) / "EGY_MFS_IR.csv"
    disr = M.cbe_rate_rows(ir)
    put("macro_series", disr, "IMF_SDMX", ir, M.file_meta(ir)[0])
    report["tables"]["EG.CBE.DISCOUNT_RATE"] = _span(disr, "period_date")
    report["corridor_rates"] = ("not stored: the IMF file labels only DISR; MFS135_RT_PT_A_PT, MFS162_RT_PT_A_PT and "
                                "MFS166_RT_PT_A_PT have empty SERIES_NAME/FULL_DESCRIPTION, so their meaning is not identified")
    report["local_gold_shop_prices"] = "no source available; no rows stored. Gold series are parity from GC=F, not local prices"

    # 5. derived (official USD/EGP from the lake, else the saved Yahoo EGP=X file, which B3 stores under the same series)
    con = lake.connect()
    try:
        official = None
        if macro_asof(con, now).query("series_id == 'EG.USDEGP.DAILY'").empty:
            fx = sorted((raw_dir / "yahoo_fx").glob("EGP=X_*.json"))
            if fx:
                official = D._series(M.yahoo_fx_rows(fx[-1]), "EG.USDEGP.DAILY")
                report["official_fx"] = f"lake has no EG.USDEGP.DAILY; read from {fx[-1]}"
        gdr, report["gdr_implied_fx"] = D.gdr_implied_fx(con, now, official)
        gold = D.gold_parity(con, now, official)
        derived = pd.concat([f for f in (gdr, gold) if len(f)] or [gold], ignore_index=True)
        if len(derived):
            put("macro_series", derived, "DERIVED", "lakehouse:macro_series+bars_raw", "derived")
        for sid, g in derived.groupby("series_id"):
            report["tables"][sid] = _span(g, "period_date")

        # 6. securities status refresh (needs the same read-only roots as build_bars)
        if collector_root:
            bars = bars_asof(con, now)
            bars["trade_date"] = bars["trade_date"].dt.date
            problems: list = []
            secs = security_rows(collector_root, expansion_root, bars, calendar=EgxCalendar.load(), problems=problems)
            put("securities", secs, "SECURITY_MASTER", expansion_root or collector_root, "derived-from-bars")
            report["securities_status"] = {k: int(v) for k, v in secs.groupby("status").size().items()}
            report["inactive_no_recent_bars"] = sum(p["code"] == "INACTIVE_NO_RECENT_BARS" for p in problems)
            report["security_problems"] = [p for p in problems if p["code"] != "INACTIVE_NO_RECENT_BARS"]
    finally:
        con.close()

    out = Path(home) / "reports"
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"extras_build_{stamp}.json"
    path.write_text(json.dumps(report, indent=2, sort_keys=True, default=str), encoding="utf-8")
    return path


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    for a in ("home", "raw-dir", "imf-dir", "enrichment-dir", "downloads-dir"):
        ap.add_argument("--" + a, required=True)
    ap.add_argument("--collector-root")
    ap.add_argument("--expansion-root")
    ap.add_argument("--fetch", action="store_true")
    a = ap.parse_args()
    print(build_extras(a.home, raw_dir=a.raw_dir, imf_dir=a.imf_dir, enrichment_dir=a.enrichment_dir, downloads_dir=a.downloads_dir,
                       collector_root=a.collector_root, expansion_root=a.expansion_root, fetch=a.fetch))
