r"""Offline bridge: the local research collector's recorded observations -> the expansion package's parsing/validation flow.

This module is DATA LINEAGE / INTEGRATION software only. It admits nothing for investment use, makes no network request,
and writes only into the integration home it is given. It does NOT establish historical availability, adjustment
correctness, complete EGX coverage or backtest/recommendation admission; every record says so and no use is promoted.

Contract (the starting point was the expansion package's ``integration/collector_patch_spec.md`` plus the independent
review's refinements; the refinements below take precedence):

Inputs, strictly READ ONLY (``egx_collection_v1``)
    ``data/manifest.sqlite`` is read through a consistent snapshot: it is opened with SQLite URI ``mode=ro`` and copied with
    the sqlite3 backup API into a temporary file (:func:`snapshot`); everything is then read from that copy. The importer
    never writes to the collector, never takes its lock and never follows paths stored inside the database: payloads are
    found only by content address, ``data/raw/<sha256[:2]>/<sha256>.bin``. Input fingerprints (manifest, every file under
    ``data/raw`` and ``data/captures``, the expansion files read) are taken before and after and written to
    ``<dest>/evidence/``. A change between them is reported, not hidden (the collector's own scheduled run may cause one).

Observation identity
    One :class:`CollectorObservation` per physical call: the collector's ``provider_calls.id`` plus its attempt id (an
    attempt that has a payload but no ``provider_calls`` row, e.g. a cache replay, is recorded as its own observation kind
    and as a provenance gap; so is a capture with no attempt). Identity is never ``(URL, timestamp, hash)``. Identical bytes
    from distinct calls are DISTINCT observations that share one :class:`CollectorBlob`. An exact repeated import adds no
    row. If the collector's evidence for an already-imported call has since changed, a new revision of that observation is
    appended (the earlier revision is kept) together with an informational gap naming the changed fields.

Times (never conflated)
    ``request_started_at_utc`` is ``provider_calls.started_at_utc``; ``response_finished_at_utc`` is the attempt's
    ``finished_at_utc`` only when that attempt made exactly one call (an attempt-level finish does not describe each of
    several calls; it is still kept as ``attempt_finished_at_utc``); ``imported_at_utc`` is when this bridge first held the
    record. ``available_at_utc`` is ALWAYS null and ``availability_status`` is ``UNKNOWN``: request start is never treated
    as availability, and a missing finish/availability time stays null.

Security resolution
    Through the observation's own attempt -> task -> collector ``securities`` row (isin, symbol, currency), cross-checked
    against the symbol/ISIN embedded in the URL and in the attempt's provenance. Never by joining on a blob hash (one
    payload may serve several observations, e.g. one 404 body for several symbols). A call with no attempt/task/security is
    ``UNRESOLVED``; contradictory evidence is ``AMBIGUOUS``; a market-wide snapshot is ``NOT_APPLICABLE_MULTI_SECURITY``.
    Each is recorded explicitly (and, for unresolved/ambiguous, as a :class:`BridgeGap`).

Collector verdicts travel unchanged
    ``captures.quality_status`` and ``admission`` are carried verbatim; a quarantine stays a quarantine
    (``quarantined`` is true and its basis is listed). The bridge's own label is always ``RESEARCH_ONLY_NOT_ADMITTED``.

Integrity
    A blob that is missing, unreadable, declared with an invalid hash, or whose bytes do not hash to the declared digest
    produces a recorded gap. It is never repaired, never refetched and never imported under the wrong hash (nothing is
    derived from it and its bytes are not copied). Verified payloads are copied into ``<dest>/blobs/`` (content-addressed).

Derivation
    Yahoo chart payloads are parsed by the controlled copy of the owner's own parser
    (:mod:`egxlab.staging.expansion_parsers`); each distinct blob gets one :class:`BridgeDerivation` under the bridge's OWN
    transformation identity (:func:`transformation_identity`: module version + sha256 of the copied parser source + Python
    version). A changed payload for an already-seen URL is a new blob and therefore a new derivation; earlier ones are kept
    and the chain is visible through ``lineage_key`` / ``prior_observation_id`` / ``payload_changed_vs_prior``. Payloads
    with no expansion parser (EGX JSON, archives) are recorded as such, not parsed. Price basis and adjustment basis stay
    ``UNKNOWN``; provider corporate actions are kept as stated and never applied.

Provider dependence
    Yahoo-derived data share one upstream with the expansion package's own Yahoo captures; they are not independent
    corroboration. Independence of the EGX route is not established. ``independent_corroboration`` is always false.

Destination
    A new, separate home (``bridge.sqlite`` via the project's :class:`~egxlab.db.store.Store`, ``bridge_status.json``,
    ``blobs/``, ``derivations/``, ``evidence/``). A destination that already holds a daily report or ledger database, or that
    lies inside (or contains) the collector or the expansion package, is refused before anything is written.

API: :func:`snapshot`, :func:`import_collector`, :func:`status` (read-only, never writes), :func:`main`.
Run: ``python -m egxlab.staging.collector_bridge import --collector-root <egx_collection_v1> --dest <home>`` and
``... status --dest <home>``.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import platform
import re
import shutil
import sqlite3
import sys
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable, Iterator
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit

from pydantic import Field, field_validator

from egxlab import contracts as C
from egxlab.config import ROOT
from egxlab.contracts import canonical_json, content_hash
from egxlab.db.store import Store
from egxlab.staging import expansion_parsers as XP

BRIDGE_VERSION = "collector_bridge/1.0.0"    # bump whenever derivation or record logic changes
STATUS_SCHEMA = "collector_bridge_status/1"
FINGERPRINT_SCHEMA = "collector_bridge_input_fingerprints/1"
DB_NAME = "bridge.sqlite"
STATUS_NAME = "bridge_status.json"
EXPANSION_DEFAULT_ROOT = Path(os.environ.get("EGXLAB_EXPANSION_ROOT") or (ROOT / "data" / "egx_data_expansion"))
PROTECTED_ROOTS_ENV = "EGXLAB_PROTECTED_ROOTS"      # os.pathsep-separated extra folders a destination may never be inside
EMPTY_INSTANCE = "collector_empty"
USES = ("inspect", "close_only_descriptive", "ohlc_analysis", "backtest", "recommendation")
BRIDGE_USE_STATUS = "RESEARCH_ONLY_NOT_ADMITTED"

LIMITS = (
    "This bridge is data lineage/integration software only. It admits nothing for investment use.",
    "It does not establish historical availability: request-start, response-finished and import times are separate fields and "
    "none of them is treated as the time the data became public (available_at is always null/UNKNOWN).",
    "It does not establish adjustment correctness: price basis and adjustment basis stay UNKNOWN; provider adjusted closes and "
    "corporate actions are kept as stated and never applied.",
    "It does not establish complete EGX coverage: the collector holds a sample of securities and a current-snapshot security "
    "master (survivorship bias).",
    "It does not establish backtest admission or recommendation admission; no observation is eligible for either use.",
    "Yahoo-derived data share one upstream (also with the expansion package's own Yahoo captures); they are not independent "
    "corroboration. Independence of the EGX route is not established either.",
)

_SHA_RE = re.compile(r"^[0-9a-f]{64}$")
_UTC = timezone.utc

REQUIRED_COLUMNS: dict[str, tuple[str, ...]] = {
    "provider_calls": ("id", "source", "attempt_id", "utc_day", "cairo_day", "started_at_utc", "source_url", "http_status",
                       "raw_sha256", "bytes", "error"),
    "attempts": ("id", "task_id", "origin", "started_at_utc", "cairo_day", "finished_at_utc", "status", "http_status",
                 "source_url", "raw_sha256", "bytes", "capture_path", "provenance_json", "error"),
    "captures": ("id", "attempt_id", "raw_sha256", "rows_path", "events_path", "quality_path", "row_count", "first_date",
                 "last_date", "quality_status", "admission"),
    "archive_imports": ("id", "raw_sha256", "dataset_json", "raw_file", "inventory_path", "imported_from", "imported_at_utc",
                        "status", "admission"),
    "securities": ("isin", "symbol", "name", "currency", "mapping_json", "mapping_sha256", "mapping_observed_at_utc",
                   "active_current"),
    "tasks": ("id", "source", "kind", "key", "isin", "symbol", "day_key", "state"),
    "source_state": ("source", "cooldown_until_utc", "last_call_at_utc", "eligibility_json"),
}
EVIDENCE_TABLES = ("provider_calls", "attempts", "captures", "archive_imports", "securities")   # digest scope (+ immutable task fields)

# Gap kinds. Severity decides which uses a gap blocks (see ``_BLOCKS``).
GAP_SEVERITY: dict[str, str] = {
    "BLOB_MISSING": "INTEGRITY", "BLOB_UNREADABLE": "INTEGRITY", "BLOB_HASH_MISMATCH": "INTEGRITY",
    "BLOB_HASH_INVALID": "INTEGRITY", "PAYLOAD_NOT_RECORDED": "INTEGRITY", "DECLARED_SIZE_MISMATCH": "INTEGRITY",
    "CALL_ATTEMPT_HASH_DISAGREE": "INTEGRITY", "BRIDGE_FILE_CORRUPT": "INTEGRITY",
    "CALL_WITHOUT_ATTEMPT": "PROVENANCE", "ATTEMPT_WITHOUT_PROVIDER_CALL": "PROVENANCE", "CAPTURE_WITHOUT_ATTEMPT": "PROVENANCE",
    "ATTEMPT_WITHOUT_TASK": "PROVENANCE", "PROVENANCE_JSON_INVALID": "PROVENANCE", "TIMESTAMP_INVALID": "PROVENANCE",
    "CAPTURE_BLOB_DIFFERS_FROM_CALL": "PROVENANCE",
    "MAPPING_UNRESOLVED": "MAPPING", "MAPPING_AMBIGUOUS": "MAPPING", "CURRENCY_MISMATCH": "MAPPING",
    "CROSSCHECK_MISMATCH": "CROSSCHECK",
    "RESPONSE_FINISH_MISSING": "INCOMPLETE",
    "OBSERVATION_REVISED": "INFO",
}
_BLOCKS = {  # severity -> uses it blocks
    "INTEGRITY": ("inspect", "close_only_descriptive", "ohlc_analysis"),
    "PROVENANCE": ("close_only_descriptive", "ohlc_analysis"),
    "MAPPING": ("close_only_descriptive", "ohlc_analysis"),
    "CROSSCHECK": ("close_only_descriptive", "ohlc_analysis"),
    "INCOMPLETE": (), "INFO": (),
}


class DestinationRefused(PermissionError):
    """The destination is not a safe, separate integration home."""


class CollectorSchemaError(RuntimeError):
    """The collector's manifest does not have the tables/columns this bridge reads."""


class BridgeEnvironmentError(RuntimeError):
    """The environment cannot reproduce the parser's semantics (e.g. no Africa/Cairo zone); nothing was imported."""


# ----------------------------------------------------------------------------------------------------- records
class _BridgeRecord(C.Record):
    origin: C.Origin = C.Origin.REAL
    imported_at_utc: str
    evidence_digest: str


class CollectorBlob(_BridgeRecord):
    """One verification outcome for one content address. A later outcome for the same address is a new record."""

    blob_id: str
    sha256: str | None                    # as declared by the collector (None only if no hash was declared)
    status: str                           # VERIFIED | MISSING | UNREADABLE | HASH_MISMATCH | HASH_INVALID
    actual_sha256: str | None = None      # hash of the bytes actually found (differs from sha256 on HASH_MISMATCH)
    size_bytes: int | None = None
    declared_sizes: list[int] = Field(default_factory=list)
    collector_relative_path: str | None = None
    materialised_relative_path: str | None = None    # only VERIFIED call payloads are copied into this home
    referenced_by: list[str] = Field(default_factory=list)


class BridgeDerivation(_BridgeRecord):
    """The output of the bridge's own transformation of one blob (one derivation per blob and transformation)."""

    derivation_id: str
    blob_sha256: str
    parser: str                           # "yahoo_chart" (the controlled copy of the owner's own parser)
    transformation_id: str
    transformation: dict[str, Any]
    status: str                           # PARSED | PARSE_FAILED
    error: str | None = None
    n_rows: int | None = None
    n_events: int | None = None
    first_row_date: str | None = None
    last_row_date: str | None = None
    first_close_date: str | None = None
    last_close_date: str | None = None
    n_null_close: int | None = None
    n_nonpositive_close: int | None = None
    n_zero_volume: int | None = None
    n_duplicate_dates: int | None = None
    n_non_monotonic_dates: int | None = None
    n_full_ohlc_rows: int | None = None
    n_ohlc_defect_rows: int | None = None
    ohlc_defect_counts: dict[str, int] = Field(default_factory=dict)
    n_degenerate_bars: int | None = None
    n_rejected_values: int | None = None
    date_label_divergences: int | None = None
    currency_reported: str | None = None
    instrument_type_reported: str | None = None
    exchange_reported: str | None = None
    price_basis: str = "UNKNOWN"
    adjustment_basis: str = "UNKNOWN"
    provider_events_applied: bool = False
    output_relative_dir: str | None = None
    file_sha256: dict[str, str] = Field(default_factory=dict)


class CollectorObservation(_BridgeRecord):
    """One physical call (or the nearest thing the collector recorded), with every time and verdict kept separate."""

    observation_id: str                   # one stored revision: <observation_key>~<revision digest>
    observation_key: str                  # the physical-call identity (stable across revisions)
    collector_instance_id: str
    observation_kind: str                 # PROVIDER_CALL | ATTEMPT_WITHOUT_CALL | CAPTURE_WITHOUT_ATTEMPT | ARCHIVE_IMPORT
    physical_call_identity: str           # e.g. "call:7/attempt:10"
    provider_call_id: int | None = None
    attempt_id: int | None = None
    task_id: int | None = None
    capture_id: int | None = None
    archive_import_id: int | None = None
    source: str | None = None
    source_url: str | None = None
    lineage_key: str | None = None
    http_status: int | None = None
    declared_bytes: int | None = None
    collector_error: str | None = None
    collector_origin: str | None = None           # network | cache (as the collector labelled the attempt)
    collector_attempt_status: str | None = None
    # --- times: separate fields, never substituted for one another
    request_started_at_utc: str | None = None     # provider_calls.started_at_utc
    attempt_started_at_utc: str | None = None     # attempts.started_at_utc (not a request start)
    response_finished_at_utc: str | None = None   # attempt finish, only when the attempt made exactly one call
    attempt_finished_at_utc: str | None = None    # attempts.finished_at_utc as recorded
    finish_basis: str = "UNKNOWN"
    utc_day: str | None = None
    cairo_day: str | None = None
    available_at_utc: str | None = None           # ALWAYS null: availability evidence is not established by the bridge
    availability_status: str = "UNKNOWN"
    collector_stated: dict[str, Any] = Field(default_factory=dict)   # provenance-stated scalars (http_date, sidecar time, ...)
    # --- payload
    blob_sha256: str | None = None
    blob_status: str = "NO_PAYLOAD_RECORDED"
    blob_actual_sha256: str | None = None
    blob_size_bytes: int | None = None
    # --- security resolution (through this observation's own attempt -> task -> securities)
    mapping_status: str = "UNRESOLVED"            # RESOLVED | UNRESOLVED | AMBIGUOUS | NOT_APPLICABLE_MULTI_SECURITY
    mapping_reason: str | None = None
    mapping_conflicts: list[str] = Field(default_factory=list)
    isin: str | None = None
    symbol: str | None = None
    currency: str | None = None
    security_name: str | None = None
    security_active_current: bool | None = None
    mapping_sha256: str | None = None
    mapping_observed_at_utc: str | None = None
    universe_status: str | None = None
    # --- the collector's verdicts, carried unchanged
    capture_quality_status: str | None = None
    capture_admission: str | None = None
    capture_row_count: int | None = None
    capture_first_date: str | None = None
    capture_last_date: str | None = None
    capture_raw_sha256: str | None = None
    capture_blob_matches_call_blob: bool | None = None
    attempt_admission: str | None = None
    quarantined: bool = False
    quarantine_basis: list[str] = Field(default_factory=list)
    bridge_use_status: str = BRIDGE_USE_STATUS
    # --- provider dependence
    upstream_provider: str = "UNKNOWN"
    independence_group: str = "UNKNOWN"
    independence_status: str = "UNKNOWN"
    independent_corroboration: bool = False
    dependence_note: str = ""
    # --- derivation / checks
    derivation_id: str | None = None
    derivation_status: str = "NOT_DERIVED"
    currency_check: str = "NOT_CHECKED"           # MATCH | MISMATCH | NOT_CHECKED
    crosscheck_status: str = "NOT_CHECKED"        # MATCH | MISMATCH | NOT_CHECKED (collector's own derived counts vs ours)
    # --- revision chain for the same lineage key
    prior_observation_id: str | None = None       # an observation_key
    payload_changed_vs_prior: bool | None = None

    @field_validator("available_at_utc")
    @classmethod
    def _never_available(cls, v: str | None) -> str | None:
        if v is not None:
            raise ValueError("the bridge never asserts availability; available_at_utc must stay null")
        return v


class BridgeGap(_BridgeRecord):
    gap_id: str
    kind: str
    severity: str                         # INTEGRITY | PROVENANCE | MAPPING | CROSSCHECK | INCOMPLETE | INFO
    subject_type: str                     # observation | blob | capture | attempt | derivation | file
    subject_id: str
    observation_key: str | None = None
    observation_revision_id: str | None = None   # the revision this gap was found on (a gap on a superseded revision is history)
    provider_call_id: int | None = None
    attempt_id: int | None = None
    capture_id: int | None = None
    blob_sha256: str | None = None
    detail: str
    evidence: dict[str, Any] = Field(default_factory=dict)


class BridgeRun(_BridgeRecord):
    """One bridge run over one distinct collector snapshot + transformation (an exact repeat is the same run)."""

    run_id: str
    collector_instance_id: str
    snapshot_digest: str
    transformation_id: str
    bridge_module_version: str
    collector_root_at_first_import: str
    source_table_counts: dict[str, int]
    totals: dict[str, int]
    inputs_before_aggregate_sha256: str
    inputs_after_aggregate_sha256: str
    inputs_unchanged: bool


# ----------------------------------------------------------------------------------------------------- helpers
def _sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _iso(dt: datetime) -> str:
    return dt.astimezone(_UTC).isoformat()


def _parse_ts(s: Any) -> datetime | None:
    if not isinstance(s, str) or not s:
        return None
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo is not None else None


def _as_int(v: Any) -> int | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _as_str(v: Any) -> str | None:
    return None if v is None else str(v)


def _norm(p: Path | str) -> str:
    return os.path.normcase(os.path.abspath(str(p)))


def _within(child: Path | str, parent: Path | str) -> bool:
    c, p = _norm(child), _norm(parent)
    return c == p or c.startswith(p.rstrip("\\/") + os.sep)


def _write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp{os.getpid()}")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def _json_bytes(obj: Any) -> bytes:
    return (json.dumps(obj, indent=1, sort_keys=True, ensure_ascii=False, default=str) + "\n").encode("utf-8")


@lru_cache(maxsize=1)
def _parser_source_sha256() -> str:
    return _sha256_bytes(Path(XP.__file__).read_bytes())


@lru_cache(maxsize=1)
def _bridge_source_sha256() -> str:
    return _sha256_bytes(Path(__file__).read_bytes())


def transformation_identity() -> dict[str, Any]:
    """This bridge's OWN transformation identity: module version string, sha256 of the copied parser source, Python version.
    It never reuses or rewrites the expansion package's fingerprints (its CPython 3.13.x identity cannot apply here)."""
    py = platform.python_version()
    tid = content_hash({"bridge_module_version": BRIDGE_VERSION, "parser_source_sha256": _parser_source_sha256(),
                        "python_version": py})
    try:
        import importlib.metadata as md

        tzdata = md.version("tzdata")
    except Exception:  # noqa: BLE001 - informational only
        tzdata = None
    origin_now: dict[str, str | None] = {}
    for name, o in XP.COPY_ORIGINS.items():
        p = Path(o["path"])
        try:
            origin_now[name] = _sha256_file(p) if p.is_file() else None
        except OSError:
            origin_now[name] = None
    return {
        "id": tid, "bridge_module_version": BRIDGE_VERSION, "parser_module": "egxlab.staging.expansion_parsers",
        "parser_source_sha256": _parser_source_sha256(), "python_version": py,
        "python_implementation": platform.python_implementation(),
        "informational_not_in_id": {"bridge_source_sha256": _bridge_source_sha256(), "tzdata_version": tzdata,
                                    "zone": "Africa/Cairo"},
        "parser_copied_from": {n: {"path": o["path"], "sha256_at_copy": o["sha256_at_copy"], "functions": o["functions"],
                                   "sha256_now": origin_now.get(n)} for n, o in XP.COPY_ORIGINS.items()},
        "note": "The bridge's own identity. The expansion package's fingerprints are never reused or rewritten.",
    }


# ----------------------------------------------------------------------------------------------------- snapshot
@dataclass
class Snapshot:
    """A temporary, private, read-only copy of the collector's manifest taken through the sqlite3 backup API."""

    path: Path
    conn: sqlite3.Connection
    source: Path
    taken_at_utc: str


def _collector_base(path: Path | str) -> Path:
    p = Path(path)
    if (p / "data" / "manifest.sqlite").is_file():
        return p
    if p.name.lower() == "data" and (p / "manifest.sqlite").is_file():
        return p.parent
    raise FileNotFoundError(f"no data/manifest.sqlite under {p}")


@contextlib.contextmanager
def snapshot(collector_root: Path | str) -> Iterator[Snapshot]:
    """Yield a read-only copy of the collector's manifest, copied with the backup API into a private temporary folder that
    is removed on exit. The source is read through ``_open_nowrite``: a clean manifest is opened ``immutable`` and a
    manifest with an active write-ahead log is read from a private copy of db+wal, so no ``-wal``/``-shm`` file is ever
    created or touched beside the collector's database (a plain ``mode=ro`` open of a WAL database would create them)."""
    base = _collector_base(collector_root)
    source = base / "data" / "manifest.sqlite"
    tmpdir = Path(tempfile.mkdtemp(prefix="egx-collector-snapshot-"))
    copy = tmpdir / "manifest_snapshot.sqlite"
    dst = conn = None
    try:
        with _open_nowrite(source) as src:
            dst = sqlite3.connect(copy)
            src.backup(dst)
        dst.execute("PRAGMA journal_mode=DELETE")
        dst.commit()
        dst.close()
        dst = None
        taken = _iso(C.utcnow())
        conn = sqlite3.connect(copy.resolve().as_uri() + "?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA query_only=ON")
        yield Snapshot(copy, conn, source, taken)
    finally:
        for h in (conn, dst):
            if h is not None:
                with contextlib.suppress(Exception):
                    h.close()
        shutil.rmtree(tmpdir, ignore_errors=True)


@dataclass
class CollectorData:
    tables: dict[str, list[dict[str, Any]]]
    counts: dict[str, int]
    digest: str
    instance_id: str
    source_state: dict[str, dict[str, Any]]


def _check_schema(conn: sqlite3.Connection) -> None:
    missing: list[str] = []
    for table, cols in REQUIRED_COLUMNS.items():
        have = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        if not have:
            missing.append(f"table {table}")
        else:
            missing += [f"{table}.{c}" for c in cols if c not in have]
    if missing:
        raise CollectorSchemaError("the collector manifest lacks " + ", ".join(missing) + "; nothing was imported")


def read_collector(conn: sqlite3.Connection) -> CollectorData:
    """Read the seven tables from a snapshot connection (also validates the schema)."""
    _check_schema(conn)
    tables = {t: [dict(r) for r in conn.execute(f"SELECT * FROM {t} ORDER BY 1")] for t in REQUIRED_COLUMNS}
    counts = {t: len(rows) for t, rows in tables.items()}
    basis: dict[str, Any] = {t: tables[t] for t in EVIDENCE_TABLES}
    basis["tasks"] = [{k: r.get(k) for k in ("id", "source", "kind", "key", "isin", "symbol", "day_key")} for r in tables["tasks"]]
    digest = content_hash(basis)
    pcs, ats, ars = tables["provider_calls"], tables["attempts"], tables["archive_imports"]
    if ats:
        a = ats[0]
        genesis: Any = ["attempt", {k: a.get(k) for k in ("id", "task_id", "origin", "started_at_utc", "cairo_day")}]
    elif pcs:
        c = pcs[0]
        genesis = ["call", {k: c.get(k) for k in ("id", "source", "attempt_id", "started_at_utc")}]
    elif ars:
        genesis = ["archive", {k: ars[0].get(k) for k in ("id", "raw_sha256", "imported_at_utc")}]
    else:
        genesis = None
    instance = EMPTY_INSTANCE if genesis is None else "collector_" + content_hash(genesis)[:16]
    state: dict[str, dict[str, Any]] = {}
    for r in tables["source_state"]:
        try:
            elig = json.loads(r.get("eligibility_json") or "{}")
        except ValueError:
            elig = {"unparseable": True}
        state[str(r["source"])] = {"cooldown_until_utc": r.get("cooldown_until_utc"), "last_call_at_utc": r.get("last_call_at_utc"),
                                   "eligibility": elig}
    return CollectorData(tables, counts, digest, instance, state)


# ----------------------------------------------------------------------------------------------------- fingerprints
def fingerprint_inputs(collector_root: Path | str, extra_paths: Iterable[Path | str] = ()) -> dict[str, Any]:
    """sha256 + size of the collector's manifest, every file under data/raw and data/captures, and the extra files read.
    ``-shm`` is volatile (SQLite maps and updates it on any WAL read) so only its size is listed; it is excluded from the
    aggregate. Reads only."""
    base = _collector_base(collector_root)
    data = base / "data"
    out: dict[str, Any] = {"schema": FINGERPRINT_SCHEMA, "collector_root": str(base), "manifest": {}, "side_files": {},
                           "volatile_not_hashed": {}, "raw": {}, "captures": {}, "extra": {}}
    m = data / "manifest.sqlite"
    out["manifest"] = {"path": "data/manifest.sqlite", "sha256": _sha256_file(m), "size": m.stat().st_size}
    for suffix in ("-wal", "-journal"):
        p = Path(str(m) + suffix)
        if p.is_file():
            out["side_files"]["manifest.sqlite" + suffix] = {"sha256": _sha256_file(p), "size": p.stat().st_size}
    shm = Path(str(m) + "-shm")
    if shm.is_file():
        out["volatile_not_hashed"]["manifest.sqlite-shm"] = {"size": shm.stat().st_size,
                                                             "reason": "SQLite wal-index; updated by any WAL reader"}
    for label, folder in (("raw", data / "raw"), ("captures", data / "captures")):
        if folder.is_dir():
            for p in sorted(folder.rglob("*")):
                if p.is_file():
                    out[label][p.relative_to(base).as_posix()] = {"sha256": _sha256_file(p), "size": p.stat().st_size}
    for ep in extra_paths:
        p = Path(ep)
        files = [p] if p.is_file() else sorted(q for q in p.rglob("*") if q.is_file()) if p.is_dir() else []
        if not files:
            out["extra"][str(p)] = {"sha256": None, "size": None, "note": "not found"}
        for f in files:
            out["extra"][str(f)] = {"sha256": _sha256_file(f), "size": f.stat().st_size}
    flat = {"manifest": out["manifest"]["sha256"],
            **{f"side:{k}": v["sha256"] for k, v in out["side_files"].items()},
            **{f"raw:{k}": v["sha256"] for k, v in out["raw"].items()},
            **{f"captures:{k}": v["sha256"] for k, v in out["captures"].items()},
            **{f"extra:{k}": v["sha256"] for k, v in out["extra"].items()}}
    out["counts"] = {"raw_files": len(out["raw"]), "capture_files": len(out["captures"]), "extra_files": len(out["extra"]),
                     "raw_bytes": sum(v["size"] for v in out["raw"].values())}
    out["aggregate_sha256"] = content_hash(flat)
    return out


def compare_fingerprints(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    changed: list[str] = []
    added: list[str] = []
    removed: list[str] = []

    def cmp(label: str, a: dict[str, Any], b: dict[str, Any]) -> None:
        for k in sorted(set(a) | set(b)):
            if k not in a:
                added.append(f"{label}:{k}")
            elif k not in b:
                removed.append(f"{label}:{k}")
            elif a[k].get("sha256") != b[k].get("sha256"):
                changed.append(f"{label}:{k}")

    cmp("manifest", {"manifest": before["manifest"]}, {"manifest": after["manifest"]})
    for label in ("side_files", "raw", "captures", "extra"):
        cmp(label, before[label], after[label])
    return {"unchanged": not (changed or added or removed), "changed": changed, "added": added, "removed": removed,
            "before_aggregate_sha256": before["aggregate_sha256"], "after_aggregate_sha256": after["aggregate_sha256"],
            "note": ("A difference is reported, not hidden. It can come from the collector's own scheduled run; the bridge "
                     "never writes to the collector, so it is not evidence of a bridge write unless the bridge's own "
                     "reads are the only activity.")}


# ----------------------------------------------------------------------------------------------------- blobs
@dataclass
class BlobCheck:
    declared: str | None
    status: str
    actual_sha256: str | None = None
    size: int | None = None
    rel_path: str | None = None


def blob_relpath(sha: str) -> str:
    return f"data/raw/{sha[:2]}/{sha}.bin"


def verify_blob(base: Path, declared: str | None, *, keep: bool = False) -> tuple[BlobCheck, bytes | None]:
    """Find a payload by content address only and re-hash it. Never repairs, never refetches."""
    if declared is None or not _SHA_RE.match(declared):
        return BlobCheck(declared, "HASH_INVALID"), None
    rel = blob_relpath(declared)
    p = base / rel
    try:
        if not p.is_file():
            return BlobCheck(declared, "MISSING", rel_path=rel), None
        size = p.stat().st_size
        if keep:
            data = p.read_bytes()
            actual = _sha256_bytes(data)
        else:
            data, actual = None, _sha256_file(p)
    except OSError:
        return BlobCheck(declared, "UNREADABLE", rel_path=rel), None
    if actual != declared:
        return BlobCheck(declared, "HASH_MISMATCH", actual, size, rel), None
    return BlobCheck(declared, "VERIFIED", actual, size, rel), data


# ----------------------------------------------------------------------------------------------------- derivation
@dataclass
class DerivedOutput:
    status: str
    error: str | None
    fields: dict[str, Any]
    files: dict[str, bytes]


def _structure(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Structural facts about parsed rows, using the copied ``ohlc_defects`` / ``is_degenerate_bar``. Nothing is imputed."""
    dates = [r["date"] for r in rows]
    closes = [r["close"] for r in rows]
    full = [r for r in rows if None not in (r["open"], r["high"], r["low"], r["close"])]
    counts: dict[str, int] = {}
    defect_rows = 0
    for r in full:
        d = XP.ohlc_defects(r["open"], r["high"], r["low"], r["close"])
        defect_rows += 1 if d else 0
        for k in d:
            counts[k] = counts.get(k, 0) + 1
    dated = [r["date"] for r in rows if r["close"] is not None]
    return {
        "n_rows": len(rows), "first_row_date": dates[0] if dates else None, "last_row_date": dates[-1] if dates else None,
        "first_close_date": dated[0] if dated else None, "last_close_date": dated[-1] if dated else None,
        "n_null_close": sum(1 for c in closes if c is None), "n_nonpositive_close": sum(1 for c in closes if c is not None and c <= 0),
        "n_zero_volume": sum(1 for r in rows if r["volume"] == 0), "n_duplicate_dates": len(dates) - len(set(dates)),
        "n_non_monotonic_dates": sum(1 for a, b in zip(dates, dates[1:]) if b <= a), "n_full_ohlc_rows": len(full),
        "n_ohlc_defect_rows": defect_rows, "ohlc_defect_counts": dict(sorted(counts.items())),
        "n_degenerate_bars": sum(1 for r in full if XP.is_degenerate_bar(r["open"], r["high"], r["low"], r["close"])),
    }


def derivation_id_for(blob_sha: str, parser: str, tid: str) -> str:
    return "drv_" + content_hash([blob_sha, parser, tid])[:24]


def derive_yahoo_chart(payload: bytes, blob_sha: str, tid: dict[str, Any]) -> DerivedOutput:
    """Parse one Yahoo chart payload with the controlled copy of the owner's parser. A payload the parser rejects (an error
    body, malformed JSON) is a recorded PARSE_FAILED derivation, not an exception. A broken environment (no Africa/Cairo
    zone) is NOT a fact about the payload and aborts the import instead."""
    did = derivation_id_for(blob_sha, "yahoo_chart", tid["id"])
    ident = {"id": tid["id"], "bridge_module_version": tid["bridge_module_version"],
             "parser_source_sha256": tid["parser_source_sha256"], "python_version": tid["python_version"]}
    try:
        parsed = XP.parse_yahoo_chart(payload)
    except XP.MissingTimeZoneDatabase as exc:
        raise BridgeEnvironmentError(str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 - any parser rejection is a fact about this payload
        return DerivedOutput("PARSE_FAILED", f"{type(exc).__name__}: {exc}", {"derivation_id": did}, {})
    rows, events, meta = parsed["rows"], parsed["events"], parsed["meta"]
    facts = _structure(rows)
    with tempfile.TemporaryDirectory(prefix="egx-bridge-derive-") as td:
        files: dict[str, bytes] = {}
        for name, recs, fields in (("rows.csv", rows, XP.YAHOO_ROW_FIELDS), ("corporate_actions.csv", events, XP.EVENT_FIELDS)):
            XP.write_rows_csv(Path(td) / name, recs, fields)
            files[name] = (Path(td) / name).read_bytes()
    doc = {"derivation_id": did, "blob_sha256": blob_sha, "parser": "yahoo_chart", "transformation": ident,
           "parse_meta": meta, "structure": facts, "n_events": len(events),
           "rejected_values_sample": parsed["rejected_values"][:200], "n_rejected_values": len(parsed["rejected_values"]),
           "date_label_divergences": parsed["date_label_divergences"], "price_basis": "UNKNOWN", "adjustment_basis": "UNKNOWN",
           "provider_events_applied": False,
           "note": "Provider corporate actions are kept as stated and never applied; open/high/low are as the provider stated."}
    files["meta.json"] = _json_bytes(doc)
    fields = {**facts, "derivation_id": did, "n_events": len(events), "n_rejected_values": len(parsed["rejected_values"]),
              "date_label_divergences": parsed["date_label_divergences"], "currency_reported": meta.get("currency"),
              "instrument_type_reported": meta.get("instrument_type_reported"), "exchange_reported": meta.get("exchange"),
              "file_sha256": {k: _sha256_bytes(v) for k, v in sorted(files.items())},
              "output_relative_dir": f"derivations/{did}"}
    return DerivedOutput("PARSED", None, fields, files)


# ----------------------------------------------------------------------------------------------------- observation drafts
def _upstream(source: str | None, dataset_id: str | None = None) -> tuple[str, str, str, str]:
    s = (source or "").lower()
    if s == "yahoo":
        return ("YAHOO_FINANCE_CHART_API", "yahoo-finance", "SHARED_UPSTREAM",
                "Yahoo-derived: one upstream shared with the expansion package's own Yahoo captures and any other Yahoo-derived "
                "history; not independent corroboration.")
    if s == "egx":
        return ("EGX_BETA_PUBLIC_BFF", "egx-beta-bff", "UNKNOWN",
                "Independence from Yahoo-derived data is not established (a provider's EGX data may originate from the "
                "exchange); not independent corroboration until shown.")
    if s == "archive":
        return ("THIRD_PARTY_ARCHIVE", f"archive:{dataset_id or 'unknown'}", "UNKNOWN",
                "Third-party archive; its own upstream is unknown, so it is not independent corroboration.")
    return ("UNKNOWN", f"source:{s or 'unknown'}", "UNKNOWN", "Provider and independence unknown.")


def _lineage_key(source: str | None, url: str | None) -> str | None:
    if not url:
        return None
    u = urlsplit(url)
    q = parse_qsl(u.query, keep_blank_values=True)
    if "finance.yahoo.com" in (u.hostname or ""):
        q = [kv for kv in q if kv[0] != "period2"]       # period2 is the request's own clock, not part of the series identity
    return f"{(source or '').lower()}|{(u.hostname or '').lower()}{u.path}?{urlencode(sorted(q))}"


def _url_identity(url: str | None) -> dict[str, str]:
    if not url:
        return {}
    u = urlsplit(url)
    out: dict[str, str] = {}
    m = re.search(r"/chart/([^/?#]+)", u.path)
    if m:
        out["symbol"] = unquote(m.group(1))
    for k, v in parse_qsl(u.query):
        if k.lower() == "isin" and v:
            out["isin"] = v
    return out


def _parser_for(source: str | None, url: str | None) -> str | None:
    return "yahoo_chart" if (source or "").lower() == "yahoo" and "/v8/finance/chart/" in (url or "") else None


class _Index:
    def __init__(self, data: CollectorData):
        t = data.tables
        self.calls = t["provider_calls"]
        self.attempts = {r["id"]: r for r in t["attempts"]}
        self.tasks = {r["id"]: r for r in t["tasks"]}
        self.securities = {r["isin"]: r for r in t["securities"]}
        self.captures_by_attempt = {r["attempt_id"]: r for r in t["captures"]}
        self.archives = t["archive_imports"]
        self.calls_by_attempt: dict[Any, list[dict[str, Any]]] = {}
        for c in self.calls:
            self.calls_by_attempt.setdefault(c["attempt_id"], []).append(c)


def _load_prov(att: dict[str, Any] | None) -> tuple[dict[str, Any], bool]:
    raw = (att or {}).get("provenance_json")
    if not raw:
        return {}, False
    try:
        v = json.loads(raw)
    except ValueError:
        return {}, True
    return (v, False) if isinstance(v, dict) else ({}, True)


_STATED_KEYS = ("fetched_at_utc", "fetch_time_status", "http_date", "content_type", "final_url", "imported_at_utc", "imported_from")


def _stated(prov: dict[str, Any], call_id: Any) -> dict[str, Any]:
    cands: list[dict[str, Any]] = []
    if call_id is not None:
        for r in prov.get("requests") or []:
            if isinstance(r, dict) and (r.get("call_id") == call_id or r.get("id") == call_id):
                cands.append(r)
        if prov.get("call_id") == call_id:
            cands.append(prov)
    else:
        cands = [prov]          # an attempt with no physical call: the attempt-level statements only
    out: dict[str, Any] = {}
    for c in cands:
        for k in _STATED_KEYS:
            if c.get(k) is not None and k not in out:
                out[k] = c[k]
    return out


def _resolve(ix: _Index, att: dict[str, Any] | None, task: dict[str, Any] | None, source: str | None, url: str | None,
             prov: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {"mapping_status": "UNRESOLVED", "mapping_reason": None, "mapping_conflicts": [], "isin": None,
                           "symbol": None, "currency": None, "security_name": None, "security_active_current": None,
                           "mapping_sha256": None, "mapping_observed_at_utc": None, "universe_status": None}
    if att is None:
        out["mapping_reason"] = "NO_ATTEMPT_ROW: the call's attempt is not recorded, so no task or security can be reached"
        return out
    if task is None:
        out["mapping_reason"] = "NO_TASK_ROW: the attempt's task is not recorded"
        return out
    isin = task.get("isin")
    if not isin:
        if str(task.get("kind") or "").lower() == "snapshot":
            out["mapping_status"] = "NOT_APPLICABLE_MULTI_SECURITY"
            out["mapping_reason"] = "market-wide snapshot task: the payload spans many securities and is not mapped to one"
        else:
            out["mapping_reason"] = "TASK_HAS_NO_ISIN: the originating task names no security"
        return out
    sec = ix.securities.get(isin)
    if sec is None:
        out["mapping_reason"] = "ISIN_NOT_IN_SECURITIES: the task's ISIN has no row in the collector's securities mapping"
        return out
    conflicts: list[str] = []
    uid = _url_identity(url)
    if task.get("source") and source and str(task["source"]).lower() != str(source).lower():
        conflicts.append(f"task source {task['source']!r} differs from call source {source!r}")
    if task.get("symbol") and sec.get("symbol") and task["symbol"] != sec["symbol"]:
        conflicts.append(f"task symbol {task['symbol']!r} differs from securities symbol {sec['symbol']!r}")
    if prov.get("isin") and prov["isin"] != isin:
        conflicts.append(f"attempt provenance isin {prov['isin']!r} differs from task isin {isin!r}")
    if prov.get("symbol") and sec.get("symbol") and prov["symbol"] != sec["symbol"]:
        conflicts.append(f"attempt provenance symbol {prov['symbol']!r} differs from securities symbol {sec['symbol']!r}")
    if uid.get("isin") and uid["isin"] != isin:
        conflicts.append(f"URL isin {uid['isin']!r} differs from task isin {isin!r}")
    if uid.get("symbol") and uid["symbol"] != (sec.get("symbol") or None):
        conflicts.append(f"URL symbol {uid['symbol']!r} differs from securities symbol {sec.get('symbol')!r}")
    out.update(isin=isin, symbol=sec.get("symbol"), currency=sec.get("currency"), security_name=sec.get("name"),
               security_active_current=None if sec.get("active_current") is None else bool(sec["active_current"]),
               mapping_sha256=sec.get("mapping_sha256"), mapping_observed_at_utc=sec.get("mapping_observed_at_utc"),
               universe_status=prov.get("universe_status"), mapping_conflicts=conflicts)
    if conflicts:
        out["mapping_status"] = "AMBIGUOUS"
        out["mapping_reason"] = "CONFLICTING_EVIDENCE: " + "; ".join(conflicts)
    else:
        out["mapping_status"] = "RESOLVED"
        out["mapping_reason"] = "attempt -> task -> securities (isin, symbol, currency); URL and provenance agree"
    return out


def _okey(instance: str, identity: str) -> str:
    return "cobs_" + content_hash([instance, identity])[:20]


@dataclass
class Draft:
    fields: dict[str, Any]
    gaps: list[dict[str, Any]] = field(default_factory=list)
    parser: str | None = None
    sort_key: tuple = ()


def _gap(kind: str, detail: str, *, subject_type: str, subject_id: str, **kw: Any) -> dict[str, Any]:
    return {"kind": kind, "severity": GAP_SEVERITY[kind], "subject_type": subject_type, "subject_id": subject_id,
            "detail": detail, **kw}


def _sort_key(f: dict[str, Any]) -> tuple:
    t = _parse_ts(f.get("request_started_at_utc")) or _parse_ts(f.get("attempt_started_at_utc")) or _parse_ts(
        f.get("collector_stated", {}).get("collector_imported_at_utc"))
    return (t or datetime.min.replace(tzinfo=_UTC), f.get("provider_call_id") or 0, f.get("attempt_id") or 0,
            f.get("archive_import_id") or 0)


def build_drafts(data: CollectorData) -> list[Draft]:
    ix = _Index(data)
    inst = data.instance_id
    drafts: list[Draft] = []
    seen_attempts: set[Any] = set()

    def common(att: dict[str, Any] | None, task: dict[str, Any] | None, cap: dict[str, Any] | None) -> dict[str, Any]:
        q: list[str] = []
        if cap and str(cap.get("quality_status") or "").upper() == "QUARANTINED":
            q.append("capture.quality_status=QUARANTINED")
        if att and "QUARANTINE" in str(att.get("status") or "").upper():
            q.append(f"attempt.status={att['status']}")
        return {
            "collector_instance_id": inst, "capture_id": cap["id"] if cap else None, "capture_quality_status": _as_str((cap or {}).get("quality_status")),
            "capture_admission": _as_str((cap or {}).get("admission")), "capture_row_count": _as_int((cap or {}).get("row_count")),
            "capture_first_date": _as_str((cap or {}).get("first_date")), "capture_last_date": _as_str((cap or {}).get("last_date")),
            "capture_raw_sha256": _as_str((cap or {}).get("raw_sha256")), "quarantined": bool(q), "quarantine_basis": q,
            "task_id": task["id"] if task else None,
        }

    # ---- provider calls (the physical-call identity: provider_calls.id + attempt id)
    for c in ix.calls:
        aid = c["attempt_id"]
        seen_attempts.add(aid)
        att = ix.attempts.get(aid)
        task = ix.tasks.get(att["task_id"]) if att else None
        cap = ix.captures_by_attempt.get(aid)
        n_calls = len(ix.calls_by_attempt.get(aid, []))
        prov, prov_bad = _load_prov(att)
        ident = f"call:{c['id']}/attempt:{aid}"
        key = _okey(inst, ident)
        url = c.get("source_url")
        gaps: list[dict[str, Any]] = []
        base_ids = {"provider_call_id": c["id"], "attempt_id": aid, "capture_id": cap["id"] if cap else None}
        gkw = {"subject_type": "observation", "subject_id": key, "observation_key": key, **base_ids}
        if att is None:
            finish_basis, resp_fin, att_fin, att_start = "ATTEMPT_ROW_MISSING", None, None, None
            gaps.append(_gap("CALL_WITHOUT_ATTEMPT", f"provider_calls row {c['id']} names attempt {aid}, which is not recorded; "
                             "response-finished time, task and security cannot be reached", **gkw))
        else:
            att_fin, att_start = att.get("finished_at_utc"), att.get("started_at_utc")
            if att_fin is None:
                finish_basis, resp_fin = "ATTEMPT_FINISH_NULL", None
                gaps.append(_gap("RESPONSE_FINISH_MISSING", f"attempt {aid} has no finished_at_utc; the response-finished time stays unknown", **gkw))
            elif n_calls == 1:
                finish_basis, resp_fin = "ATTEMPT_FINISH_SINGLE_CALL", att_fin
            else:
                finish_basis, resp_fin = f"ATTEMPT_FINISH_COVERS_{n_calls}_CALLS", None
            if task is None:
                gaps.append(_gap("ATTEMPT_WITHOUT_TASK", f"attempt {aid} names task {att.get('task_id')}, which is not recorded", **gkw))
            if prov_bad:
                gaps.append(_gap("PROVENANCE_JSON_INVALID", f"attempt {aid} provenance_json is not a JSON object", **gkw))
            if n_calls == 1 and att.get("raw_sha256") and c.get("raw_sha256") and att["raw_sha256"] != c["raw_sha256"]:
                gaps.append(_gap("CALL_ATTEMPT_HASH_DISAGREE", f"call {c['id']} declares {c['raw_sha256']} but its attempt {aid} declares {att['raw_sha256']}",
                                 evidence={"call": c["raw_sha256"], "attempt": att["raw_sha256"]}, **gkw))
        for fld in ("started_at_utc",):
            if not _parse_ts(c.get(fld)):
                gaps.append(_gap("TIMESTAMP_INVALID", f"provider_calls.{fld} {c.get(fld)!r} is not a timezone-aware ISO time", **gkw))
        if att_fin is not None and not _parse_ts(att_fin):
            gaps.append(_gap("TIMESTAMP_INVALID", f"attempts.finished_at_utc {att_fin!r} is not a timezone-aware ISO time", **gkw))
        sha = c.get("raw_sha256")
        status_code = _as_int(c.get("http_status"))
        if not sha and status_code is not None and 200 <= status_code < 300:
            gaps.append(_gap("PAYLOAD_NOT_RECORDED", f"call {c['id']} has HTTP {status_code} but no payload hash", **gkw))
        cap_match = None
        if cap and cap.get("raw_sha256") and sha:
            cap_match = cap["raw_sha256"] == sha
            if not cap_match and n_calls == 1:
                gaps.append(_gap("CAPTURE_BLOB_DIFFERS_FROM_CALL", f"capture {cap['id']} was derived from {cap['raw_sha256']}, not this call's {sha}",
                                 evidence={"capture": cap["raw_sha256"], "call": sha}, **gkw))
        source = c.get("source")
        res = _resolve(ix, att, task, source, url, prov)
        up = _upstream(source)
        f = {
            **common(att, task, cap), "observation_key": key, "observation_kind": "PROVIDER_CALL", "physical_call_identity": ident,
            "provider_call_id": c["id"], "attempt_id": aid, "source": source, "source_url": url, "lineage_key": _lineage_key(source, url),
            "http_status": status_code, "declared_bytes": _as_int(c.get("bytes")), "collector_error": _as_str(c.get("error")),
            "collector_origin": _as_str((att or {}).get("origin")), "collector_attempt_status": _as_str((att or {}).get("status")),
            "request_started_at_utc": c.get("started_at_utc"), "attempt_started_at_utc": att_start, "response_finished_at_utc": resp_fin,
            "attempt_finished_at_utc": att_fin, "finish_basis": finish_basis, "utc_day": c.get("utc_day"), "cairo_day": c.get("cairo_day"),
            "collector_stated": _stated(prov, c["id"]), "blob_sha256": sha, "capture_blob_matches_call_blob": cap_match,
            "attempt_admission": _as_str(prov.get("admission")), "upstream_provider": up[0], "independence_group": up[1],
            "independence_status": up[2], "dependence_note": up[3], **res,
        }
        drafts.append(Draft(f, gaps, _parser_for(source, url)))

    # ---- attempts that carry a payload or capture but have no provider_calls row (e.g. cache replays)
    for aid, att in sorted(ix.attempts.items()):
        if aid in seen_attempts:
            continue
        cap = ix.captures_by_attempt.get(aid)
        if not att.get("raw_sha256") and cap is None:
            continue
        task = ix.tasks.get(att["task_id"])
        prov, prov_bad = _load_prov(att)
        ident = f"attempt:{aid}"
        key = _okey(inst, ident)
        gkw = {"subject_type": "observation", "subject_id": key, "observation_key": key, "provider_call_id": None, "attempt_id": aid,
               "capture_id": cap["id"] if cap else None}
        gaps = [_gap("ATTEMPT_WITHOUT_PROVIDER_CALL", f"attempt {aid} (origin {att.get('origin')!r}) has a recorded payload/capture but no "
                     "provider_calls row: no physical request is recorded for it, so its request-start time is unknown", **gkw)]
        if task is None:
            gaps.append(_gap("ATTEMPT_WITHOUT_TASK", f"attempt {aid} names task {att.get('task_id')}, which is not recorded", **gkw))
        if prov_bad:
            gaps.append(_gap("PROVENANCE_JSON_INVALID", f"attempt {aid} provenance_json is not a JSON object", **gkw))
        if att.get("finished_at_utc") is None:
            gaps.append(_gap("RESPONSE_FINISH_MISSING", f"attempt {aid} has no finished_at_utc", **gkw))
        sha = att.get("raw_sha256")
        url = att.get("source_url")
        source = (task or {}).get("source") or prov.get("source")
        cap_match = (cap["raw_sha256"] == sha) if cap and cap.get("raw_sha256") and sha else None
        res = _resolve(ix, att, task, source, url, prov)
        up = _upstream(source)
        f = {
            **common(att, task, cap), "observation_key": key, "observation_kind": "ATTEMPT_WITHOUT_CALL", "physical_call_identity": ident,
            "attempt_id": aid, "source": source, "source_url": url, "lineage_key": _lineage_key(source, url),
            "http_status": _as_int(att.get("http_status")), "declared_bytes": _as_int(att.get("bytes")),
            "collector_error": _as_str(att.get("error")), "collector_origin": _as_str(att.get("origin")),
            "collector_attempt_status": _as_str(att.get("status")), "request_started_at_utc": None,
            "attempt_started_at_utc": att.get("started_at_utc"), "response_finished_at_utc": None,
            "attempt_finished_at_utc": att.get("finished_at_utc"), "finish_basis": "NO_PHYSICAL_CALL_RECORDED",
            "cairo_day": att.get("cairo_day"), "collector_stated": _stated(prov, None), "blob_sha256": sha,
            "capture_blob_matches_call_blob": cap_match, "attempt_admission": _as_str(prov.get("admission")),
            "upstream_provider": up[0], "independence_group": up[1], "independence_status": up[2], "dependence_note": up[3], **res,
        }
        drafts.append(Draft(f, gaps, _parser_for(source, url)))

    # ---- captures whose attempt is not recorded at all
    for cap in data.tables["captures"]:
        if cap["attempt_id"] in ix.attempts or cap["attempt_id"] in seen_attempts:
            continue
        ident = f"capture:{cap['id']}"
        key = _okey(inst, ident)
        gkw = {"subject_type": "capture", "subject_id": str(cap["id"]), "observation_key": key, "attempt_id": cap["attempt_id"],
               "capture_id": cap["id"], "provider_call_id": None}
        gaps = [_gap("CAPTURE_WITHOUT_ATTEMPT", f"capture {cap['id']} names attempt {cap['attempt_id']}, which is not recorded", **gkw)]
        res = _resolve(ix, None, None, None, None, {})
        f = {**common(None, None, cap), "observation_key": key, "observation_kind": "CAPTURE_WITHOUT_ATTEMPT", "physical_call_identity": ident,
             "attempt_id": cap["attempt_id"], "finish_basis": "ATTEMPT_ROW_MISSING", "blob_sha256": cap.get("raw_sha256"), **res}
        drafts.append(Draft(f, gaps, None))

    # ---- archive imports (collector-side imports of third-party archives; not a request)
    for ar in ix.archives:
        ident = f"archive_import:{ar['id']}"
        key = _okey(inst, ident)
        try:
            ds = json.loads(ar.get("dataset_json") or "{}")
        except ValueError:
            ds = {}
        ds = ds if isinstance(ds, dict) else {}
        up = _upstream("archive", ds.get("id"))
        f = {"collector_instance_id": inst, "observation_key": key, "observation_kind": "ARCHIVE_IMPORT", "physical_call_identity": ident,
             "archive_import_id": ar["id"], "source": "archive", "source_url": ds.get("source_url"), "collector_attempt_status": _as_str(ar.get("status")),
             "capture_admission": _as_str(ar.get("admission")), "finish_basis": "NOT_A_REQUEST",
             "collector_stated": {k: v for k, v in {"collector_imported_at_utc": ar.get("imported_at_utc"), "imported_from": ar.get("imported_from"),
                                                    "dataset_id": ds.get("id"), "identifier_status": ds.get("identifier_status")}.items() if v is not None},
             "blob_sha256": ar.get("raw_sha256"), "mapping_status": "NOT_APPLICABLE_MULTI_SECURITY",
             "mapping_reason": "archive spans many series and is not mapped to one security", "upstream_provider": up[0],
             "independence_group": up[1], "independence_status": up[2], "dependence_note": up[3]}
        drafts.append(Draft(f, [], None))

    drafts.sort(key=lambda d: _sort_key(d.fields))
    return drafts


# ----------------------------------------------------------------------------------------------------- destination guard
@contextlib.contextmanager
def _open_nowrite(path: Path) -> Iterator[sqlite3.Connection]:
    """Open a SQLite file without creating or touching any file beside it. A clean file is opened ``immutable``; a file with a
    non-empty ``-wal`` (a writer is or was active) is read from a private temporary copy of db+wal(+shm)."""
    path = Path(path)
    wal = Path(str(path) + "-wal")
    tmp: Path | None = None
    conn: sqlite3.Connection | None = None
    try:
        if wal.exists() and wal.stat().st_size > 0:
            # copy db+wal only: the -shm index is rebuilt from the wal, and on Windows a live writer's byte-range locks
            # make the -shm unreadable. The private copy is opened read-write so SQLite can rebuild its index there;
            # query_only still refuses any write, and uncommitted wal frames are ignored by SQLite's own recovery.
            tmp = Path(tempfile.mkdtemp(prefix="egx-bridge-ro-"))
            for suf in ("", "-wal"):
                shutil.copy2(Path(str(path) + suf), tmp / ("db.sqlite" + suf))
            uri = (tmp / "db.sqlite").resolve().as_uri()
        else:
            uri = path.resolve().as_uri() + "?mode=ro&immutable=1"
        conn = sqlite3.connect(uri, uri=True)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA query_only=ON")
        yield conn
    finally:
        if conn is not None:
            with contextlib.suppress(Exception):
                conn.close()
        if tmp is not None:
            shutil.rmtree(tmp, ignore_errors=True)


def _holds_report_or_ledger(path: Path) -> str | None:
    try:
        with _open_nowrite(path) as conn:
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "docs" in tables:
                n = conn.execute("SELECT COUNT(*) FROM docs WHERE kind IN ('DailyReport','LedgerEvent')").fetchone()[0]
                if n:
                    return f"{n} DailyReport/LedgerEvent record(s)"
            if "ledger_events" in tables:
                n = conn.execute("SELECT COUNT(*) FROM ledger_events").fetchone()[0]
                if n:
                    return f"{n} ledger event(s)"
    except sqlite3.Error as exc:
        return f"unreadable as SQLite ({exc}); cannot show it holds no reports or ledger"
    return None


def _guard_destination(dest: Path, collector_base: Path, protected_roots: Iterable[Path | str] = ()) -> None:
    d = Path(dest).resolve()
    roots = [Path(collector_base).resolve(), EXPANSION_DEFAULT_ROOT, *[Path(r) for r in protected_roots]]
    roots += [Path(r) for r in os.environ.get(PROTECTED_ROOTS_ENV, "").split(os.pathsep) if r.strip()]
    for r in roots:
        if _within(d, r):
            raise DestinationRefused(f"destination {d} is inside {r} (the collector or the expansion package); the bridge never "
                                     "writes into them")
        if _within(r, d):
            raise DestinationRefused(f"destination {d} contains {r} (the collector or the expansion package); choose a separate home")
    for p in (d, *d.parents):
        if (p / "data" / "manifest.sqlite").is_file() or (p / "verification" / "derivation_index.json").is_file():
            raise DestinationRefused(f"{p} looks like a collector or expansion package folder; the bridge needs its own separate home")
    if d.exists():
        for pat in ("*.sqlite", "*.sqlite3", "*.db"):
            for f in sorted(d.rglob(pat)):
                why = _holds_report_or_ledger(f)
                if why:
                    raise DestinationRefused(f"{f} holds {why}: this is an egxlab report/ledger home; import the collector into a "
                                             "separate integration home instead")


# ----------------------------------------------------------------------------------------------------- import
def _digest(fields: dict[str, Any]) -> str:
    return content_hash({k: v for k, v in fields.items() if k not in ("imported_at_utc", "evidence_digest")})


class _Counter:
    def __init__(self) -> None:
        self.new: dict[str, int] = {}
        self.unchanged: dict[str, int] = {}

    def add(self, kind: str, is_new: bool) -> None:
        d = self.new if is_new else self.unchanged
        d[kind] = d.get(kind, 0) + 1


def _put_content_addressed(store: Store, rec: C.Record, id_field: str, cnt: _Counter) -> bool:
    """Append ``rec`` unless a record with this id already exists. The id carries the content (blobs by status+hash, derivations
    by blob+transformation, gaps and observation revisions by digest), so an existing id means identical evidence."""
    kind = type(rec).__name__
    if store.get(type(rec), getattr(rec, id_field)) is not None:
        cnt.add(kind, False)
        return False
    store.put(rec, id_field=id_field)
    cnt.add(kind, True)
    return True


def _write_new_dir(final: Path, files: dict[str, bytes]) -> str:
    """Write a derivation folder once. Returns 'new' | 'existing' | 'corrupt' (an existing folder that does not match is left
    alone and reported)."""
    if final.exists():
        for name, data in files.items():
            p = final / name
            if not p.is_file() or _sha256_file(p) != _sha256_bytes(data):
                return "corrupt"
        return "existing"
    tmp = final.with_name(final.name + f".tmp{os.getpid()}")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    for name, data in files.items():
        (tmp / name).write_bytes(data)
    os.replace(tmp, final)
    return "new"


def _materialise_blob(dest: Path, sha: str, data: bytes) -> str:
    p = dest / "blobs" / sha[:2] / f"{sha}.bin"
    if p.is_file():
        return "existing" if _sha256_file(p) == sha else "corrupt"
    _write_atomic(p, data)
    return "new"


def import_collector(collector_root: Path, dest: Path, *, now: datetime | None = None,
                     fingerprint_also: Iterable[Path | str] = (), protected_roots: Iterable[Path | str] = ()) -> dict[str, Any]:
    """Import the collector's recorded observations into the integration home ``dest`` (see the module docstring).

    Idempotent: an exact repeat appends no row and writes no new payload or derivation file. Returns a summary that also
    carries the full status document written to ``<dest>/bridge_status.json``."""
    base = _collector_base(collector_root)
    dest = Path(dest)
    _guard_destination(dest, base, protected_roots)
    now_dt = (now or C.utcnow()).astimezone(_UTC)
    now_iso = _iso(now_dt)
    extras = [Path(o["path"]) for o in XP.COPY_ORIGINS.values() if Path(o["path"]).is_file()] + [Path(p) for p in fingerprint_also]
    before = fingerprint_inputs(base, extras)
    tid = transformation_identity()

    with snapshot(base) as snap:
        data = read_collector(snap.conn)
    drafts = build_drafts(data)
    known = _known_instances(dest)
    if known and data.instance_id not in known and data.instance_id != EMPTY_INSTANCE:
        raise DestinationRefused(f"this home was built from a different collector instance ({', '.join(sorted(known))}); the new one is "
                                 f"{data.instance_id}. Use a separate integration home per collector.")

    # ---- verify every payload once, by content address; parse the ones the expansion parser covers
    declared: dict[str, dict[str, Any]] = {}
    for d in drafts:
        sha = d.fields.get("blob_sha256")
        info = declared.setdefault(sha, {"sizes": set(), "refs": set(), "parser": None, "call_payload": False})
        if d.fields.get("declared_bytes") is not None:
            info["sizes"].add(d.fields["declared_bytes"])
        info["refs"].add({"PROVIDER_CALL": "provider_call", "ATTEMPT_WITHOUT_CALL": "attempt", "CAPTURE_WITHOUT_ATTEMPT": "capture",
                          "ARCHIVE_IMPORT": "archive_import"}[d.fields["observation_kind"]])
        info["parser"] = info["parser"] or d.parser
        info["call_payload"] = info["call_payload"] or d.fields["observation_kind"] != "ARCHIVE_IMPORT"
    dest.mkdir(parents=True, exist_ok=True)
    checks: dict[str | None, BlobCheck] = {}
    derived: dict[str, DerivedOutput] = {}
    file_stats = {"blobs_new": 0, "blobs_existing": 0, "derivation_dirs_new": 0, "derivation_dirs_existing": 0}
    file_gaps: list[dict[str, Any]] = []
    materialised: dict[str, str] = {}
    for sha, info in sorted(declared.items(), key=lambda kv: str(kv[0])):
        if sha is None:
            continue
        need_bytes = bool(info["parser"]) or info["call_payload"]
        chk, payload = verify_blob(base, sha, keep=need_bytes)
        checks[sha] = chk
        if chk.status != "VERIFIED" or payload is None:
            continue
        if info["call_payload"]:
            r = _materialise_blob(dest, sha, payload)
            if r == "corrupt":
                file_gaps.append(_gap("BRIDGE_FILE_CORRUPT", f"blobs/{sha[:2]}/{sha}.bin in the integration home does not hash to {sha}; "
                                      "left untouched", subject_type="file", subject_id=f"blobs/{sha[:2]}/{sha}.bin", blob_sha256=sha))
            else:
                materialised[sha] = f"blobs/{sha[:2]}/{sha}.bin"
                file_stats["blobs_new" if r == "new" else "blobs_existing"] += 1
        if info["parser"] == "yahoo_chart":
            out = derive_yahoo_chart(payload, sha, tid)
            derived[sha] = out
            if out.status == "PARSED":
                r = _write_new_dir(dest / "derivations" / out.fields["derivation_id"], out.files)
                if r == "corrupt":
                    file_gaps.append(_gap("BRIDGE_FILE_CORRUPT", f"derivations/{out.fields['derivation_id']} does not match the derivation "
                                          "recomputed from the verified payload; left untouched", subject_type="file",
                                          subject_id=f"derivations/{out.fields['derivation_id']}", blob_sha256=sha))
                else:
                    file_stats["derivation_dirs_new" if r == "new" else "derivation_dirs_existing"] += 1
        del payload

    # ---- finish each observation: payload state, derivation link, checks, lineage chain
    records_obs: list[tuple[CollectorObservation, list[dict[str, Any]]]] = []
    last_in_lineage: dict[str, Draft] = {}
    for d in drafts:
        f = d.fields
        sha = f.get("blob_sha256")
        g = d.gaps
        gk = {"subject_type": "observation", "subject_id": f["observation_key"], "observation_key": f["observation_key"],
              "provider_call_id": f.get("provider_call_id"), "attempt_id": f.get("attempt_id"), "capture_id": f.get("capture_id")}
        if sha is None:
            f.setdefault("blob_status", "NO_PAYLOAD_RECORDED")
            f["derivation_status"] = "NOT_DERIVED_NO_PAYLOAD"
        else:
            chk = checks[sha]
            f["blob_status"], f["blob_actual_sha256"], f["blob_size_bytes"] = chk.status, chk.actual_sha256, chk.size
            kind = {"MISSING": "BLOB_MISSING", "UNREADABLE": "BLOB_UNREADABLE", "HASH_MISMATCH": "BLOB_HASH_MISMATCH",
                    "HASH_INVALID": "BLOB_HASH_INVALID"}.get(chk.status)
            if kind:
                g.append(_gap(kind, f"payload {sha!r}: {chk.status}" + (f" (bytes hash to {chk.actual_sha256})" if chk.actual_sha256 else "")
                              + "; nothing was imported or derived from it and it was not repaired or refetched",
                              blob_sha256=sha, evidence={"declared": sha, "actual": chk.actual_sha256}, **gk))
                f["derivation_status"] = f"NOT_DERIVED_BLOB_{chk.status}"
            else:
                if f.get("declared_bytes") is not None and chk.size is not None and f["declared_bytes"] != chk.size:
                    g.append(_gap("DECLARED_SIZE_MISMATCH", f"the collector declared {f['declared_bytes']} bytes; the payload has {chk.size}",
                                  blob_sha256=sha, evidence={"declared": f["declared_bytes"], "actual": chk.size}, **gk))
                if d.parser == "yahoo_chart":
                    out = derived[sha]
                    f["derivation_id"] = out.fields["derivation_id"]
                    f["derivation_status"] = out.status
                    if out.status == "PARSED":
                        want, got = (f.get("currency") or "").upper(), (out.fields.get("currency_reported") or "").upper()
                        if f["mapping_status"] == "RESOLVED" and want and got:
                            f["currency_check"] = "MATCH" if want == got else "MISMATCH"
                            if want != got:
                                g.append(_gap("CURRENCY_MISMATCH", f"the provider reports currency {got!r}; the collector's securities row for "
                                              f"{f['isin']} says {want!r}", evidence={"provider": got, "securities": want}, **gk))
                        if f.get("capture_blob_matches_call_blob") and f.get("capture_row_count") is not None:
                            mism = {k: [a, b] for k, a, b in (("rows", f["capture_row_count"], out.fields["n_rows"]),
                                                                ("first_date", f.get("capture_first_date"), out.fields["first_row_date"]),
                                                                ("last_date", f.get("capture_last_date"), out.fields["last_row_date"]))
                                    if a is not None and a != b}
                            f["crosscheck_status"] = "MISMATCH" if mism else "MATCH"
                            if mism:
                                g.append(_gap("CROSSCHECK_MISMATCH", "the collector's own derived counts differ from this bridge's parse of the "
                                              "same bytes: " + ", ".join(f"{k} collector={a} bridge={b}" for k, (a, b) in sorted(mism.items())),
                                              evidence={"collector_vs_bridge": mism}, **gk))
                else:
                    f["derivation_status"] = ("NOT_DERIVED_ARCHIVE_NOT_PARSED" if f["observation_kind"] == "ARCHIVE_IMPORT"
                                              else "NOT_DERIVED_NO_EXPANSION_PARSER")
        if f["mapping_status"] == "UNRESOLVED":
            g.append(_gap("MAPPING_UNRESOLVED", f"the security was not resolved: {f['mapping_reason']}", **gk))
        elif f["mapping_status"] == "AMBIGUOUS":
            g.append(_gap("MAPPING_AMBIGUOUS", f"the security mapping is ambiguous: {f['mapping_reason']}", evidence={"conflicts": f["mapping_conflicts"]}, **gk))
        lk = f.get("lineage_key")
        if lk and sha:
            prev = last_in_lineage.get(lk)
            if prev is not None:
                f["prior_observation_id"] = prev.fields["observation_key"]
                f["payload_changed_vs_prior"] = prev.fields.get("blob_sha256") != sha
            last_in_lineage[lk] = d
        f["imported_at_utc"] = now_iso
        digest = _digest(f)
        f["evidence_digest"] = digest
        f["observation_id"] = f"{f['observation_key']}~{digest[:16]}"
        records_obs.append((CollectorObservation(**f), g))

    # ---- write into the store
    cnt = _Counter()
    notes: list[str] = []
    after = fingerprint_inputs(base, extras)          # the collector has been read for the last time
    cmp = compare_fingerprints(before, after)
    store = Store.open(dest / DB_NAME)
    try:
        latest_rev = _latest_observation_ids(store)
        with store.tx():
            for sha in sorted(k for k in checks):
                chk, info = checks[sha], declared[sha]
                ident = content_hash([sha, chk.status, chk.actual_sha256])
                rec = CollectorBlob(blob_id=f"blob_{ident[:24]}", sha256=sha, status=chk.status, actual_sha256=chk.actual_sha256,
                                    size_bytes=chk.size, declared_sizes=sorted(info["sizes"]), collector_relative_path=chk.rel_path,
                                    materialised_relative_path=materialised.get(sha), referenced_by=sorted(info["refs"]),
                                    imported_at_utc=now_iso, evidence_digest="")
                rec = rec.model_copy(update={"evidence_digest": _digest(rec.model_dump(mode="json"))})
                _put_content_addressed(store, rec, "blob_id", cnt)
            for sha, out in sorted(derived.items()):
                fl = out.fields
                if out.status == "PARSED":
                    body = {**{k: v for k, v in fl.items() if k in BridgeDerivation.model_fields}}
                else:
                    body = {"derivation_id": fl["derivation_id"]}
                rec = BridgeDerivation(blob_sha256=sha, parser="yahoo_chart", transformation_id=tid["id"],
                                       transformation={k: tid[k] for k in ("id", "bridge_module_version", "parser_source_sha256", "python_version")},
                                       status=out.status, error=out.error, imported_at_utc=now_iso, evidence_digest="", **body)
                rec = rec.model_copy(update={"evidence_digest": _digest(rec.model_dump(mode="json"))})
                _put_content_addressed(store, rec, "derivation_id", cnt)
            gap_rows: list[tuple[dict[str, Any], str | None]] = []
            for obs, gaps in records_obs:
                is_new = _put_content_addressed(store, obs, "observation_id", cnt)
                prior = latest_rev.get(obs.observation_key)
                if is_new and prior is not None and prior != obs.observation_id:
                    old = store.get(CollectorObservation, prior)
                    changed = sorted(k for k in CollectorObservation.model_fields
                                     if k not in ("observation_id", "imported_at_utc", "evidence_digest") and getattr(old, k) != getattr(obs, k))
                    gaps = gaps + [_gap("OBSERVATION_REVISED", f"the collector's evidence for {obs.physical_call_identity} changed since it was first "
                                        f"imported; revision {obs.observation_id} supersedes {prior} (both kept). Changed: {', '.join(changed)}",
                                        subject_type="observation", subject_id=obs.observation_key, observation_key=obs.observation_key,
                                        provider_call_id=obs.provider_call_id, attempt_id=obs.attempt_id, capture_id=obs.capture_id,
                                        evidence={"previous": prior, "changed_fields": changed})]
                for g in gaps:
                    gap_rows.append((g, obs.observation_id))
            for g in file_gaps:
                gap_rows.append((g, None))
            for g, rev in gap_rows:
                gid_basis = [g["kind"], g["subject_type"], g["subject_id"], rev, g.get("detail"), g.get("evidence")]
                rec = BridgeGap(gap_id="gap_" + content_hash(gid_basis)[:24], kind=g["kind"], severity=g["severity"],
                                subject_type=g["subject_type"], subject_id=g["subject_id"], observation_key=g.get("observation_key"),
                                observation_revision_id=rev if g.get("observation_key") else None, provider_call_id=g.get("provider_call_id"),
                                attempt_id=g.get("attempt_id"), capture_id=g.get("capture_id"), blob_sha256=g.get("blob_sha256"),
                                detail=g["detail"], evidence=g.get("evidence") or {}, imported_at_utc=now_iso, evidence_digest="")
                rec = rec.model_copy(update={"evidence_digest": _digest(rec.model_dump(mode="json"))})
                _put_content_addressed(store, rec, "gap_id", cnt)
            totals = {"observations": len(records_obs), "blobs": len(checks), "derivations": len(derived), "gaps": len(gap_rows)}
            run = BridgeRun(run_id="run_" + content_hash([data.instance_id, data.digest, tid["id"], BRIDGE_VERSION])[:24],
                            collector_instance_id=data.instance_id, snapshot_digest=data.digest, transformation_id=tid["id"],
                            bridge_module_version=BRIDGE_VERSION, collector_root_at_first_import=str(base), source_table_counts=data.counts,
                            totals=totals, inputs_before_aggregate_sha256=before["aggregate_sha256"],
                            inputs_after_aggregate_sha256=after["aggregate_sha256"], inputs_unchanged=cmp["unchanged"], imported_at_utc=now_iso,
                            evidence_digest="")
            run = run.model_copy(update={"evidence_digest": content_hash({"run": run.run_id})})
            _put_content_addressed(store, run, "run_id", cnt)
    finally:
        store.close()

    # ---- evidence + status (files, not store rows)
    stamp = now_dt.strftime("%Y%m%dT%H%M%S%fZ")
    evidence_path = dest / "evidence" / f"input_fingerprints_{stamp}.json"
    _write_atomic(evidence_path, _json_bytes({"schema": FINGERPRINT_SCHEMA, "run_at_utc": now_iso, "before": before, "after": after,
                                              "comparison": cmp, "transformation": tid}))
    prev = _read_json(dest / STATUS_NAME) or {}
    run_info = {"run_id": run.run_id, "imported_at_utc": now_iso, "finished_at_utc": _iso(C.utcnow()), "snapshot_digest": data.digest,
                "collector_instance_id": data.instance_id, "new": dict(sorted(cnt.new.items())),
                "unchanged": dict(sorted(cnt.unchanged.items())), "inputs_unchanged": cmp["unchanged"],
                "evidence_file": evidence_path.relative_to(dest).as_posix()}
    history = (prev.get("runs", {}).get("history") or [])[-19:] + [run_info]
    inputs = {"before": _fp_summary(before), "after": _fp_summary(after), "comparison": cmp,
              "evidence_file": evidence_path.relative_to(dest).as_posix()}
    sources = {s: {"scope": v["eligibility"].get("scope"), "rights_status": v["eligibility"].get("rights_status"),
                   "admission": v["eligibility"].get("admission"), "cooldown_until_utc": v["cooldown_until_utc"],
                   "last_call_at_utc": v["last_call_at_utc"]} for s, v in data.source_state.items()}
    doc = status(dest, _meta={"transformation": tid, "inputs": inputs, "runs": {"last": run_info, "history": history},
                              "collector": {"root": str(base), "instance_id": data.instance_id, "snapshot_digest": data.digest,
                                            "table_counts": data.counts, "sources": sources}})
    _write_atomic(dest / STATUS_NAME, _json_bytes(doc))
    return {"bridge_version": BRIDGE_VERSION, "dest": str(dest), "run": run_info, "new": run_info["new"], "unchanged": run_info["unchanged"],
            "files": file_stats, "inputs_unchanged": cmp["unchanged"], "totals": doc["counts"], "gaps_by_kind": doc["counts"]["gaps_by_kind"],
            "mapping": doc["mapping"], "quarantined": doc["counts"]["quarantined"], "per_source": doc["per_source"],
            "eligibility": {u: {k: v for k, v in e.items() if k != "remaining_evidence"} for u, e in doc["eligibility"].items()},
            "status_file": str(dest / STATUS_NAME), "statements": list(LIMITS), "notes": notes, "status": doc}


def _known_instances(dest: Path) -> set[str]:
    db = Path(dest) / DB_NAME
    if not db.is_file():
        return set()
    with _open_nowrite(db) as conn:
        runs = Store(conn, db, False, None).query(BridgeRun)
    return {r.collector_instance_id for r in runs} - {EMPTY_INSTANCE}


def _fp_summary(fp: dict[str, Any]) -> dict[str, Any]:
    return {"aggregate_sha256": fp["aggregate_sha256"], "manifest_sha256": fp["manifest"]["sha256"], "manifest_size": fp["manifest"]["size"],
            "side_files": fp["side_files"], "volatile_not_hashed": fp["volatile_not_hashed"], **fp["counts"]}


def _read_json(p: Path) -> dict[str, Any] | None:
    try:
        v = json.loads(p.read_text(encoding="utf-8"))
        return v if isinstance(v, dict) else None
    except (OSError, ValueError):
        return None


def _latest_observation_ids(store: Store) -> dict[str, str]:
    best: dict[str, tuple[str, str]] = {}
    for o in store.query(CollectorObservation):
        cur = best.get(o.observation_key)
        if cur is None or (o.imported_at_utc, o.observation_id) > cur:
            best[o.observation_key] = (o.imported_at_utc, o.observation_id)
    return {k: v[1] for k, v in best.items()}


# ----------------------------------------------------------------------------------------------------- status
GLOBAL_BLOCKERS = {
    "backtest": ("NO_POINT_IN_TIME_AVAILABILITY_EVIDENCE", "PRICE_BASIS_UNKNOWN", "ADJUSTMENT_CORRECTNESS_NOT_ESTABLISHED",
                 "SECURITY_MASTER_CURRENT_SNAPSHOT_ONLY", "NO_EXCHANGE_CALENDAR", "EXECUTION_RULES_NOT_VERIFIED",
                 "COVERAGE_NOT_COMPLETE", "NO_INDEPENDENT_CORROBORATION", "BRIDGE_DOES_NOT_ADMIT"),
}
GLOBAL_BLOCKERS["recommendation"] = GLOBAL_BLOCKERS["backtest"] + ("NO_FRESH_ADMITTED_AS_OF_SESSION_OBSERVATION",)

REMAINING_EVIDENCE: dict[str, list[str]] = {
    "inspect": [
        "No further evidence is needed to LOOK at a verified payload as labelled research-only data: every view must show the source and "
        "upstream, the request-start / response-finished / import times as separate fields, the collector's quality status and quarantine "
        "flag, and any gaps. Observations whose payload is missing, unreadable or hash-mismatched stay listed as integrity gaps and are "
        "not shown as data.",
    ],
    "close_only_descriptive": [
        "Owner decision on source terms/rights for each source (the collector's source_state records rights_status "
        "RIGHTS_UNVERIFIED_METADATA_SCOPE; the bridge does not resolve terms).",
        "A resolved security identity (ISIN + symbol + currency) with no conflicting mapping evidence, per observation.",
        "A collector quality status other than QUARANTINED (a quarantine is not cleared by import) and a PARSED bridge derivation whose "
        "currency matches the securities row and whose row counts agree with the collector's own derived counts.",
        "No integrity or provenance gap on the observation (payload verified; attempt, task and call linkage recorded).",
        "Price basis kept labelled UNKNOWN in every display (provider adjusted closes and corporate actions are never applied) or "
        "established with per-series evidence.",
        "A trading calendar: a missing date is not a holiday, suspension or zero-volume day.",
        "The review home's own gates (staging.matrix / admission_report) decide the use; the bridge grants nothing.",
    ],
    "ohlc_analysis": [
        "Everything required for close_only_descriptive.",
        "Open, high, low and close present on every analysed bar and internally consistent (high >= max(open, close, low); "
        "low <= min(open, close, high)); the provider's 'open' reliability established.",
        "Exchange-certified OHLC semantics (the provider's open/high/low are as stated and unverified).",
    ],
    "backtest": [
        "Point-in-time availability evidence per bar (publication/availability timestamps). Request start, response-finished and import "
        "time are NOT availability.",
        "Established price basis and adjustment correctness with event-consistent corporate-action evidence (provider events are "
        "unverified; their completeness is unknown).",
        "A historical security master with listing, delisting, suspension and rename periods (the collector's is a current snapshot: "
        "survivorship bias).",
        "An official exchange calendar.",
        "Verified tick-size, lot-size, settlement, fee and tax rules, and raw (unadjusted) OHLC.",
        "Complete coverage of the universe under study (the collector holds a sample).",
        "Independent corroboration (Yahoo-derived histories share one upstream) or an explicit owner decision to rely on one upstream.",
        "A backtest admission decision recorded by the review home's gates.",
    ],
    "recommendation": [
        "Everything required for backtest.",
        "A fresh, calendar-valid as-of-session observation within the allowed staleness, admitted by the existing admission_report "
        "(calendar, freshness, permission, identity, basis).",
        "Owner approval; execution stays manual.",
    ],
}

_CHECKABLE = ("close_only_descriptive", "ohlc_analysis")
_ACCEPTED_CAPTURE = {"PARSED_RESEARCH_ONLY"}   # the collector's accepted capture state (quarantine is carried separately)


def _reasons(o: CollectorObservation, blob_status: str, deriv: BridgeDerivation | None, gaps: list[BridgeGap]) -> dict[str, list[str]]:
    base: list[str] = []
    if blob_status != "VERIFIED":
        base.append(f"PAYLOAD_{blob_status}")
    for g in gaps:
        if "inspect" in _BLOCKS.get(g.severity, ()):
            base.append(f"GAP_{g.kind}")
    inspect = list(dict.fromkeys(base))
    close = list(inspect)
    if deriv is None or deriv.status != "PARSED":
        close.append("NOT_PARSED_" + (deriv.status if deriv else o.derivation_status.replace("NOT_DERIVED_", "") or "NO_DERIVATION"))
    if o.mapping_status != "RESOLVED":
        close.append(f"MAPPING_{o.mapping_status}")
    if o.quarantined:
        close.append("COLLECTOR_QUARANTINED")
    elif o.observation_kind != "ARCHIVE_IMPORT" and (o.capture_quality_status or "").upper() not in _ACCEPTED_CAPTURE:
        # only the collector's own accepted state counts; an unknown or missing capture state blocks, never passes
        close.append("CAPTURE_STATE_" + ((o.capture_quality_status or "").upper() or "NONE"))
    if o.currency_check == "MISMATCH":
        close.append("CURRENCY_MISMATCH")
    for g in gaps:
        if "close_only_descriptive" in _BLOCKS.get(g.severity, ()):
            close.append(f"GAP_{g.kind}")
    close = list(dict.fromkeys(close))
    ohlc = list(close)
    if deriv is not None and deriv.status == "PARSED":
        if not deriv.n_full_ohlc_rows:
            ohlc.append("NO_FULL_OHLC_ROWS")
        elif deriv.n_ohlc_defect_rows:
            ohlc.append("OHLC_INCONSISTENT")
    ohlc = list(dict.fromkeys(ohlc))
    return {"inspect": inspect, "close_only_descriptive": close, "ohlc_analysis": ohlc}


def _eligibility(obs: list[CollectorObservation], blob_status: dict[str, str], deriv_by_blob: dict[str, BridgeDerivation],
                 gaps_by_obs: dict[str, list[BridgeGap]], sources: dict[str, Any]) -> dict[str, Any]:
    n = len(obs)
    per_use: dict[str, dict[str, Any]] = {u: {"met": 0, "reasons": {}} for u in USES}
    for o in obs:
        bs = blob_status.get(o.blob_sha256 or "", o.blob_status) if o.blob_sha256 else o.blob_status
        dv = deriv_by_blob.get(o.blob_sha256 or "") if o.observation_kind != "ARCHIVE_IMPORT" else None
        r = _reasons(o, bs, dv, gaps_by_obs.get(o.observation_id, []))
        r["backtest"] = list(dict.fromkeys(r["ohlc_analysis"] + list(GLOBAL_BLOCKERS["backtest"])))
        r["recommendation"] = list(dict.fromkeys(r["ohlc_analysis"] + list(GLOBAL_BLOCKERS["recommendation"])))
        for u in USES:
            if not r[u]:
                per_use[u]["met"] += 1
            for x in r[u]:
                per_use[u]["reasons"][x] = per_use[u]["reasons"].get(x, 0) + 1
    rights = sorted({f"{s}: {v.get('rights_status')}" for s, v in sources.items() if v.get("rights_status")})
    out: dict[str, Any] = {}
    for u in USES:
        met = per_use[u]["met"]
        if u == "inspect":
            decision, eligible = "ALLOWED_LABELLED_RESEARCH_ONLY_INSPECTION", met
        else:
            decision, eligible = "NOT_ADMITTED", 0
        evidence = list(REMAINING_EVIDENCE[u])
        if u == "close_only_descriptive" and rights:
            evidence.append("Source rights as currently recorded by the collector: " + "; ".join(rights) + ".")
        out[u] = {"decision": decision, "eligible_count": eligible, "bridge_checkable_preconditions_met": met if u in ("inspect", *_CHECKABLE) else 0,
                  "observations_considered": n, "blocked_count": n - (met if u in ("inspect", *_CHECKABLE) else 0),
                  "blocked_by": dict(sorted(per_use[u]["reasons"].items(), key=lambda kv: (-kv[1], kv[0]))), "remaining_evidence": evidence,
                  "note": ("Preconditions met is NOT admission: the bridge only reports what it can check. " if u in _CHECKABLE else "")
                          + ("Never eligible through the bridge." if u in ("backtest", "recommendation") else "")}
    return out


def status(dest: Path, *, _meta: dict[str, Any] | None = None) -> dict[str, Any]:
    """The bridge home's status, computed from ``bridge.sqlite`` (opened without creating any file) plus the run information
    stored in ``bridge_status.json``. READ ONLY: never writes."""
    dest = Path(dest)
    db = dest / DB_NAME
    stored = _meta or _read_json(dest / STATUS_NAME) or {}
    doc: dict[str, Any] = {"schema": STATUS_SCHEMA, "bridge_version": BRIDGE_VERSION, "dest": str(dest), "statements": list(LIMITS),
                           "generated_at_utc": _iso(C.utcnow())}
    if not db.is_file():
        return {**doc, "state": "NO_BRIDGE_HOME", "counts": {}, "note": f"{db} does not exist; nothing has been imported"}
    with _open_nowrite(db) as conn:
        st = Store(conn, db, False, None)
        revs = st.query(CollectorObservation)
        blobs = st.query(CollectorBlob)
        derivs = st.query(BridgeDerivation)
        gaps_all = st.query(BridgeGap)
        runs = st.query(BridgeRun)
    latest: dict[str, CollectorObservation] = {}
    for o in revs:
        cur = latest.get(o.observation_key)
        if cur is None or (o.imported_at_utc, o.observation_id) > (cur.imported_at_utc, cur.observation_id):
            latest[o.observation_key] = o
    obs = sorted(latest.values(), key=lambda o: (o.observation_kind, o.provider_call_id or 0, o.attempt_id or 0, o.archive_import_id or 0))
    latest_ids = {o.observation_id for o in obs}
    gaps = [g for g in gaps_all if g.observation_revision_id is None or g.observation_revision_id in latest_ids]
    superseded_gaps = len(gaps_all) - len(gaps)
    bl: dict[str, CollectorBlob] = {}
    for b in blobs:
        if b.sha256 is None:
            continue
        cur = bl.get(b.sha256)
        if cur is None or (b.imported_at_utc, b.blob_id) > (cur.imported_at_utc, cur.blob_id):
            bl[b.sha256] = b
    blob_status = {sha: v.status for sha, v in bl.items()}
    deriv_by_blob: dict[str, BridgeDerivation] = {}
    cur_tid = (stored.get("transformation") or {}).get("id")
    for d in derivs:
        if cur_tid is None or d.transformation_id == cur_tid or d.blob_sha256 not in deriv_by_blob:
            deriv_by_blob[d.blob_sha256] = d
    gaps_by_obs: dict[str, list[BridgeGap]] = {}
    for g in gaps:
        if g.observation_revision_id:
            gaps_by_obs.setdefault(g.observation_revision_id, []).append(g)
    gaps_by_kind: dict[str, int] = {}
    for g in gaps:
        gaps_by_kind[g.kind] = gaps_by_kind.get(g.kind, 0) + 1
    by_blob: dict[str, int] = {}
    for o in obs:
        if o.blob_sha256:
            by_blob[o.blob_sha256] = by_blob.get(o.blob_sha256, 0) + 1
    lineages: dict[str, list[CollectorObservation]] = {}
    for o in obs:
        if o.lineage_key and o.blob_sha256:
            lineages.setdefault(o.lineage_key, []).append(o)
    changed_lineages = [k for k, v in lineages.items() if len({x.blob_sha256 for x in v}) > 1]
    mapping: dict[str, Any] = {"by_status": {}, "unresolved": 0, "ambiguous": 0, "unresolved_by_reason": {}, "ambiguous_observations": []}
    for o in obs:
        mapping["by_status"][o.mapping_status] = mapping["by_status"].get(o.mapping_status, 0) + 1
        if o.mapping_status == "UNRESOLVED":
            mapping["unresolved"] += 1
            k = (o.mapping_reason or "UNKNOWN").split(":", 1)[0]
            mapping["unresolved_by_reason"][k] = mapping["unresolved_by_reason"].get(k, 0) + 1
        elif o.mapping_status == "AMBIGUOUS":
            mapping["ambiguous"] += 1
            mapping["ambiguous_observations"].append({"observation_key": o.observation_key, "identity": o.physical_call_identity,
                                                      "conflicts": o.mapping_conflicts})
    per_source: dict[str, dict[str, Any]] = {}
    for o in obs:
        s = per_source.setdefault(o.source or "unknown", {"observations": 0, "blobs": set(), "derivations_parsed": 0, "parse_failed": 0,
                                                          "not_parsed": 0, "quarantined": 0, "unresolved": 0, "ambiguous": 0, "upstream": o.upstream_provider,
                                                          "independence_status": o.independence_status})
        s["observations"] += 1
        if o.blob_sha256:
            s["blobs"].add(o.blob_sha256)
        dv = deriv_by_blob.get(o.blob_sha256 or "")
        if o.observation_kind != "ARCHIVE_IMPORT" and dv is not None and o.derivation_id:
            s["derivations_parsed" if dv.status == "PARSED" else "parse_failed"] += 1
        else:
            s["not_parsed"] += 1
        s["quarantined"] += int(o.quarantined)
        s["unresolved"] += int(o.mapping_status == "UNRESOLVED")
        s["ambiguous"] += int(o.mapping_status == "AMBIGUOUS")
    for s in per_source.values():
        s["blobs"] = len(s["blobs"])
    kinds: dict[str, int] = {}
    for o in obs:
        kinds[o.observation_kind] = kinds.get(o.observation_kind, 0) + 1
    isins = {o.isin for o in obs if o.isin}
    parsed_isins = {o.isin for o in obs if o.isin and o.derivation_status == "PARSED"}
    sources = (stored.get("collector") or {}).get("sources") or {}
    doc.update({
        "state": "OK", "transformation": stored.get("transformation"), "inputs": stored.get("inputs"), "runs": stored.get("runs"),
        "collector": stored.get("collector"),
        "counts": {
            "observations": len(obs), "observation_revisions": len(revs), "observations_by_kind": dict(sorted(kinds.items())),
            "blobs": len(blob_status), "blobs_verified": sum(1 for v in blob_status.values() if v == "VERIFIED"),
            "blobs_missing": sum(1 for v in blob_status.values() if v == "MISSING"),
            "blobs_hash_mismatch": sum(1 for v in blob_status.values() if v == "HASH_MISMATCH"),
            "blobs_other_problem": sum(1 for v in blob_status.values() if v not in ("VERIFIED", "MISSING", "HASH_MISMATCH")),
            "blobs_shared_by_multiple_observations": sum(1 for v in by_blob.values() if v > 1),
            "derivations": len(derivs), "derivations_parsed": sum(1 for d in derivs if d.status == "PARSED"),
            "derivations_parse_failed": sum(1 for d in derivs if d.status == "PARSE_FAILED"),
            "gaps": len(gaps), "gaps_by_kind": dict(sorted(gaps_by_kind.items())), "gaps_superseded_revisions": superseded_gaps,
            "quarantined": sum(1 for o in obs if o.quarantined), "lineage_keys_with_changed_payload": len(changed_lineages),
            "runs": len(runs),
        },
        "mapping": mapping, "per_source": dict(sorted(per_source.items())),
        "coverage": {"collector_securities": ((stored.get("collector") or {}).get("table_counts") or {}).get("securities"),
                     "isins_with_any_observation": len(isins), "isins_with_a_parsed_derivation": len(parsed_isins),
                     "complete_egx_coverage_established": False},
        "provider_dependence": {"independent_corroboration_established": False,
                                "note": "Yahoo-derived data share one upstream with the expansion package's Yahoo captures; EGX route independence is unknown."},
        "eligibility": _eligibility(obs, blob_status, deriv_by_blob, gaps_by_obs, sources),
        "not_established": ["historical availability", "adjustment correctness", "complete EGX coverage", "backtest admission",
                            "recommendation admission"],
    })
    return doc


# ----------------------------------------------------------------------------------------------------- CLI
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m egxlab.staging.collector_bridge",
                                 description="Offline bridge from the research collector's recorded observations into a separate "
                                             "integration home. Reads the collector only; writes only into --dest; no network.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    im = sub.add_parser("import", help="import the collector's recorded observations (idempotent)")
    im.add_argument("--collector-root", required=True, help="the egx_collection_v1 folder (contains data/manifest.sqlite)")
    im.add_argument("--dest", required=True, help="the new integration home (e.g. data/collector_bridge_v1)")
    im.add_argument("--fingerprint-also", action="append", default=[], metavar="PATH",
                    help="an extra file or folder to fingerprint before/after (e.g. an expansion-package file that was read)")
    im.add_argument("--now", help="override the import time (ISO, timezone-aware); for tests")
    st = sub.add_parser("status", help="print the integration home's status (read only)")
    st.add_argument("--dest", required=True)
    ns = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    try:
        if ns.cmd == "import":
            now = _parse_ts(ns.now) if ns.now else None
            if ns.now and now is None:
                raise SystemExit("--now must be a timezone-aware ISO time")
            out = import_collector(Path(ns.collector_root), Path(ns.dest), now=now, fingerprint_also=ns.fingerprint_also)
            out = {k: v for k, v in out.items() if k != "status"}
        else:
            out = status(Path(ns.dest))
    except (DestinationRefused, CollectorSchemaError, BridgeEnvironmentError, FileNotFoundError) as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(out, indent=1, ensure_ascii=True, default=str))
    return 0


__all__ = ["BRIDGE_VERSION", "BridgeDerivation", "BridgeGap", "BridgeRun", "CollectorBlob", "CollectorObservation", "CollectorSchemaError",
           "DestinationRefused", "Snapshot", "compare_fingerprints", "fingerprint_inputs", "import_collector", "main", "snapshot",
           "status", "transformation_identity"]

if __name__ == "__main__":
    raise SystemExit(main())
