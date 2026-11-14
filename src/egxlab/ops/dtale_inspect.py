"""Local analyst inspection helper for copied collector exports (D-Tale optional).

Enforces strict isolation from authoritative collector outputs:
1. Exports are copied into an analyst scratch workspace before any inspection or interactive opening.
2. Pre- and post-inspection SHA-256 tree manifests prove authoritative collector files remain byte-identical.
3. Optional D-Tale session binding refuses non-loopback hosts and paths outside the scratch copy.
"""
from __future__ import annotations

import csv
import hashlib
import importlib
import json
import math
import shutil
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


ALLOWED_EXPORT_SUFFIXES = {".csv", ".json", ".parquet", ".txt", ".md"}
LOOPBACK_HOSTS = {"127.0.0.1", "localhost"}


class DtaleSecurityError(PermissionError):
    """Raised when an inspection path or host violates isolated loopback/copy boundaries."""


class ExportFileDigest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    relpath: str
    size_bytes: int
    sha256: str


class AuthoritativeTreeSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    root: Path
    file_count: int
    files: list[ExportFileDigest]
    manifest_digest: str


class StagedExportCopy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_root: Path
    copy_root: Path
    pre_snapshot: AuthoritativeTreeSnapshot
    copy_mode: Literal["ANALYST_SCRATCH_COPY_ONLY"] = "ANALYST_SCRATCH_COPY_ONLY"
    copied_files: list[str]


class MissingPriceIssue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    table_relpath: str
    row_number: int
    symbol: str | None
    session: str | None
    reason: str


class DuplicateKeyIssue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    table_relpath: str
    row_number: int
    symbol: str
    session: str


class StaleSymbolIssue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    table_relpath: str
    symbol: str
    last_session: date
    age_calendar_days: int


class SuspiciousValueIssue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    table_relpath: str
    row_number: int
    symbol: str | None
    session: str | None
    reason: str
    detail: str


class CopiedExportInspectionReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    copy_mode: Literal["ANALYST_SCRATCH_COPY_ONLY"]
    source_integrity_verified: bool
    pre_manifest_digest: str
    post_snapshot: AuthoritativeTreeSnapshot
    csv_files_scanned: int
    rows_scanned: int
    missing_price_rows: list[MissingPriceIssue] = Field(default_factory=list)
    duplicate_keys: list[DuplicateKeyIssue] = Field(default_factory=list)
    stale_symbols: list[StaleSymbolIssue] = Field(default_factory=list)
    suspicious_value_rows: list[SuspiciousValueIssue] = Field(default_factory=list)


class DtaleSessionInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    available: bool
    copy_mode: Literal["ANALYST_SCRATCH_COPY_ONLY"]
    host: str
    port: int
    target_path: Path
    row_count: int
    columns: list[str]
    source_integrity_verified: bool
    url: str | None = None
    reason: str


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def snapshot_export_tree(root: Path) -> AuthoritativeTreeSnapshot:
    """Compute a deterministic SHA-256 manifest of all regular files under ``root``."""
    resolved = Path(root).resolve()
    if not resolved.is_dir():
        raise FileNotFoundError(f"Export directory does not exist: {resolved}")
    digests: list[ExportFileDigest] = []
    for p in sorted((x for x in resolved.rglob("*") if x.is_file()), key=lambda x: x.relative_to(resolved).as_posix()):
        rel = p.relative_to(resolved).as_posix()
        digests.append(ExportFileDigest(relpath=rel, size_bytes=p.stat().st_size, sha256=_sha256_file(p)))
    manifest_payload = json.dumps(
        [{"relpath": d.relpath, "size_bytes": d.size_bytes, "sha256": d.sha256} for d in digests],
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return AuthoritativeTreeSnapshot(
        root=resolved,
        file_count=len(digests),
        files=digests,
        manifest_digest=hashlib.sha256(manifest_payload).hexdigest(),
    )


def stage_collector_export_copy(source_root: Path, scratch_root: Path) -> StagedExportCopy:
    """Copy collector export tables into an isolated scratch workspace for read/edit exploration."""
    src = Path(source_root).resolve()
    scratch = Path(scratch_root).resolve()
    if scratch == src or scratch.is_relative_to(src):
        raise DtaleSecurityError("Scratch workspace must stay strictly outside the authoritative collector directory.")
    pre = snapshot_export_tree(src)
    copy_root = (scratch / "copied_export").resolve()
    if copy_root.exists():
        shutil.rmtree(copy_root)
    copy_root.mkdir(parents=True, exist_ok=True)
    copied: list[str] = []
    for entry in pre.files:
        src_file = src / entry.relpath
        if src_file.suffix.lower() not in ALLOWED_EXPORT_SUFFIXES:
            continue
        dst_file = copy_root / entry.relpath
        dst_file.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_file, dst_file)
        copied.append(entry.relpath)
    return StagedExportCopy(
        source_root=src,
        copy_root=copy_root,
        pre_snapshot=pre,
        copied_files=copied,
    )


def _parse_float(raw: Any) -> float | None:
    if raw is None:
        return None
    s = str(raw).strip()
    if s == "" or s.lower() in {"nan", "null", "none", "na", "n/a", "-", "--"}:
        return None
    try:
        val = float(s)
    except ValueError:
        return None
    return val if math.isfinite(val) else None


def _pick(row: dict[str, Any], candidates: tuple[str, ...]) -> str | None:
    for col in candidates:
        if col in row:
            val = str(row[col] or "").strip()
            if val:
                return val
    return None


def inspect_copied_collector_export(
    copy: StagedExportCopy,
    *,
    as_of_date: date | None = None,
    stale_calendar_days: int = 5,
    max_abs_daily_return: float = 0.50,
) -> CopiedExportInspectionReport:
    """Run offline tabular checks for missing prices, duplicates, stale dates, and suspicious values on a copy."""
    missing: list[MissingPriceIssue] = []
    dupes: list[DuplicateKeyIssue] = []
    stale: list[StaleSymbolIssue] = []
    suspicious: list[SuspiciousValueIssue] = []
    csv_files = 0
    total_rows = 0

    for csv_path in sorted(copy.copy_root.rglob("*.csv"), key=lambda x: x.relative_to(copy.copy_root).as_posix()):
        rel = csv_path.relative_to(copy.copy_root).as_posix()
        csv_files += 1
        with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh)
            fields = set(reader.fieldnames or [])
            if not fields & {"close", "closePrice", "lastPrice"}:
                continue
            seen_keys: set[tuple[str, str]] = set()
            history_by_symbol: dict[str, list[tuple[date, float, int]]] = defaultdict(list)

            for idx, row in enumerate(reader, start=2):
                total_rows += 1
                symbol = _pick(row, ("symbol", "source_symbol", "ticker", "reuters", "isin"))
                session_str = _pick(row, ("date", "session", "lastTradeDate"))
                close_raw = _pick(row, ("close", "closePrice", "lastPrice"))
                close = _parse_float(close_raw)

                if symbol is None or session_str is None:
                    missing.append(MissingPriceIssue(
                        table_relpath=rel, row_number=idx, symbol=symbol, session=session_str, reason="MISSING_KEY",
                    ))
                    continue
                if close is None or close <= 0:
                    missing.append(MissingPriceIssue(
                        table_relpath=rel, row_number=idx, symbol=symbol, session=session_str,
                        reason="MISSING_OR_NONPOSITIVE_CLOSE",
                    ))

                key = (symbol, session_str)
                if key in seen_keys:
                    dupes.append(DuplicateKeyIssue(table_relpath=rel, row_number=idx, symbol=symbol, session=session_str))
                else:
                    seen_keys.add(key)

                high = _parse_float(_pick(row, ("high",)))
                low = _parse_float(_pick(row, ("low", "lowPrice")))
                vol = _parse_float(_pick(row, ("volume",)))
                if high is not None and low is not None and high < low:
                    suspicious.append(SuspiciousValueIssue(
                        table_relpath=rel, row_number=idx, symbol=symbol, session=session_str,
                        reason="HIGH_BELOW_LOW", detail=f"high={high} < low={low}",
                    ))
                if close is not None and high is not None and low is not None and high >= low:
                    if close < low or close > high:
                        suspicious.append(SuspiciousValueIssue(
                            table_relpath=rel, row_number=idx, symbol=symbol, session=session_str,
                            reason="CLOSE_OUTSIDE_RANGE", detail=f"close={close} outside [{low}, {high}]",
                        ))
                if close is not None and high is not None and low is not None and high < low:
                    if close > high or close < low:
                        suspicious.append(SuspiciousValueIssue(
                            table_relpath=rel, row_number=idx, symbol=symbol, session=session_str,
                            reason="CLOSE_OUTSIDE_RANGE", detail=f"close={close} outside bounds high={high}, low={low}",
                        ))
                if vol is not None and vol < 0:
                    suspicious.append(SuspiciousValueIssue(
                        table_relpath=rel, row_number=idx, symbol=symbol, session=session_str,
                        reason="NEGATIVE_VOLUME", detail=f"volume={vol}",
                    ))

                try:
                    parsed_day = date.fromisoformat(session_str[:10])
                except ValueError:
                    suspicious.append(SuspiciousValueIssue(
                        table_relpath=rel, row_number=idx, symbol=symbol, session=session_str,
                        reason="UNPARSEABLE_SESSION_DATE", detail=f"date={session_str!r}",
                    ))
                    continue

                if close is not None and close > 0:
                    history_by_symbol[symbol].append((parsed_day, close, idx))

            for symbol, obs in sorted(history_by_symbol.items()):
                obs.sort(key=lambda item: (item[0], item[2]))
                latest_day = obs[-1][0]
                if as_of_date is not None:
                    age = (as_of_date - latest_day).days
                    if age > stale_calendar_days:
                        stale.append(StaleSymbolIssue(
                            table_relpath=rel, symbol=symbol, last_session=latest_day, age_calendar_days=age,
                        ))
                dedup_by_day: dict[date, tuple[float, int]] = {}
                for d, c, rn in obs:
                    dedup_by_day.setdefault(d, (c, rn))
                ordered = sorted(dedup_by_day.items(), key=lambda x: x[0])
                for prev, cur in zip(ordered, ordered[1:]):
                    prev_close = prev[1][0]
                    cur_day, (cur_close, cur_row) = cur
                    ret = (cur_close / prev_close) - 1.0
                    if abs(ret) > max_abs_daily_return:
                        suspicious.append(SuspiciousValueIssue(
                            table_relpath=rel, row_number=cur_row, symbol=symbol, session=cur_day.isoformat(),
                            reason="OVERSIZED_RETURN",
                            detail=f"close moved {prev_close} -> {cur_close} ({ret:.1%})",
                        ))

    post_snapshot = snapshot_export_tree(copy.source_root)
    return CopiedExportInspectionReport(
        copy_mode=copy.copy_mode,
        source_integrity_verified=(post_snapshot.manifest_digest == copy.pre_snapshot.manifest_digest),
        pre_manifest_digest=copy.pre_snapshot.manifest_digest,
        post_snapshot=post_snapshot,
        csv_files_scanned=csv_files,
        rows_scanned=total_rows,
        missing_price_rows=missing,
        duplicate_keys=dupes,
        stale_symbols=stale,
        suspicious_value_rows=suspicious,
    )


def launch_dtale_on_copy(
    copy: StagedExportCopy,
    table_relpath: str,
    *,
    host: str = "127.0.0.1",
    port: int = 40000,
    open_browser: bool = False,
) -> DtaleSessionInfo:
    """Bind D-Tale (when installed) strictly on localhost against a copied table inside ``copy.copy_root``."""
    if host not in LOOPBACK_HOSTS:
        raise DtaleSecurityError(f"D-Tale host must stay loopback (127.0.0.1 or localhost), got {host!r}.")
    copy_root = copy.copy_root.resolve()
    source_root = copy.source_root.resolve()
    target = (copy_root / table_relpath).resolve()
    if not target.is_relative_to(copy_root) or target.is_relative_to(source_root):
        raise DtaleSecurityError("Target table path must stay strictly inside the isolated scratch copy.")
    if not target.is_file():
        raise FileNotFoundError(f"Copied table not found: {target}")

    with target.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.reader(fh)
        header = next(reader, [])
        row_count = sum(1 for _ in reader)

    post_snapshot = snapshot_export_tree(source_root)
    integrity_ok = post_snapshot.manifest_digest == copy.pre_snapshot.manifest_digest

    try:
        dtale_mod = importlib.import_module("dtale")
    except ImportError:
        return DtaleSessionInfo(
            available=False,
            copy_mode=copy.copy_mode,
            host=host,
            port=port,
            target_path=target,
            row_count=row_count,
            columns=header,
            source_integrity_verified=integrity_ok,
            url=None,
            reason="dtale package is not installed in this environment; offline inspection completed on isolated copy",
        )

    import pandas as pd

    df = pd.read_csv(target)
    instance = dtale_mod.show(df, host=host, port=port, open_browser=open_browser, subprocess=False)
    url = getattr(instance, "_main_url", None) or f"http://{host}:{port}"
    return DtaleSessionInfo(
        available=True,
        copy_mode=copy.copy_mode,
        host=host,
        port=port,
        target_path=target,
        row_count=len(df),
        columns=list(df.columns),
        source_integrity_verified=integrity_ok,
        url=str(url),
        reason="D-Tale session started on isolated scratch copy",
    )
