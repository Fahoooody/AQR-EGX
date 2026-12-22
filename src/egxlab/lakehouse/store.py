"""Append-only Parquet batches + manifests under a lakehouse home. DuckDB reads them through views."""
import hashlib
import json
import os
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

import duckdb
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from egxlab.config import ROOT

from .schema import NOT_SUPPLIED, SCHEMA_VERSION, SCHEMAS, TABLE_KEYS, TS

_PROTECTED = (ROOT.resolve(), Path("C:/Users/mofah/Desktop/AQR-EGX/data").resolve())
_PROTECTED_PART = "egx_collection_v1"


@dataclass(frozen=True)
class BatchReceipt:
    batch_id: str
    table: str
    source_id: str
    row_count: int
    batch_sha256: str
    created: bool  # False when the batch already existed (idempotent retry)


def _canon(v):
    if isinstance(v, datetime):
        return v.astimezone(timezone.utc).isoformat()
    if isinstance(v, date):
        return v.isoformat()
    return str(v) if isinstance(v, Decimal) else v


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _atomic(path: Path, write) -> None:
    tmp = path.with_name(path.name + ".tmp")
    write(tmp)
    os.replace(tmp, path)


class Lakehouse:
    def __init__(self, home: Path):
        self.home = Path(home)

    @classmethod
    def create(cls, home: Path) -> "Lakehouse":
        resolved = Path(home).resolve()
        for p in _PROTECTED:
            if resolved == p or p in resolved.parents:
                raise ValueError(f"lakehouse home may not be inside {p}")
        if _PROTECTED_PART in resolved.parts:
            raise ValueError("lakehouse home may not be inside the collector output")
        lake = cls(resolved)
        for t in SCHEMAS:
            (resolved / "batches" / t).mkdir(parents=True, exist_ok=True)
        (resolved / "manifests").mkdir(parents=True, exist_ok=True)
        if not (resolved / "lake.duckdb").exists():
            duckdb.connect(str(resolved / "lake.duckdb")).close()
        return lake

    def append(self, table: str, rows: pd.DataFrame, *, source_id: str, source_path: str, source_sha256: str,
               recorded_at: datetime, only_new: bool = False) -> BatchReceipt:
        """only_new leaves out rows the store already holds as the newest recording of the same observation, so a full
        re-read of a source adds only what changed; as-of reads return the same rows either way."""
        schema = SCHEMAS[table]
        data_cols = [f.name for f in schema if f.name not in NOT_SUPPLIED]
        if set(rows.columns) != set(data_cols):
            raise ValueError(f"{table}: columns must be exactly {data_cols}; missing "
                             f"{sorted(set(data_cols) - set(rows.columns))}, extra {sorted(set(rows.columns) - set(data_cols))}")
        if recorded_at.tzinfo is None:
            raise ValueError("recorded_at must be timezone-aware")
        if (rows["source_id"] != source_id).any():
            raise ValueError("source_id column must equal the source_id argument")
        if any(v.tzinfo is None for v in rows["available_at"]):
            raise ValueError("available_at values must be timezone-aware")
        cols = {}
        for name in data_cols:
            typ = schema.field(name).type
            vals = [None if pd.isna(v) else v for v in rows[name]]
            if pa.types.is_decimal(typ):
                vals = [v if v is None or isinstance(v, Decimal) else Decimal(str(v)) for v in vals]
            cols[name] = pa.array(vals, type=typ)
        tbl = pa.table(cols)
        py = tbl.to_pylist()
        hashes = [hashlib.sha256(json.dumps([_canon(r[c]) for c in data_cols], separators=(",", ":")).encode()).hexdigest()
                  for r in py]
        if only_new:
            known = self._known_hashes(table, source_id)
            keep = [h not in known for h in hashes]
            tbl, hashes = tbl.filter(pa.array(keep, type=pa.bool_())), [h for h, k in zip(hashes, keep) if k]
            if not hashes:
                return BatchReceipt("", table, source_id, 0, "", False)
        batch_id = hashlib.sha256("|".join(sorted(hashes) + [table, source_id]).encode()).hexdigest()[:24]
        manifest = self.home / "manifests" / f"{batch_id}.json"
        excluded = self.excluded_batches() if only_new else ()
        while only_new and manifest.exists() and batch_id not in excluded:
            # the same rows were stored before and replaced since: a new recording, not a retry. An excluded id ends the chain.
            batch_id = hashlib.sha256(f"{batch_id}|again".encode()).hexdigest()[:24]
            manifest = self.home / "manifests" / f"{batch_id}.json"
        parquet = self.home / "batches" / table / f"{batch_id}.parquet"
        if manifest.exists():
            m = json.loads(manifest.read_text(encoding="utf-8"))
            return BatchReceipt(batch_id, table, m["source_id"], m["row_count"], m["batch_sha256"], False)
        n = len(hashes)
        tbl = (tbl.append_column("recorded_at", pa.array([recorded_at] * n, type=TS))
               .append_column("batch_id", pa.array([batch_id] * n, type=pa.string()))
               .append_column("row_sha256", pa.array(hashes, type=pa.string())))
        tbl = tbl.select([f.name for f in schema]).sort_by([(k, "ascending") for k in TABLE_KEYS[table]]
                                                           + [("row_sha256", "ascending")])
        # an orphan parquet without a manifest is an interrupted write, so replacing it is safe
        _atomic(parquet, lambda p: pq.write_table(tbl, p))
        info = {"table": table, "source_id": source_id, "source_path": source_path, "source_sha256": source_sha256,
                "row_count": n, "batch_id": batch_id, "batch_sha256": _sha(parquet),
                "recorded_at": recorded_at.astimezone(timezone.utc).isoformat(), "schema_version": SCHEMA_VERSION}
        _atomic(manifest, lambda p: p.write_text(json.dumps(info, indent=2, sort_keys=True), encoding="utf-8"))
        return BatchReceipt(batch_id, table, source_id, n, info["batch_sha256"], True)

    def _known_hashes(self, table: str, source_id: str) -> set[str]:
        """Rows that are still the newest recording of their (key, available_at, observed_at): the only ones safe to skip,
        because as-of reads break a tie on recorded_at."""
        part = ", ".join([*TABLE_KEYS[table], "available_at", "observed_at"])
        con = self.connect()
        try:
            return {r[0] for r in con.execute(
                f"SELECT row_sha256 FROM {table} WHERE source_id = ? "
                f"QUALIFY recorded_at = max(recorded_at) OVER (PARTITION BY {part})", [source_id]).fetchall()}
        finally:
            con.close()

    def excluded_batches(self) -> dict[str, dict]:
        """Batch ids withdrawn from every read, from the append-only `exclusions.jsonl` (one JSON object per line:
        batch_id, reason, excluded_at, by). Batches are never deleted; an exclusion is the audit trail."""
        f = self.home / "exclusions.jsonl"
        if not f.exists():
            return {}
        out = {}
        for line in f.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                out[rec["batch_id"]] = rec
        return out

    def exclude_batch(self, batch_id: str, *, reason: str, by: str, excluded_at: datetime) -> None:
        if excluded_at.tzinfo is None or not reason.strip():
            raise ValueError("an exclusion needs a reason and a timezone-aware time")
        if not (self.home / "manifests" / f"{batch_id}.json").exists():
            raise ValueError(f"no batch {batch_id} in this lakehouse")
        if batch_id in self.excluded_batches():
            return
        rec = {"batch_id": batch_id, "reason": reason, "by": by, "excluded_at": excluded_at.isoformat()}
        with (self.home / "exclusions.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, sort_keys=True) + "\n")

    def connect(self, read_only: bool = True) -> duckdb.DuckDBPyConnection:
        """Connection with one TEMP view per table over the Parquet batches (minus excluded batches); the DuckDB file
        stays empty."""
        con = duckdb.connect(str(self.home / "lake.duckdb"), read_only=read_only)
        excluded = set(self.excluded_batches())
        for t, schema in SCHEMAS.items():
            files = sorted(p.as_posix() for p in (self.home / "batches" / t).glob("*.parquet") if p.stem not in excluded)
            if files:
                lst = ", ".join("'" + f.replace("'", "''") + "'" for f in files)
                con.execute(f"CREATE OR REPLACE TEMP VIEW {t} AS SELECT * FROM read_parquet([{lst}], union_by_name=true)")
            else:
                con.register(t, schema.empty_table())
        snap = self._latest_snapshot()
        for name in ("consensus", "returns"):
            if snap:  # the newest completed research snapshot, tagged with its folder name and manifest hash
                f = (snap / f"{name}.parquet").as_posix().replace("'", "''")
                sha = json.loads((snap / "manifest.json").read_text(encoding="utf-8"))["snapshot_sha256"]
                con.execute(f"CREATE OR REPLACE TEMP VIEW research_{name} AS SELECT *, '{snap.name}' AS snapshot_id, "
                            f"'{sha}' AS snapshot_sha256 FROM read_parquet('{f}')")
        return con

    def _latest_snapshot(self) -> Path | None:
        done = sorted(p for p in (self.home / "derived").glob("research_snapshot_*") if (p / "manifest.json").is_file())
        return done[-1] if done else None
