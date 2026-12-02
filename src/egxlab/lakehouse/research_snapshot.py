"""Materialised research snapshot: consensus bars and returns as of one knowledge time, written once to
home/derived/research_snapshot_<knowledge_ts>/ with a manifest (input batch hashes, output hashes). A snapshot
folder is never overwritten; nothing with available_at after knowledge_ts can enter it (as-of reads)."""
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
MACRO = dict(tbill_series="EG.TBILL.YIELD.MONTHLY", cpi_series="EG.CPI.INDEX", fx_series="EG.USDEGP.DAILY")
RETURNS_COLS = ["isin", "trade_date", "prev_date", "gap_days", "close", "prev_close", "split_factor", "dividend", "ret",
                "ret_nominal", "rf", "ret_excess", "ret_real", "ret_usd", "tier_t", "tier_prev", "flags"]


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
    out = lake.home / "derived" / (PREFIX + knowledge_ts.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ"))
    if out.exists():
        raise FileExistsError(f"{out} exists; a snapshot is never overwritten")
    batches = [{"file": f"{p.parent.name}/{p.name}", "sha256": _sha(p)}
               for p in sorted((lake.home / "batches").glob("*/*.parquet"))]
    con = lake.connect()
    try:
        bars, acts, macro = bars_asof(con, knowledge_ts), actions_asof(con, knowledge_ts), macro_asof(con, knowledge_ts)
    finally:
        con.close()
    cons = _tiers(bars, rule).sort_values(["isin", "trade_date"]).reset_index(drop=True)
    ret = return_views(total_returns(cons, reconcile_actions(acts), allowed_tiers=allowed_tiers), macro, **MACRO)[RETURNS_COLS]
    out.mkdir(parents=True)
    ret.to_parquet(out / "returns.parquet", index=False)
    cons.to_parquet(out / "consensus.parquet", index=False)
    files = {n: _sha(out / n) for n in ("consensus.parquet", "returns.parquet")}
    manifest = {"snapshot_id": out.name, "knowledge_ts": knowledge_ts.astimezone(timezone.utc).isoformat(),
                "rule_version": rule.version, "rel_tol": rule.rel_tol, "authority": list(rule.authority),
                "allowed_tiers": list(allowed_tiers), "input_batches": batches, "output_sha256": files,
                "row_counts": {"consensus": len(cons), "returns": len(ret)}, "code_git_commit": _git_head(),
                "snapshot_sha256": hashlib.sha256("".join(sorted(files.values())).encode()).hexdigest()}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest
