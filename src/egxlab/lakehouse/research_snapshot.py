"""Materialised research snapshot: consensus bars and returns as of one knowledge time, written once to
home/derived/research_snapshot_<knowledge_ts to the microsecond, UTC>/ with a manifest (input batch hashes, excluded
batches, output hashes). The folder name carries knowledge_ts, not build time. A snapshot folder is never overwritten;
nothing with available_at after knowledge_ts can enter it (as-of reads). Excluded batches (exclusions.jsonl) are not read."""
import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from .asof import actions_asof, bars_asof, macro_asof
from .build import _tiers
from .consensus import ConsensusRule
from .numeraire import return_views
from .returns import total_returns
from .sources.actions import reconcile_actions
from .store import Lakehouse

PREFIX = "research_snapshot_"
READ_TABLES = ("bars_raw", "corporate_actions", "macro_series")  # the only tables the snapshot reads
MACRO = dict(tbill_series="EG.TBILL.YIELD.MONTHLY", cpi_series="EG.CPI.INDEX", fx_series="EG.USDEGP.DAILY")
RETURNS_COLS = ["isin", "trade_date", "prev_date", "gap_days", "close", "prev_close", "split_factor", "dividend", "ret",
                "ret_nominal", "rf", "ret_excess", "ret_real", "ret_usd", "tier_t", "tier_prev", "flags", "bar_flags_t", "bar_flags_prev"]


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _git_head() -> str | None:
    try:
        r = subprocess.run(["git", "rev-parse", "HEAD"], cwd=Path(__file__).parent, capture_output=True, text=True, timeout=10)
        return r.stdout.strip() or None if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def build_research_snapshot(home, *, knowledge_ts: datetime, rule: ConsensusRule = ConsensusRule(),
                            allowed_tiers=("A", "B", "C")) -> dict:
    if knowledge_ts.tzinfo is None:
        raise ValueError("knowledge_ts must be timezone-aware")
    lake = Lakehouse.create(Path(home))
    out = lake.home / "derived" / (PREFIX + knowledge_ts.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))
    if out.exists():
        raise FileExistsError(f"{out} exists; a snapshot is never overwritten")
    excluded = lake.excluded_batches()
    batches = [{"file": f"{p.parent.name}/{p.name}", "sha256": _sha(p)}
               for t in READ_TABLES for p in sorted((lake.home / "batches" / t).glob("*.parquet")) if p.stem not in excluded]
    con = lake.connect()
    try:
        bars, acts, macro = bars_asof(con, knowledge_ts), actions_asof(con, knowledge_ts), macro_asof(con, knowledge_ts)
    finally:
        con.close()
    cons = _tiers(bars, rule).sort_values(["isin", "trade_date"]).reset_index(drop=True)
    ccy = bars.dropna(subset=["currency"]).groupby("isin")["currency"].agg(lambda s: s.mode().iloc[0]).to_dict()
    ret = return_views(total_returns(cons, reconcile_actions(acts), allowed_tiers=allowed_tiers, currency=ccy), macro,
                       **MACRO)[RETURNS_COLS]
    out.mkdir(parents=True)
    ret.to_parquet(out / "returns.parquet", index=False)
    cons.to_parquet(out / "consensus.parquet", index=False)
    files = {n: _sha(out / n) for n in ("consensus.parquet", "returns.parquet")}
    manifest = {"snapshot_id": out.name, "knowledge_ts": knowledge_ts.astimezone(timezone.utc).isoformat(),
                "rule_version": rule.version, "rel_tol": rule.rel_tol, "authority": list(rule.authority),
                "allowed_tiers": list(allowed_tiers), "input_batches": batches,
                "excluded_batches": [{"batch_id": b, "reason": r["reason"]} for b, r in sorted(excluded.items())],
                "ex_post_columns": ["ret_real", "ret_usd"], "causal_columns": ["ret", "ret_nominal", "rf", "ret_excess"],
                "vendor_revisions_dated": False,
                "vendor_revisions_note": "A bar is available at its session close, but its values may come from a later vendor "
                                         "capture (observed_at is not a gate), so later vendor revisions are not dated.",
                "output_sha256": files,
                "row_counts": {"consensus": len(cons), "returns": len(ret)}, "code_git_commit": _git_head(),
                "snapshot_sha256": hashlib.sha256("".join(sorted(files.values())).encode()).hexdigest()}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest
