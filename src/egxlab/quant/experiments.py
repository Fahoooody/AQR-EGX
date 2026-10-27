"""Saved, reproducible quant experiments (DR-011).

Experiments live in their own home (``<folder>/quant.sqlite`` + ``<folder>/experiments/<id>/``), never in a ledger or
report home. An experiment's id is the content hash of (engine, engine version, panel digest, parameters, seed, cost
assumptions): running the same thing again is a no-op that returns the stored record, and a different input is a new
record. Records are append-only ``docs`` rows; artifacts (CSV tables, JSON) are written once into a new folder and
verified by sha256 when read. A FAILED or REFUSED run is recorded too, with its reason.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import time
import uuid
from pathlib import Path
from typing import Any

import pandas as pd
from pydantic import Field

from egxlab import contracts as C
from egxlab.contracts import content_hash, utcnow
from egxlab.db.store import Store

EXPERIMENT_VERSION = "quant-experiment/1"
DB_NAME = "quant.sqlite"


class QuantExperiment(C.Record):
    experiment_id: str
    version: str = EXPERIMENT_VERSION
    engine: str
    engine_version: str
    origin: str                                   # SYNTHETIC | DEMO | STAGED_RESEARCH | HYPOTHETICAL_INPUTS
    label: str
    panel: dict[str, Any] | None = None           # panel.describe() (digest, sessions, provenance) or None
    params: dict[str, Any]
    seed: int | None = None
    costs: dict[str, Any] | None = None
    status: str                                   # SUCCEEDED | FAILED | REFUSED
    error: str | None = None
    summary: dict[str, Any] = Field(default_factory=dict)
    artifacts: dict[str, dict[str, Any]] = Field(default_factory=dict)   # name -> {path, sha256, rows, kind}
    limitations: list[str] = Field(default_factory=list)
    capability: dict[str, str] = Field(default_factory=dict)
    code_revision: str
    created_at_utc: str


def experiment_id(engine: str, engine_version: str, panel_digest: str | None, params: dict[str, Any], seed: int | None,
                  costs: dict[str, Any] | None) -> str:
    return "qx_" + content_hash([EXPERIMENT_VERSION, engine, engine_version, panel_digest, params, seed, costs])[:24]


def _replace_dir(src: Path, dst: Path, attempts: int = 10) -> None:
    """``os.replace`` for a directory, retried briefly on PermissionError.

    On Windows a scanner or indexer holding a handle on a just-written file fails the directory rename with WinError
    5 (measured: the same save succeeded six times in a plain session and failed inside a longer pytest run, twice in
    a row). The retry is bounded and the last error is re-raised, never swallowed: a genuine permission problem still
    surfaces."""
    for i in range(attempts):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if i == attempts - 1:
                raise
            time.sleep(0.02 * (i + 1))


class QuantHome:
    """A folder holding the experiment register; opened with the writer lock only to save."""

    def __init__(self, folder: Path | str):
        self.folder = Path(folder)

    @property
    def db(self) -> Path:
        return self.folder / DB_NAME

    def _open(self, write: bool) -> Store:
        if write:
            return Store.open(self.db)
        if not self.db.exists():
            raise FileNotFoundError(f"no quant experiments yet in {self.folder}")
        return Store.open_readonly(self.db)

    def get(self, eid: str) -> QuantExperiment | None:
        if not self.db.exists():
            return None
        s = self._open(False)
        try:
            return s.get(QuantExperiment, eid)
        finally:
            s.close()

    def list(self) -> list[QuantExperiment]:
        if not self.db.exists():
            return []
        s = self._open(False)
        try:
            return list(reversed(s.query(QuantExperiment)))
        finally:
            s.close()

    def _open_locked(self) -> Store:
        """The register's writer, waiting briefly for another saver (saves are short) instead of failing."""
        from egxlab.db.store import WriterLocked

        for _ in range(400):
            try:
                return Store.open(self.db)
            except WriterLocked:
                time.sleep(0.05)
        return Store.open(self.db)

    def save(self, rec: QuantExperiment, artifacts: dict[str, Any]) -> tuple[QuantExperiment, bool]:
        """Under the register's writer lock: return the stored record if the id exists, else write the artifacts into
        a new folder and append the record (identical concurrent saves are serialised; one wins)."""
        files: dict[str, bytes] = {}
        meta: dict[str, dict[str, Any]] = {}
        for name, obj in artifacts.items():
            if isinstance(obj, pd.DataFrame):
                buf = io.StringIO()
                obj.to_csv(buf, index=True, lineterminator="\n")
                data, fname, kind, rows = buf.getvalue().encode("utf-8"), f"{name}.csv", "table", len(obj)
            else:
                data = json.dumps(obj, indent=1, ensure_ascii=False, default=str, sort_keys=True).encode("utf-8")
                fname, kind, rows = f"{name}.json", "json", None
            files[fname] = data
            meta[name] = {"path": f"experiments/{rec.experiment_id}/{fname}",
                          "sha256": hashlib.sha256(data).hexdigest(), "kind": kind, "rows": rows}
        self.folder.mkdir(parents=True, exist_ok=True)
        s = self._open_locked()
        try:
            stored = s.get(QuantExperiment, rec.experiment_id)
            if stored is not None:
                return stored, False
            final = self.folder / "experiments" / rec.experiment_id
            if final.exists():                   # a crashed earlier save: kept for inspection, never reused
                shutil.move(str(final), str(final.with_name(final.name + f".orphan{uuid.uuid4().hex[:8]}")))
            tmp = final.with_name(final.name + f".tmp{os.getpid()}.{uuid.uuid4().hex[:8]}")
            tmp.mkdir(parents=True)
            for fname, data in files.items():
                (tmp / fname).write_bytes(data)
            _replace_dir(tmp, final)
            rec = rec.model_copy(update={"artifacts": meta})
            with s.tx():
                s.put(rec, id_field="experiment_id")
            return rec, True
        finally:
            s.close()

    def artifact(self, eid: str, name: str) -> tuple[bytes, dict[str, Any]]:
        rec = self.get(eid)
        if rec is None or name not in rec.artifacts:
            raise KeyError(f"no artifact {name!r} for experiment {eid}")
        meta = rec.artifacts[name]
        data = (self.folder / meta["path"]).read_bytes()
        if hashlib.sha256(data).hexdigest() != meta["sha256"]:
            raise ValueError(f"artifact {name} of {eid} does not match its recorded sha256")
        return data, meta

    def table(self, eid: str, name: str) -> pd.DataFrame:
        data, meta = self.artifact(eid, name)
        if meta["kind"] != "table":
            raise ValueError(f"{name} is not a table")
        return pd.read_csv(io.BytesIO(data), index_col=0)

    # ------------------------------------------------------- the same register, other record kinds (DR-014)
    # A preset and a study live in the SAME register as the experiments they describe: one home, one writer lock,
    # one append-only docs table. ``kind`` is the record class name, so no schema migration is needed and no second
    # registry is created.
    def put(self, rec: C.Record, id_field: str) -> tuple[C.Record, bool]:
        """Append a non-experiment record (a preset or a study); an identical id is a no-op."""
        self.folder.mkdir(parents=True, exist_ok=True)
        s = self._open_locked()
        try:
            stored = s.get(type(rec), getattr(rec, id_field))
            if stored is not None:
                return stored, False
            with s.tx():
                s.put(rec, id_field=id_field)
            return rec, True
        finally:
            s.close()

    def get_kind(self, cls: type, rid: str) -> Any:
        if not self.db.exists():
            return None
        s = self._open(False)
        try:
            return s.get(cls, rid)
        finally:
            s.close()

    def list_kind(self, cls: type) -> list[Any]:
        if not self.db.exists():
            return []
        s = self._open(False)
        try:
            return list(reversed(s.query(cls)))
        finally:
            s.close()


def new_record(**kw: Any) -> QuantExperiment:
    return QuantExperiment(created_at_utc=utcnow().isoformat(), **kw)


__all__ = ["QuantExperiment", "QuantHome", "experiment_id", "new_record", "EXPERIMENT_VERSION"]