"""Build the bars side of the lakehouse from the read-only collector, EODHD folder and security master, then report
per-source coverage and the consensus tiers. Append-only and idempotent: unchanged inputs create no new batch."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from egxlab.staging.core import EgxCalendar

from .asof import bars_asof
from .consensus import COLUMNS, PRICES, ConsensusRule, _open_flag, _valid, consensus
from .sources._common import combined_sha
from .sources.bars_collector import collector_bars
from .sources.bars_eodhd import eodhd_bars
from .sources.security_master import security_rows
from .store import Lakehouse

MIN_BARS = 250


def _source_stats(df: pd.DataFrame) -> dict:
    per = df.groupby("isin")["trade_date"].nunique()
    return {"rows": len(df), "isins": int(df["isin"].nunique()), "min_date": str(df["trade_date"].min()),
            "max_date": str(df["trade_date"].max()), f"isins_ge_{MIN_BARS}_bars": int((per >= MIN_BARS).sum())}


def _single(r: pd.Series, rule: ConsensusRule) -> pd.Series:
    """consensus() for a one-source bar: C when valid (its own values), else X; same flags as consensus()."""
    ok = _valid(r)
    flags = [f"OHLC_INVALID:{r['source_id']}"] if not ok else ([f"OPEN_OUTSIDE_RANGE:{r['source_id']}"] if _open_flag(r) else [])
    vals = {k: (float(r[k]) if ok and pd.notna(r[k]) else np.nan) for k in PRICES}
    if ok and all(pd.isna(vals[k]) for k in ("open", "high", "low")):
        flags.append("CLOSE_ONLY")
    vol = float(r["volume"]) if ok and pd.notna(r["volume"]) else np.nan
    return pd.Series({**vals, "volume": vol, "tier": "C" if ok else "X", "n_sources": 1,
                      "agreeing_sources": r["source_id"] if ok else "", "outlier_sources": "", "flags": ",".join(flags),
                      "rule_version": rule.version})


def _tiers(asof: pd.DataFrame, rule: ConsensusRule) -> pd.DataFrame:
    """consensus() over every (isin, date); one-source bars skip the per-group loop (same result, see the test)."""
    n = asof.groupby(["isin", "trade_date"])["source_id"].transform("size")
    one, many = asof[n == 1], asof[n > 1]
    parts = [consensus(many, rule)] if len(many) else []
    if len(one):
        parts.append(pd.concat([one[["isin", "trade_date"]].reset_index(drop=True),
                                one.apply(_single, axis=1, rule=rule).reset_index(drop=True)], axis=1))
    return pd.concat(parts, ignore_index=True)[COLUMNS]


def consensus_summary(lake: Lakehouse, now: datetime) -> dict:
    con = lake.connect()
    try:
        asof = bars_asof(con, now)
    finally:
        con.close()
    if asof.empty:
        return {"rule_version": ConsensusRule().version, "tiers": {}}
    t = _tiers(asof, ConsensusRule())
    per_tier = {k: {"bars": len(g), "isins": int(g["isin"].nunique())} for k, g in t.groupby("tier")}

    def isins_ge(tiers):
        return int((t[t["tier"].isin(list(tiers))].groupby("isin")["trade_date"].nunique() >= MIN_BARS).sum())
    pairs = t[t["outlier_sources"] != ""].groupby(["outlier_sources", "agreeing_sources"]).size().sort_values(ascending=False)
    return {"rule_version": ConsensusRule().version, "as_of": now.isoformat(), "tiers": per_tier,
            f"isins_ge_{MIN_BARS}_abc_bars": isins_ge("ABC"), f"isins_ge_{MIN_BARS}_ab_bars": isins_ge("AB"),
            "top_outlier_pairs": [{"outlier": o, "agreeing": a, "count": int(n)} for (o, a), n in pairs.head(20).items()]}


def _master_files(collector_root, expansion_root) -> list[tuple[str, str]]:
    """(path, sha256) of the security-master files security_rows reads, when they exist."""
    c, e = Path(collector_root), Path(expansion_root or ".")
    found = [p for p in (c / "data" / "manifest.sqlite", e / "data" / "security_master" / "securities.csv",
                         e / "security_master" / "securities.csv") if p.is_file()]
    return [(str(p), hashlib.sha256(p.read_bytes()).hexdigest()) for p in found]


def build_bars(home, *, collector_root, eodhd_root=None, expansion_root=None, recorded_at: datetime | None = None) -> dict:
    now = recorded_at or datetime.now(timezone.utc)
    lake = Lakehouse.create(Path(home))  # refuses a protected home before anything is read
    cal, problems = EgxCalendar.load(), []
    frames, files = [], {}  # frames: (source_id, root, df); files: source_id -> [(rel path, sha)]
    bars, _, prov = collector_bars(collector_root, calendar=cal, problems=problems)
    for sid, g in bars.groupby("source_id"):
        frames.append((sid, collector_root, g))
        files[sid] = [f for p in prov if p["source_id"] == sid for f in p["files"]]
    if eodhd_root:
        e, _, prov_e = eodhd_bars(eodhd_root, calendar=cal, problems=problems)
        if not e.empty:
            frames.append(("EODHD", eodhd_root, e))
            files["EODHD"] = [f for p in prov_e for f in p["files"]]
    batches, sources = [], {}
    for sid, root, df in frames:
        df = df.assign(volume=df["volume"].astype("Int64"))
        r = lake.append("bars_raw", df, source_id=sid, source_path=str(root), source_sha256=combined_sha(files[sid]),
                        recorded_at=now)
        batches.append({"table": "bars_raw", "source_id": sid, "batch_id": r.batch_id, "rows": r.row_count, "created": r.created})
        sources[sid] = _source_stats(df)
    if frames:
        allbars = pd.concat([f[2] for f in frames], ignore_index=True)
        sec = security_rows(collector_root, expansion_root, allbars, calendar=cal, problems=problems)
        r = lake.append("securities", sec, source_id="SECURITY_MASTER", source_path=str(expansion_root or collector_root),
                        source_sha256=combined_sha(_master_files(collector_root, expansion_root)), recorded_at=now)
        batches.append({"table": "securities", "source_id": "SECURITY_MASTER", "batch_id": r.batch_id, "rows": r.row_count,
                        "created": r.created})
    cons = consensus_summary(lake, now)
    stamp = now.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    reports = Path(lake.home) / "reports"
    reports.mkdir(exist_ok=True)
    bars_report, cons_report = reports / f"bars_build_{stamp}.json", reports / f"consensus_summary_{stamp}.json"
    summary = {"stamp": stamp, "sources": sources, "batches": batches, "problems": problems,
               "reports": {"bars_build": str(bars_report), "consensus_summary": str(cons_report)}}
    bars_report.write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
    cons_report.write_text(json.dumps(cons, indent=2, default=str), encoding="utf-8")
    return {**summary, "consensus": cons}
