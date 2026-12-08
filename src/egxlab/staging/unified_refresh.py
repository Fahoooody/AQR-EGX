"""Unified daily collection, checkpointing, backfill, quota enforcement, and LKG recovery (A09)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import json
import os
from pathlib import Path
import socket
import sys
from typing import Any, Callable, Iterable, Mapping, Sequence

from egxlab.staging.core import CAIRO, EgxCalendar

REFRESH_DOMAINS: tuple[str, ...] = (
    "prices",
    "news",
    "disclosures",
    "official_notices",
    "corporate_actions",
    "fundamentals",
)

DEFAULT_SOURCE_QUOTAS: dict[str, int] = {
    "egx": 25,
    "eodhd": 20,
    "tradingview": 500,
    "rss": 200,
}


class DuplicateRunError(RuntimeError):
    """Raised when a concurrent unified refresh run holds the active lockfile."""


class QuotaExhaustedError(RuntimeError):
    """Raised or signalled by a domain handler when a source quota cap prevents completion."""


@dataclass(frozen=True)
class DomainTaskResult:
    status: str  # OK | QUOTA_EXHAUSTED | FAILED
    processed_dates: tuple[str, ...] = ()
    deferred_dates: tuple[str, ...] = ()
    source: str | None = None
    quota_used: int = 0
    error: str | None = None
    snapshot_id: str | None = None
    snapshot_dir: str | None = None
    metadata: dict[str, Any] | None = None


def compute_missed_sessions(
    last_ok_date: date | None,
    target_date: date,
    calendar: EgxCalendar | None = None,
) -> list[date]:
    """Return all EGX trading sessions strictly after ``last_ok_date`` through ``target_date``."""
    cal = calendar or EgxCalendar.load()
    if last_ok_date is None:
        return [d for d in [target_date] if cal.is_session(d)]
    if last_ok_date >= target_date:
        return []
    return cal.sessions_between(last_ok_date + timedelta(days=1), target_date)


def _atomic_write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _is_pid_alive(pid: Any) -> bool:
    try:
        ip = int(pid)
    except (TypeError, ValueError):
        return False
    if ip <= 0:
        return False
    if ip == os.getpid():
        return True
    if sys.platform == "win32":
        try:
            import ctypes

            kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
            handle = kernel32.OpenProcess(0x1000, False, ip)  # PROCESS_QUERY_LIMITED_INFORMATION
            if not handle:
                err = kernel32.GetLastError()
                return err == 5  # ERROR_ACCESS_DENIED means process exists
            try:
                code = ctypes.c_uint(0)
                if kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                    return code.value == 259  # STILL_ACTIVE
                return False
            finally:
                kernel32.CloseHandle(handle)
        except Exception:
            return True
    try:
        os.kill(ip, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return True


class _RefreshLock:
    def __init__(self, lock_path: Path, *, timeout_seconds: int = 3600) -> None:
        self.lock_path = lock_path
        self.timeout_seconds = max(1, int(timeout_seconds))
        self._held = False

    def __enter__(self) -> "_RefreshLock":
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        now = datetime.now(timezone.utc)
        hostname = socket.gethostname()
        for _ in range(2):
            try:
                fd = os.open(str(self.lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                try:
                    info = json.dumps({"pid": os.getpid(), "host": hostname, "acquired_at_utc": now.isoformat()})
                    os.write(fd, info.encode("utf-8"))
                finally:
                    os.close(fd)
                self._held = True
                return self
            except FileExistsError:
                stale = False
                try:
                    raw = json.loads(self.lock_path.read_text(encoding="utf-8"))
                    acq = datetime.fromisoformat(str(raw.get("acquired_at_utc", "")).replace("Z", "+00:00"))
                    if acq.tzinfo is None:
                        acq = acq.replace(tzinfo=timezone.utc)
                    age_s = (now - acq).total_seconds()
                    stale = age_s > self.timeout_seconds
                    if (
                        not stale
                        and age_s > 5.0
                        and raw.get("host") == hostname
                        and not _is_pid_alive(raw.get("pid"))
                    ):
                        stale = True
                except Exception:
                    try:
                        age = now.timestamp() - self.lock_path.stat().st_mtime
                        stale = age > self.timeout_seconds
                    except OSError:
                        stale = False
                if stale:
                    try:
                        self.lock_path.unlink()
                    except OSError:
                        pass
                    continue
                raise DuplicateRunError(f"DUPLICATE_RUN_BLOCKED: lockfile active at {self.lock_path}")
        raise DuplicateRunError(f"DUPLICATE_RUN_BLOCKED: unable to acquire {self.lock_path}")

    def __exit__(self, *_args: Any) -> None:
        if self._held:
            try:
                self.lock_path.unlink()
            except OSError:
                pass
            self._held = False


class UnifiedRefreshCoordinator:
    """Single-flight checkpoint, backfill, quota, failure-isolation, and LKG coordinator."""

    def __init__(
        self,
        state_dir: Path,
        *,
        lock_timeout_seconds: int = 3600,
        default_quotas: Mapping[str, int] | None = None,
    ) -> None:
        self.state_dir = Path(state_dir)
        self.checkpoint_path = self.state_dir / "refresh_checkpoint.json"
        self.lock_path = self.state_dir / "refresh.lock"
        self.lock_timeout_seconds = lock_timeout_seconds
        self.default_quotas = dict(DEFAULT_SOURCE_QUOTAS)
        if default_quotas:
            self.default_quotas.update({k: int(v) for k, v in default_quotas.items()})

    def _empty_state(self) -> dict[str, Any]:
        return {
            "schema": "aqr-unified-refresh/1",
            "domains": {
                d: {
                    "last_ok_date": None,
                    "pending_missed_days": [],
                    "backfill_queue": [],
                    "last_status": "NEVER_RUN",
                    "last_error": None,
                    "last_updated_utc": None,
                    "lkg": None,
                }
                for d in REFRESH_DOMAINS
            },
            "quotas_used": {},
            "failures": [],
            "lkg_snapshot": None,
            "last_run": None,
        }

    def _load_checkpoint_unlocked(self) -> dict[str, Any]:
        if not self.checkpoint_path.is_file():
            return self._empty_state()
        try:
            data = json.loads(self.checkpoint_path.read_text(encoding="utf-8"))
        except Exception:
            return self._empty_state()
        base = self._empty_state()
        if isinstance(data, dict):
            doms = data.get("domains") or {}
            for d in REFRESH_DOMAINS:
                if isinstance(doms.get(d), dict):
                    base["domains"][d].update(doms[d])
            if isinstance(data.get("quotas_used"), dict):
                base["quotas_used"] = dict(data["quotas_used"])
            if isinstance(data.get("failures"), list):
                base["failures"] = list(data["failures"])[-100:]
            base["lkg_snapshot"] = data.get("lkg_snapshot")
            base["last_run"] = data.get("last_run")
        return base

    def load_checkpoint(self) -> dict[str, Any]:
        return self._load_checkpoint_unlocked()

    def save_checkpoint(self, state: Mapping[str, Any]) -> None:
        _atomic_write_json(self.checkpoint_path, state)

    def remaining_quota(
        self,
        source: str,
        *,
        on_date: date | None = None,
        quotas: Mapping[str, int] | None = None,
        state: Mapping[str, Any] | None = None,
    ) -> int:
        day_key = (on_date or datetime.now(timezone.utc).date()).isoformat()
        caps = dict(self.default_quotas)
        if quotas:
            caps.update({k: int(v) for k, v in quotas.items()})
        cap = int(caps.get(source, 0))
        st = state if state is not None else self._load_checkpoint_unlocked()
        used = int((st.get("quotas_used") or {}).get(day_key, {}).get(source, 0))
        return max(0, cap - used)

    def enqueue_backfill(self, domain: str, dates: Sequence[date | str]) -> list[str]:
        if domain not in REFRESH_DOMAINS:
            raise ValueError(f"Unsupported domain {domain!r}; expected one of {REFRESH_DOMAINS}")
        with _RefreshLock(self.lock_path, timeout_seconds=self.lock_timeout_seconds):
            st = self._load_checkpoint_unlocked()
            dom = st["domains"][domain]
            existing = set(dom.get("backfill_queue") or [])
            for raw in dates:
                iso = raw.isoformat() if isinstance(raw, date) else date.fromisoformat(str(raw)).isoformat()
                existing.add(iso)
            dom["backfill_queue"] = sorted(existing)
            self.save_checkpoint(st)
            return list(dom["backfill_queue"])

    def record_snapshot_lkg(self, snapshot_id: str, snapshot_dir: Path | str | None = None) -> None:
        with _RefreshLock(self.lock_path, timeout_seconds=self.lock_timeout_seconds):
            st = self._load_checkpoint_unlocked()
            st["lkg_snapshot"] = {
                "snapshot_id": str(snapshot_id),
                "snapshot_dir": str(snapshot_dir) if snapshot_dir is not None else None,
                "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
            }
            self.save_checkpoint(st)

    def recover_last_known_good(self, domain: str | None = None) -> dict[str, Any]:
        st = self.load_checkpoint()
        if domain is not None:
            if domain not in REFRESH_DOMAINS:
                raise ValueError(f"Unsupported domain {domain!r}")
            dom_lkg = (st["domains"][domain] or {}).get("lkg")
            return {"domain": domain, "lkg": dom_lkg, "recovered": dom_lkg is not None}
        snap = st.get("lkg_snapshot")
        snap_ok = False
        if isinstance(snap, dict):
            sdir = snap.get("snapshot_dir")
            snap_ok = bool(snap.get("snapshot_id")) and (sdir is None or Path(sdir).exists())
        return {
            "lkg_snapshot": snap if snap_ok else None,
            "snapshot_valid": snap_ok,
            "domains": {d: (st["domains"][d] or {}).get("lkg") for d in REFRESH_DOMAINS},
        }

    def run_cycle(
        self,
        handlers: Mapping[str, Callable[[list[date], dict[str, Any]], Mapping[str, Any] | DomainTaskResult]],
        *,
        target_date: date | None = None,
        calendar: EgxCalendar | None = None,
        quotas: Mapping[str, int] | None = None,
        domain_sources: Mapping[str, str] | None = None,
        max_backfill_per_run: int = 5,
        latest_snapshot_domains: Iterable[str] = (),
    ) -> dict[str, Any]:
        """Run missed-day catchup + bounded historical backfill across domains with locking & LKG preservation."""
        cal = calendar or EgxCalendar.load()
        now_utc = datetime.now(timezone.utc)
        t_day = target_date or cal.last_expected_completed_session(now_utc)
        quota_day = now_utc.astimezone(CAIRO).date().isoformat()
        latest_only = {str(d).strip() for d in latest_snapshot_domains}
        caps = dict(self.default_quotas)
        if quotas:
            caps.update({k: int(v) for k, v in quotas.items()})
        src_map = dict(domain_sources or {})

        with _RefreshLock(self.lock_path, timeout_seconds=self.lock_timeout_seconds):
            st = self.load_checkpoint()
            day_usage = st.setdefault("quotas_used", {}).setdefault(quota_day, {})
            summary: dict[str, Any] = {
                "target_date": t_day.isoformat(),
                "started_at_utc": now_utc.isoformat(),
                "domains": {},
                "any_failed": False,
                "lkg_preserved": False,
            }

            for dom in REFRESH_DOMAINS:
                if dom not in handlers:
                    continue
                d_state = st["domains"][dom]
                last_ok = date.fromisoformat(d_state["last_ok_date"]) if d_state.get("last_ok_date") else None
                missed = compute_missed_sessions(last_ok, t_day, cal)
                pending = sorted(set(d_state.get("pending_missed_days") or []) | {d.isoformat() for d in missed})
                pending_set = set(pending)
                backfill = sorted(set(d_state.get("backfill_queue") or []))
                batch_backfill = [b for b in backfill if b not in pending_set][:max(0, int(max_backfill_per_run))]
                # Prioritize current missed-session catchup strictly ahead of historical backfill
                work_isos = pending + batch_backfill
                work_dates = [date.fromisoformat(s) for s in work_isos]

                src = src_map.get(dom)
                if src:
                    rem = max(0, int(caps.get(src, 0)) - int(day_usage.get(src, 0)))
                    if rem <= 0:
                        d_state["pending_missed_days"] = pending
                        d_state["last_status"] = "QUOTA_EXHAUSTED"
                        d_state["last_error"] = f"Quota exhausted for source {src}"
                        d_state["last_updated_utc"] = now_utc.isoformat()
                        st["failures"].append({"at_utc": now_utc.isoformat(), "domain": dom, "reason": "QUOTA_EXHAUSTED", "source": src})
                        summary["domains"][dom] = {"status": "QUOTA_EXHAUSTED", "deferred": len(work_isos), "lkg_preserved": True}
                        summary["lkg_preserved"] = True
                        continue
                    if work_dates:
                        work_dates = work_dates[:rem]

                ctx = {
                    "domain": dom,
                    "target_date": t_day,
                    "quota_day": quota_day,
                    "remaining_quota": None if not src else max(0, int(caps.get(src, 0)) - int(day_usage.get(src, 0))),
                    "caps": caps,
                    "day_usage": day_usage,
                }
                try:
                    raw_res = handlers[dom](work_dates, ctx)
                    if isinstance(raw_res, DomainTaskResult):
                        res = raw_res
                    else:
                        d_res = dict(raw_res or {})
                        st_val = str(d_res.get("status", "OK"))
                        raw_proc = d_res.get("processed_dates")
                        if raw_proc is not None:
                            proc_tup = tuple(str(x) for x in raw_proc)
                        elif st_val == "OK":
                            proc_tup = tuple(d.isoformat() for d in work_dates)
                        else:
                            proc_tup = ()
                        res = DomainTaskResult(
                            status=st_val,
                            processed_dates=proc_tup,
                            deferred_dates=tuple(str(x) for x in (d_res.get("deferred_dates") or [])),
                            source=d_res.get("source") or src,
                            quota_used=int(d_res.get("quota_used") or 0),
                            error=d_res.get("error"),
                            snapshot_id=d_res.get("snapshot_id"),
                            snapshot_dir=d_res.get("snapshot_dir"),
                            metadata=d_res.get("metadata"),
                        )
                except QuotaExhaustedError as exc:
                    res = DomainTaskResult(status="QUOTA_EXHAUSTED", deferred_dates=tuple(work_isos), source=src, error=str(exc))
                except Exception as exc:
                    res = DomainTaskResult(status="FAILED", deferred_dates=tuple(work_isos), source=src, error=f"{type(exc).__name__}: {exc}")

                used_src = res.source or src
                if used_src and res.quota_used > 0:
                    day_usage[used_src] = int(day_usage.get(used_src, 0)) + int(res.quota_used)

                done_set = set(res.processed_dates) if res.status == "OK" else set()
                remaining_pending = [s for s in pending if s not in done_set]
                remaining_backfill = [s for s in backfill if s not in done_set]
                for x in res.deferred_dates:
                    if x in pending_set and x not in remaining_pending:
                        remaining_pending.append(x)
                d_state["pending_missed_days"] = sorted(set(remaining_pending))
                d_state["backfill_queue"] = sorted(set(remaining_backfill))
                d_state["last_status"] = res.status
                d_state["last_error"] = res.error
                d_state["last_updated_utc"] = datetime.now(timezone.utc).isoformat()

                if res.status == "OK":
                    if dom in latest_only and done_set:
                        max_done = max(done_set)
                        # Latest-snapshot sources (e.g. live screener) cannot backfill missed historical EOD bars:
                        # record unfulfilled prior sessions in unbackfillable_gaps so last_ok_date advances cleanly.
                        prior_gaps = sorted({
                            s for s in (*d_state.get("unbackfillable_gaps", ()), *d_state["pending_missed_days"])
                            if s < max_done and s not in done_set
                        })
                        if prior_gaps:
                            d_state["unbackfillable_gaps"] = prior_gaps
                        d_state["pending_missed_days"] = [s for s in d_state["pending_missed_days"] if s > max_done]
                        if d_state.get("last_ok_date") is None or max_done > str(d_state["last_ok_date"]):
                            d_state["last_ok_date"] = max_done
                    else:
                        earliest_pending = min(d_state["pending_missed_days"]) if d_state["pending_missed_days"] else None
                        eligible_watermark = [s for s in done_set if earliest_pending is None or s < earliest_pending]
                        if eligible_watermark:
                            max_done = max(eligible_watermark)
                            if d_state.get("last_ok_date") is None or max_done > str(d_state["last_ok_date"]):
                                d_state["last_ok_date"] = max_done
                        elif last_ok is None and not work_dates and earliest_pending is None:
                            d_state["last_ok_date"] = t_day.isoformat()
                    d_state["lkg"] = {
                        "last_ok_date": d_state["last_ok_date"],
                        "updated_at_utc": d_state["last_updated_utc"],
                        "snapshot_id": res.snapshot_id,
                        "metadata": res.metadata,
                    }
                    if res.snapshot_id:
                        st["lkg_snapshot"] = {
                            "snapshot_id": res.snapshot_id,
                            "snapshot_dir": res.snapshot_dir,
                            "recorded_at_utc": d_state["last_updated_utc"],
                        }
                    summary["domains"][dom] = {
                        "status": "OK",
                        "processed": sorted(done_set),
                        "pending": len(d_state["pending_missed_days"]),
                        "backfill_remaining": len(d_state["backfill_queue"]),
                    }
                else:
                    summary["any_failed"] = summary["any_failed"] or (res.status == "FAILED")
                    summary["lkg_preserved"] = True
                    st["failures"].append({
                        "at_utc": d_state["last_updated_utc"],
                        "domain": dom,
                        "reason": res.status,
                        "error": res.error,
                    })
                    summary["domains"][dom] = {
                        "status": res.status,
                        "error": res.error,
                        "pending": len(d_state["pending_missed_days"]),
                        "backfill_remaining": len(d_state["backfill_queue"]),
                        "lkg_preserved": True,
                    }

            st["failures"] = st["failures"][-100:]
            st["last_run"] = summary
            self.save_checkpoint(st)
            return summary


__all__ = [
    "DEFAULT_SOURCE_QUOTAS",
    "DomainTaskResult",
    "DuplicateRunError",
    "QuotaExhaustedError",
    "REFRESH_DOMAINS",
    "UnifiedRefreshCoordinator",
    "compute_missed_sessions",
]
