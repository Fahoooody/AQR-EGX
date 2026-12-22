"""Research and Data & system read models for the local API.

Everything here is read-only: the store through a read-only handle, the owner's collector through its ``run.json`` records
(read, never written), and the Windows scheduled task through a read-only ``schtasks /Query``. A run counts as complete
only when every recorded step exited 0; a report file existing proves nothing about the steps that produced it."""
from __future__ import annotations

import csv
import io
import json
import os
import subprocess
import sys
import threading
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from egxlab import contracts as C
from egxlab.api import contracts as A
from egxlab.api.service import ReadService, _date, _plain, counts_of
from egxlab.ui import helpers as H
from egxlab.ui import plain

TASK_NAME = "EGX-Research-Collector-v1"
TASK_CANDIDATES = (TASK_NAME, "EGX-Daily-EOD-Refresh", "EGXQuantLabDaily")
_task_cache: dict[str, tuple[float, A.ScheduledTask]] = {}
_fresh_cache: dict[tuple[Any, ...], A.Freshness] = {}
FRESHNESS_WINDOWS = (20, 60, 120, 250, None)      # None = all stored sessions
FRESHNESS_CACHE_MAX = 16
_cache_lock = threading.Lock()


# --------------------------------------------------------------------------------------------- research
def research(svc: ReadService) -> A.Envelope[A.Research]:
    from egxlab.research import findings
    from egxlab.research import registry

    allowed = {o.value for o in svc.origins}
    with svc.store() as s:
        mine_h = {h.hypothesis_id for h in s.query(C.Hypothesis) if h.origin.value in allowed}
        mine_a = {a.approval_id for a in s.query(registry.ApprovalRecord) if a.origin.value in allowed}
        strategies = [r for r in H.queue_rows(s) if r["Hypothesis"] in mine_h]
        approvals = [a for a in H.approval_rows(s) if a["Approval"] in mine_a]
        approved = {a.packet_id for a in s.query(registry.ApprovalRecord)}
        retired = {r.approval_id for r in s.query(registry.RetirementRecord)}
        active = {a.packet_id for a in s.query(registry.ApprovalRecord) if a.approval_id not in retired}
        packets = []
        for p in sorted((p for p in s.query(registry.PromotionPacket) if p.origin.value in allowed),
                        key=lambda p: p.created_at, reverse=True):
            gates = [A.GateRow(name=g.name, title=plain.gate_info(g.name)["title"], explain=plain.gate_info(g.name)["explain"],
                               passed=g.passed, value=g.value, threshold=g.threshold, note=g.note) for g in p.gates]
            ok, why = True, "All checks passed; the owner may approve it."
            if p.origin.value not in allowed:
                ok, why = False, f"This packet's data origin ({p.origin.value}) cannot be approved in {svc.mode} mode."
            elif not p.all_passed:
                ok, why = False, "At least one check failed, so it cannot be approved."
            elif p.packet_id in active:
                ok, why = False, "Already approved."
            else:
                from egxlab.research import strategy_binding as SB
                problems = SB.verify_for_approval(s, p)       # the same checks registry.approve applies
                if problems:
                    ok, why = False, "Cannot be approved: " + problems[0]
            packets.append(A.PacketRow(packet_id=p.packet_id, hypothesis_id=p.hypothesis_id, strategy_version=p.strategy_version,
                                       origin=p.origin.value, all_passed=p.all_passed, gates=gates,
                                       approved=p.packet_id in approved, approvable=ok, approvable_reason=why))
        camps = [c for c in findings.all_summaries(s) if c.get("origin") in allowed]
        vis, _ = svc._visible(s)
    data = A.Research(strategies=strategies, packets=packets, approvals=approvals,
                      campaigns=json.loads(json.dumps(camps, default=str)),
                      current_strategy=(vis[0].body.get("strategy") if vis else None))   # None when the lane refuses it
    return A.Envelope[A.Research](meta=svc.meta("RESEARCH"), data=data)


# ----------------------------------------------------------------------------------------------- system
def _run_status(status: str, d: dict[str, Any]) -> tuple[str, str]:
    st = (status or "").upper()
    if st == "COMPLETE" and not d.get("stage_errors"):
        return "COMPLETE", "Completed"
    if st == "PARTIAL" or (st == "COMPLETE" and d.get("stage_errors")):
        n, vu = len(d.get("stage_errors") or []), d.get("valuation_unavailable") or []
        why = ([f"{n} stage(s) failed"] if n or not vu else []) + (
            [f"portfolio valuation unavailable ({len(vu)} held without a price)"] if vu else [])
        return "PARTIAL", "Partial: " + "; ".join(why)
    if st in ("FAILED", "ERROR"):
        return "FAILED", "Failed" + (f": {d['error']}" if d.get("error") else "")
    if st == "STARTED":
        return "STARTED", "Started, not recorded as finished (running or interrupted)"
    return "OTHER", st.capitalize() or "Unknown"


def _runs(s: Any) -> list[A.RunRow]:
    rows = s.conn.execute("SELECT run_id,kind,as_of,status,started_at,finished_at,detail FROM runs ORDER BY started_at DESC "
                          "LIMIT 60").fetchall()
    out = []
    for r in rows:
        try:
            d = json.loads(r["detail"] or "{}")
        except ValueError:
            d = {}
        code, text = _run_status(r["status"], d)
        out.append(A.RunRow(run_id=r["run_id"], kind=r["kind"], as_of=r["as_of"], status=code, status_text=text,
                            started=r["started_at"], finished=r["finished_at"], flags=len(d.get("flags") or []),
                            stage_errors=len(d.get("stage_errors") or [])))
    return out


def _backups(backups_dir: Path) -> tuple[list[dict[str, Any]], int | None]:
    """Backups ordered by the creation time recorded in each manifest (not by folder name)."""
    rows = H.backup_rows(backups_dir)

    def created(r: dict[str, Any]) -> str:
        c = str(r.get("Created") or "")
        return c if c and c != H.DASH else ""
    rows.sort(key=created, reverse=True)
    age = H.latest_backup_age_days([r for r in rows if created(r)], date.today())
    return rows, age


def _ai(svc: ReadService, s: Any) -> dict[str, Any]:
    from egxlab.agents import attempts as AT

    ai = svc.settings.ai
    hydrogen_configured = bool((os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "").strip())
    hydrogen_model = None
    try:
        from egxlab.agents.hydrogen import DEFAULT_MODEL, _resolve_api_key

        hydrogen_model = DEFAULT_MODEL
        if not hydrogen_configured:
            k, _ = _resolve_api_key()
            hydrogen_configured = bool((k or "").strip())
    except Exception:
        pass
    atts = s.query(AT.ModelAttempt)
    outs = {o.attempt_id: o for o in s.query(AT.ModelAttemptOutcome)}
    by: dict[str, int] = {}
    known_in = known_out = 0
    for a in atts:
        o = outs.get(a.attempt_id)
        k = "UNRESOLVED" if o is None else o.outcome
        by[k] = by.get(k, 0) + 1
        if o is not None and o.usage_known and not a.is_mock:
            known_in += o.input_tokens or 0
            known_out += o.output_tokens or 0
    enabled = (ai.provider not in ("none",)) or hydrogen_configured
    eff_provider = ai.provider if ai.provider not in ("none",) else ("gemini-interactions" if hydrogen_configured else "none")
    eff_model = ai.model or (hydrogen_model if hydrogen_configured else None)
    return {"provider": eff_provider, "model": eff_model, "enabled": enabled,
            "hydrogen_configured": hydrogen_configured,
            "ceilings_per_run": {"calls": ai.max_calls_per_run, "input_tokens": ai.max_input_tokens_per_run,
                                 "output_tokens": ai.max_output_tokens_per_run, "cost_usd": ai.max_cost_usd_per_run},
            "attempts": {"total": len(atts), "by_outcome": by, "mock_or_fixture": sum(1 for a in atts if a.is_mock),
                         "input_tokens_known": known_in, "output_tokens_known": known_out},
            "note": ("Every model request is counted before it is sent; unknown usage stays unknown. Costs, when shown, "
                     "are estimates from recorded list prices, not provider bills."),
            "recent_usage": H.usage_rows(s, limit=30)}


_ERROR_TEXT_LIMIT = 240          # one line of a child's error, or of the launcher's own, and no more


def _step_note(step: dict[str, Any]) -> str:
    if step.get("exit_code") in (0, None) and not step.get("timed_out"):
        return ""
    p = step.get("stderr")
    try:
        text = Path(p).read_text(encoding="utf-8-sig", errors="replace") if p else ""
    except OSError:
        text = ""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    return (lines[-1][: _ERROR_TEXT_LIMIT] if lines else "No error text was recorded.")


# The launcher's own verdict, as `runs\<stamp>\run.json` records it since T-024. Only these states are read; anything
# else is treated as a record without a verdict, so an older launcher and a newer one both read as they always did.
_SEVERE_LEAD = {
    "CRITICAL": "Collection finished, but the run reported a critical failure.",
    "ERROR": "Collection finished, but the run reported an error.",
}
_OUTCOME_STATES = {"HEALTHY", "DEGRADED_MARKET_OUTPUT", "DEGRADED_OPTIONAL_SOURCE", *_SEVERE_LEAD}


def _outcome_verdict(record: dict[str, Any]) -> tuple[str, dict[str, Any]] | None:
    """The launcher's verdict when this build recognises it, otherwise ``None``.

    ``None`` is not "healthy": it means the record carries no verdict this build can read, and the step record decides,
    exactly as before the field existed. That is what keeps historical records and a future state name from being
    silently reinterpreted. ``HEALTHY`` is returned like any other state but has no branch of its own: it can therefore
    never hide a step that failed, because the step record is what produced the status in the first place.
    """
    outcome = record.get("outcome")
    if not isinstance(outcome, dict):
        return None
    state = outcome.get("state")
    if not isinstance(state, str) or state not in _OUTCOME_STATES:
        return None
    return state, outcome


def _as_sentence(text: str) -> str:
    text = text.strip()
    if not text:
        return ""
    return text[0].upper() + text[1:] + ("" if text.endswith(".") else ".")


def _names(items: Any) -> list[str]:
    return [x for x in items if isinstance(x, str) and x] if isinstance(items, list) else []


def _pipeline(outcome: dict[str, Any]) -> dict[str, Any] | None:
    """The record's market verdict, when it holds one that names a state rather than an empty string."""
    pipeline = outcome.get("market_pipeline")
    if not isinstance(pipeline, dict):
        return None
    state = pipeline.get("state")
    if not isinstance(state, str) or not state.strip():
        return None
    return {**pipeline, "state": state.strip()}


def _published(pipeline: dict[str, Any]) -> bool | None:
    """Whether the snapshot was published, when the record says so with an actual boolean."""
    published = pipeline.get("published")
    return published if isinstance(published, bool) else None


def _market_text(outcome: dict[str, Any]) -> str:
    """Why the market output is incomplete, from the structured fields rather than the free-text reasons.

    The launcher writes ``market_pipeline`` with the build's own state and whether it published; building the sentence
    from those cannot drift from what the record says. Only ``PARTIAL`` means "built, but incomplete": any other state
    in a record the launcher called market-degraded contradicts itself, so the sentence reports the state it found and
    claims neither completeness nor incompleteness.
    """
    pipeline = _pipeline(outcome)
    if pipeline and pipeline["state"] == "PARTIAL":
        published = _published(pipeline)
        tail = ("The build reported PARTIAL and published the snapshot." if published is True
                else "The build reported PARTIAL and did not publish the snapshot." if published is False
                else "The build reported PARTIAL and its publication state is not recorded.")
        lead = "Collection finished, but the market output is incomplete."
    elif pipeline:
        lead, tail = ("Collection finished, but the market output could not be verified.",
                      f"The build reported {pipeline['state']}.")
    else:
        lead, tail = "Collection finished, but the market output could not be verified.", "The build left no readable verdict."
    optional = _names(outcome.get("optional_failed_steps"))
    if optional:
        tail += f" The optional source also failed: {', '.join(optional)}."
    return f"{lead} {tail}"


def _optional_text(outcome: dict[str, Any], steps: list[Any]) -> str:
    """Why the optional source failed, naming the step and the exit code the step record already holds.

    The sentence about the market half is only written when the record actually carries a market verdict saying the
    build was fine and published: a run with no pipeline step must not be told its market output is complete, and
    neither must one whose own verdict says otherwise.
    """
    codes = {s.step: s.exit_code for s in steps}
    named = [f"{name} exited {codes[name]}" if codes.get(name) is not None else name
             for name in _names(outcome.get("optional_failed_steps"))]
    text = (f"Collection finished, but an optional source failed: {', '.join(named)}." if named
            else "Collection finished, but an optional source failed.")
    pipeline = _pipeline(outcome)
    if pipeline and pipeline["state"] == "OK" and _published(pipeline) is True:
        text += " The market output is complete."
    return text


def _severe_detail(state: str, outcome: dict[str, Any]) -> str:
    """The launcher's own words for a critical or error run.

    An error record has an error text of its own; a critical record does not — it is a verdict about steps or a build —
    so both fall back to the first stated reason.
    """
    if state == "ERROR":
        error = outcome.get("error")
        if isinstance(error, str) and error.strip():
            return _as_sentence(error.strip()[: _ERROR_TEXT_LIMIT])
    reasons = _names(outcome.get("reasons"))
    return _as_sentence(reasons[0]) if reasons else ""


def _severe_text(state: str, outcome: dict[str, Any]) -> str:
    return f"{_SEVERE_LEAD[state]} {_severe_detail(state, outcome)}".strip()


def collector_runs(root: Path | None, limit: int = 6) -> list[A.CollectorRun]:
    """The collector's own run records, newest first, each with the status a person reads.

    The order is fixed. A record that cannot be read, and a record without a finish time, are both unfinished, whatever
    they claim: the launcher writes its own outcome into an aborted run, and calling that finished would hide the
    interruption. A finished run is then judged on its steps — none completed is FAILED, some failed is PARTIAL, all
    clean is COMPLETE — and finally the launcher's verdict can only move it towards less healthy: a degraded verdict
    makes a clean run PARTIAL, a critical verdict can do the same when no step failed, and an error verdict adds the
    launcher's own message — to the step wording, or in place of it when no step failed. A record with no verdict this
    build recognises is judged on its steps alone, exactly as before the field existed.
    """
    if root is None or not (root / "runs").is_dir():
        return []
    out = []
    for d in sorted((p for p in (root / "runs").iterdir() if p.is_dir()), reverse=True)[:limit]:
        try:
            r = json.loads((d / "run.json").read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            out.append(A.CollectorRun(stamp=d.name, finished_at=None, status="RUNNING_OR_INTERRUPTED",
                                      status_text="No readable run record (still running, or interrupted)", steps=[],
                                      admission=None, production_eligible=None))
            continue
        steps = [A.CollectorStep(step=str(x.get("step")), exit_code=x.get("exit_code"), timed_out=bool(x.get("timed_out")),
                                 note=_step_note(x)) for x in r.get("steps") or []]
        bad = [x for x in steps if x.exit_code not in (0,) or x.timed_out]
        verdict = _outcome_verdict(r)
        if not r.get("finished_at_utc"):
            # A run that never recorded its end is unfinished, whatever its outcome field says: an aborted run writes
            # one, and calling that a finished run would hide the interruption. The launcher's own error text is carried
            # in the sentence, so a crash is not indistinguishable from a run that is still going.
            status, text = "RUNNING_OR_INTERRUPTED", "Not recorded as finished"
            if verdict and verdict[0] == "ERROR":
                detail = _severe_detail("ERROR", verdict[1])
                if detail:
                    text = f"{text}. {detail}"
        elif not steps or len(bad) == len(steps):
            status, text = "FAILED", "Failed: no step completed"
        elif bad:
            status, text = "PARTIAL", f"Partial: {len(bad)} of {len(steps)} steps failed ({', '.join(x.step for x in bad)})"
        else:
            status, text = "COMPLETE", f"All {len(steps)} steps exited normally (data quality is checked separately)"
        # The verdict can only make a run look less healthy than its steps do, never more: a degraded verdict cannot
        # lift a run whose steps failed, and every step keeps its exit code and its log.
        if verdict:
            state, outcome = verdict
            if state in ("DEGRADED_MARKET_OUTPUT", "DEGRADED_OPTIONAL_SOURCE") and status in ("COMPLETE", "PARTIAL"):
                status = "PARTIAL"
                text = _market_text(outcome) if state == "DEGRADED_MARKET_OUTPUT" else _optional_text(outcome, steps)
            elif state == "CRITICAL":
                if status == "COMPLETE":
                    # No process failed, so the verdict is the only evidence that anything went wrong.
                    status, text = "PARTIAL", _severe_text(state, outcome)
                elif status == "PARTIAL":
                    # Preserve existing OK-pipeline step wording while exposing non-OK pipeline snapshots (e.g. PARTIAL).
                    pnote = _critical_pipeline_note(outcome)
                    if pnote:
                        text = f"{text}{'' if text.endswith('.') else '.'} {pnote}"
            elif state == "ERROR":
                detail = _severe_detail(state, outcome)
                if status == "COMPLETE":
                    status, text = "PARTIAL", _severe_text(state, outcome)
                elif detail and detail not in text:
                    # The launcher's own failure is never already in the step wording, so it is added to it: a crash
                    # must not lose the reason it recorded.
                    text = f"{text}{'' if text.endswith('.') else '.'} {detail}"
        out.append(A.CollectorRun(stamp=str(r.get("started_stamp_utc") or d.name), finished_at=r.get("finished_at_utc"),
                                  status=status, status_text=text, steps=steps, admission=r.get("admission"),
                                  production_eligible=r.get("production_eligible")))
    return out


def scheduled_task(name: str = TASK_NAME, ttl_s: float = 120.0) -> A.ScheduledTask:
    """Read-only ``schtasks /Query`` (cached). Never changes the task."""
    now = time.monotonic()
    with _cache_lock:
        hit = _task_cache.get(name)
        if hit and now - hit[0] < ttl_s:
            return hit[1]
    if sys.platform != "win32":
        res = A.ScheduledTask(available=False, name=name, note="Scheduled tasks are only read on Windows.")
    else:
        try:
            candidates = TASK_CANDIDATES if name == TASK_NAME else (name,)
            res = None
            for cand_name in candidates:
                p = subprocess.run(["schtasks", "/Query", "/TN", cand_name, "/V", "/FO", "CSV"], capture_output=True, text=True,
                                   timeout=10, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                rows = list(csv.DictReader(io.StringIO(p.stdout))) if p.returncode == 0 else []
                if rows:
                    r = rows[0]
                    res = A.ScheduledTask(available=True, name=cand_name, state=r.get("Status") or r.get("Scheduled Task State"),
                                          last_run=r.get("Last Run Time"), last_result=r.get("Last Result"),
                                          next_run=r.get("Next Run Time"),
                                          note=("Read from Windows Task Scheduler. A last result other than 0 means the last "
                                                "run did not finish cleanly. The PC must be awake (not asleep or off) when a "
                                                "run is due; closing this browser does not stop scheduled runs."))
                    break
            if res is None:
                res = A.ScheduledTask(available=False, name=name, note="The task was not found or could not be read.")
        except (OSError, subprocess.SubprocessError) as e:
            res = A.ScheduledTask(available=False, name=name, note=f"Could not query the task: {type(e).__name__}")
    with _cache_lock:
        _task_cache[name] = (now, res)
    return res


def calendar_health(as_of: date | None = None) -> A.CalendarHealth:
    from egxlab.staging.core import CAIRO, EgxCalendar

    day = as_of or datetime.now(CAIRO).date()
    try:
        calendar = EgxCalendar.load()
    except (OSError, ValueError, KeyError):
        return A.CalendarHealth(verification="UNAVAILABLE", coverage_state="UNAVAILABLE")
    if not calendar.covers(day):
        state = "OUTSIDE_COVERAGE"
    elif calendar.covered_to - day <= timedelta(days=45):
        state = "RENEW_SOON"
    else:
        state = "COVERED"
    return A.CalendarHealth(covered_from=calendar.covered_from, covered_to=calendar.covered_to,
                            verification=calendar.verification, coverage_state=state)


def system(svc: ReadService, report_id: str | None, collector_root: Path | None) -> A.Envelope[A.System]:
    from egxlab.ledger.writer import verify_chain
    from egxlab.research import memory as MEM

    ref = None
    counts = None
    blockers: list[A.Blocker] = []
    notes: list[A.Plain] = []
    with svc.store() as s:
        if report_id:
            r, ref = svc._report(s, report_id)
            b = r.body
            counts = counts_of(b)
            n_abst = sum(1 for c in b["cards"] if c.get("action") == "ABSTAIN")
            for tok, n in H.blocker_summary(b, plain.split_blockers):
                e = plain.explain_item(tok)
                blockers.append(A.Blocker(reason=A.Plain(category=e["category"], text=e["text"], raw=e.get("raw", tok)),
                                          securities=n, of_abstaining=n_abst, of_in_report=counts.in_report))
            notes = _plain([plain.report_flag_info(f) for f in b["coverage"].get("flags", [])])
        q = H.quarantine_rows(s)
        runs = _runs(s)
        ok, bad = verify_chain(s)
        try:
            mem_problems = len(MEM.verify(s))
        except Exception:  # noqa: BLE001 - shown as unknown rather than breaking the page
            mem_problems = -1
        ai = _ai(svc, s)
        allowed_vals = [o.value for o in svc.origins]
        if svc.mode == "real" and not any("NO_REAL_PRICE_DATA" in str(n.raw or "") for n in notes):
            try:
                placeholders = ",".join("?" for _ in allowed_vals)
                real_bar_cnt = int(
                    s.conn.execute(
                        f"SELECT COUNT(*) FROM price_bars WHERE origin IN ({placeholders})",
                        tuple(allowed_vals),
                    ).fetchone()[0]
                )
            except Exception as exc:  # noqa: BLE001 - a failed count is not an empty home
                real_bar_cnt = None
                notes.append(A.Plain(category="data", text="The stored price bars could not be counted.",
                                     raw=f"PRICE_BARS_NOT_COUNTED: {type(exc).__name__}"))
            if real_bar_cnt == 0:
                notes.append(A.Plain(
                    category="data",
                    text="No real price bars are stored yet in this home.",
                    raw="NO_REAL_PRICE_DATA",
                ))
    backups, age = _backups(svc.settings.backups_dir)
    if svc.mode != "real":
        collector_root = None                  # the real collector's runs never appear in a demo payload
    col_runs = collector_runs(collector_root)
    collector = A.Collector(
        configured=collector_root is not None, root_name=collector_root.name if collector_root else None, runs=col_runs,
        task=scheduled_task() if collector_root is not None else None,
        note=("The research collector runs on its own schedule, separately from this program. This page only reads its "
              "run records; it never starts, changes or repeats a collection. A completed run does not make data "
              "eligible for recommendations: admission is checked separately."))
    outage_summary = None
    if svc.mode == "real":
        try:
            outage_summary = source_outage_and_staleness_summary(svc, collector_root=collector_root)
        except Exception:  # noqa: BLE001
            outage_summary = None
    data = A.System(counts=counts, blockers=blockers, notes=notes, sources=H.source_rows(), quarantine_open=len(q),
                    quarantine=q[:50], runs=runs, ledger_chain_ok=ok, ledger_broken_at=bad, memory_problems=mem_problems,
                    backups=backups, latest_backup_age_days=age, ai=json.loads(json.dumps(ai, default=str)),
                    collector=collector, calendar=calendar_health(), outage_summary=outage_summary)
    return A.Envelope[A.System](meta=svc.meta("SYSTEM", ref), data=data)


def freshness(svc: ReadService, window: int | None) -> A.Envelope[A.Freshness]:
    """Price freshness per security over the last ``window`` sessions (cached per database state and window)."""
    from egxlab.ingest.coverage import coverage_report
    from egxlab.marketdata import sessions as market_sessions

    if window not in FRESHNESS_WINDOWS:
        raise ValueError("window must be 20, 60, 120, 250 or all")
    with svc.store() as s:
        key_row = s.conn.execute("SELECT COUNT(*), MAX(session), MAX(recorded_at) FROM price_bars").fetchone()
        key = (str(svc.settings.db_path), svc.mode, window, key_row[0], key_row[1], key_row[2])
        with _cache_lock:
            hit = _fresh_cache.get(key)
        if hit is not None:
            return A.Envelope[A.Freshness](meta=svc.meta("STORED_HISTORY"), data=hit)
        origins = sorted(svc.origins, key=lambda o: o.value)
        cal = market_sessions(s, origins=origins)
        if not cal:
            data = A.Freshness(window_sessions=window, start=None, end=None, rows=[],
                               note="No approved price bars are stored for this mode, so freshness cannot be measured.")
        else:
            start = H.window_start(cal, window)
            covs = coverage_report(s, start, cal[-1], origins=origins)
            rows = H.coverage_rows(covs, H.security_origins(s), cal[-1])
            data = A.Freshness(window_sessions=window, start=start, end=cal[-1],
                               rows=[A.FreshnessRow(security_id=r["Security"], ticker=r["Ticker"],
                                                    status="STALE" if r["Stale"] == "STALE" else "CURRENT",
                                                    last_bar=_date(r["Last bar"]),
                                                    coverage_pct=None if r["Coverage %"] is None else float(r["Coverage %"]),
                                                    missing=int(r["Missing"]), origin=r["Origin"]) for r in rows],
                               note=f"From {start} to {cal[-1]}; the latest session is the newest date with any stored price.")
    with _cache_lock:
        _fresh_cache[key] = data
        while len(_fresh_cache) > FRESHNESS_CACHE_MAX:          # oldest first: dicts keep insertion order
            _fresh_cache.pop(next(iter(_fresh_cache)))
    return A.Envelope[A.Freshness](meta=svc.meta("STORED_HISTORY"), data=data)


_QUOTA_BOT_MARKERS = (
    "429",
    "quota",
    "rate limit",
    "rate-limit",
    "too many requests",
    "403",
    "bot check",
    "bot-check",
    "captcha",
    "cloudflare",
)


def _is_quota_or_bot_text(text: str) -> bool:
    """Return True when an error or stderr message describes throttling, quota exhaustion, or a bot block."""
    low = text.lower()
    return any(marker in low for marker in _QUOTA_BOT_MARKERS)


def _classify_collector_steps(runs: list[A.CollectorRun]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Extract failing and throttled/bot-blocked steps from the newest collector run."""
    if not runs:
        return [], []
    outages: list[dict[str, Any]] = []
    blocked: list[dict[str, Any]] = []
    for step in runs[0].steps:
        if step.exit_code == 0 and not step.timed_out:
            continue
        note = (step.note or "").strip()
        if not step.timed_out and note and _is_quota_or_bot_text(note):
            blocked.append({
                "source": f"collector:{step.step}",
                "layer": "collector",
                "state": "BLOCKED",
                "code": "HTTP_429_OR_BOT_CHECK",
                "exit_code": step.exit_code,
                "timed_out": False,
                "reason": note,
            })
        else:
            outages.append({
                "source": f"collector:{step.step}",
                "layer": "collector",
                "state": "FAILED",
                "code": "TIMEOUT" if step.timed_out else f"EXIT_{step.exit_code}",
                "exit_code": step.exit_code,
                "timed_out": step.timed_out,
                "reason": note or f"step {step.step} exited with code {step.exit_code}",
            })
    return outages, blocked


def _classify_market_snapshot(
    svc: "ReadService",
    collector_root: "Path | None",
    market_home: "Path | None",
    now: "datetime | None",
) -> tuple[dict[str, Any], dict[str, Any] | None, list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], bool]:
    """Read served market status (or assess an unpublishable collector failure) cleanly without side effects."""
    from pathlib import Path
    from egxlab.api.market_view import MarketService, snapshot_data_status
    from egxlab.market.build import build as build_market

    ms = MarketService(svc, market_home).status().data
    m_data_status = (
        snapshot_data_status(
            available=True,
            built_at_utc=ms.built_at_utc,
            published_at_utc=ms.published_at_utc,
            outcome=ms.outcome,
            reason=ms.reason,
            now=now,
        )
        if now is not None and ms.available
        else dict(ms.data_status or {})
    )
    m_outcome = dict(ms.outcome) if isinstance(ms.outcome, dict) else None
    collection = list(ms.collection or [])
    signal_present = bool(ms.available)

    # When no servable snapshot exists (for example, after an unpublishable exit-5 failure), build purely in memory
    # from retained collector records so primary capture outages never look like an empty "MISSING" home.
    if not ms.available and collector_root is not None:
        croot = Path(collector_root)
        if (croot / "captures").is_dir() or (croot / "runs").is_dir():
            doc = build_market(croot, now=now)
            m_outcome = dict(doc.get("outcome") or {})
            collection = list(doc.get("collection") or [])
            signal_present = True
            if m_outcome.get("state") == "FAILED":
                m_data_status = {
                    **m_data_status,
                    "state": "FAILED",
                    "reasons": list(m_outcome.get("reasons") or []),
                }

    outages: list[dict[str, Any]] = []
    blocked: list[dict[str, Any]] = []
    stale: list[dict[str, Any]] = []
    retired = {str(x) for x in ((m_outcome or {}).get("retired_components") or []) if x}
    for comp in collection:
        c = comp.model_dump() if hasattr(comp, "model_dump") else dict(comp)
        cid = str(c.get("component") or "unknown")
        if cid in retired:
            continue
        cstate = str(c.get("state") or "UNKNOWN")
        errors = [e for e in (c.get("errors") or []) if isinstance(e, dict)]
        codes = {str(e.get("code") or "") for e in errors}
        reasons_text = "; ".join(str(e.get("text")) for e in errors if e.get("text")) or f"{cid} is {cstate}"
        is_blocked = (
            cstate == "BLOCKED"
            or bool(codes & {"SOURCE_BOT_CHECK", "INSTRUMENT_TYPE_MISMATCH", "SOURCE_REFUSED"})
            or _is_quota_or_bot_text(reasons_text)
        )
        if is_blocked:
            blocked.append({
                "source": cid,
                "layer": "market",
                "state": cstate,
                "code": ", ".join(sorted(c for c in codes if c)) or cstate,
                "reason": reasons_text,
            })
        elif cstate == "FAILED" or bool(codes & {"SNAPSHOT_ABORTED", "FAILED", "TIMEOUT"}):
            outages.append({
                "source": cid,
                "layer": "market",
                "state": cstate,
                "code": ", ".join(sorted(c for c in codes if c)) or cstate,
                "reason": reasons_text,
            })

    if m_data_status.get("state") == "STALE":
        stale.append({
            "source": "market_snapshot",
            "layer": "market",
            "state": "STALE",
            "age_days": m_data_status.get("age_days"),
            "as_of_utc": m_data_status.get("as_of_utc"),
            "reason": "; ".join(str(r) for r in (m_data_status.get("reasons") or [])) or "market snapshot is stale",
        })
    return m_data_status, m_outcome, outages, blocked, stale, signal_present


def _classify_report_impact(
    svc: "ReadService",
    latest_run: A.RunRow | None,
) -> tuple[dict[str, Any] | None, list[dict[str, Any]], list[dict[str, Any]]]:
    """Inspect the latest visible DailyReport/RunRow for flags, stage errors, and withheld valuations."""
    run_detail: dict[str, Any] = {}
    with svc.store() as s:
        vis, _ = svc._visible(s)
        if latest_run is not None:
            row = s.conn.execute("SELECT detail FROM runs WHERE run_id = ?", (latest_run.run_id,)).fetchone()
            if row and row["detail"]:
                try:
                    parsed = json.loads(row["detail"])
                    if isinstance(parsed, dict):
                        run_detail = parsed
                except ValueError:
                    run_detail = {}
    vis = sorted(vis, key=lambda r: (r.as_of_session, r.issued_at), reverse=True)
    outages: list[dict[str, Any]] = []
    stale: list[dict[str, Any]] = []
    if vis:
        rep = vis[0]
        body = rep.body if isinstance(rep.body, dict) else {}
        cov = body.get("coverage") if isinstance(body.get("coverage"), dict) else {}
        book = body.get("book") if isinstance(body.get("book"), dict) else {}
        run_match = latest_run if latest_run and latest_run.run_id == rep.run_id else None
        raw_flags = cov.get("flags") or (run_detail.get("flags") if run_match else None) or []
        raw_errs = cov.get("stage_errors") or (run_detail.get("stage_errors") if run_match else None) or []
        flags = [str(f) for f in raw_flags] if isinstance(raw_flags, list) else []
        stage_errors = [str(e) for e in raw_errs] if isinstance(raw_errs, list) else []
        val_unavail = list(book.get("valuation_unavailable") or [])
        rep_status = (
            run_match.status
            if run_match is not None
            else ("PARTIAL" if (stage_errors or val_unavail) else "COMPLETE")
        )
        as_of_str = rep.as_of_session.isoformat() if hasattr(rep.as_of_session, "isoformat") else str(rep.as_of_session)
        report_id: str | None = rep.report_id
        holdings_value = book.get("holdings_value")
    elif latest_run is not None:
        raw_flags = run_detail.get("flags")
        raw_errs = run_detail.get("stage_errors")
        flags = [str(f) for f in raw_flags] if isinstance(raw_flags, list) else []
        stage_errors = [str(e) for e in raw_errs] if isinstance(raw_errs, list) else (
            [latest_run.status_text] if latest_run.stage_errors > 0 or latest_run.status == "FAILED" else []
        )
        val_unavail = (
            [str(v) for v in run_detail["valuation_unavailable"]]
            if isinstance(run_detail.get("valuation_unavailable"), list)
            else []
        )
        rep_status = latest_run.status
        as_of_str = str(latest_run.as_of)
        report_id = None
        holdings_value = None
    else:
        return None, [], []

    stale_flag = next((str(f) for f in flags if "MARKET_DATA_STALE" in str(f)), None)
    if stale_flag is not None:
        stale.append({
            "source": f"report:{as_of_str}",
            "layer": "report",
            "state": "STALE",
            "reason": stale_flag,
        })
    if stage_errors:
        outages.append({
            "source": "report:stage_errors",
            "layer": "report",
            "state": "FAILED",
            "code": "STAGE_FAILED",
            "reason": "; ".join(str(e) for e in stage_errors),
        })
    impact = {
        "report_id": report_id,
        "as_of_session": as_of_str,
        "status": rep_status,
        "flags": flags,
        "stage_errors": stage_errors,
        "valuation_unavailable": val_unavail,
        "holdings_value": holdings_value,
        "proposal_withheld": any("PROPOSAL_WITHHELD" in str(f) for f in flags),
        "stale_flagged": stale_flag is not None,
    }
    return impact, outages, stale


def source_outage_and_staleness_summary(
    svc: "ReadService",
    *,
    collector_root: "Path | None" = None,
    market_home: "Path | None" = None,
    staging_home: "Path | None" = None,
    now: "datetime | None" = None,
) -> "dict[str, Any]":
    """Read-only integrated summary of collector outages, quotas/bot-blocks, stale data, and daily-report impact."""
    from egxlab.api.service import NotFound
    from egxlab.api.staging_view import StagingService
    from egxlab.staging.core import EgxCalendar

    cal = EgxCalendar.load()
    calendar_verification = cal.verification
    calendar_verified = calendar_verification == "VERIFIED"

    runs = collector_runs(collector_root, limit=6)
    traces = trace_collector_runs(collector_root, market_home=market_home, limit=6)
    col_outages, col_blocked = _classify_collector_steps(runs)
    m_status, m_outcome, mkt_outages, mkt_blocked, mkt_stale, mkt_signal = _classify_market_snapshot(
        svc, collector_root, market_home, now
    )

    outage_sources = [*col_outages, *mkt_outages]
    quota_or_bot_blocked = [*col_blocked, *mkt_blocked]
    stale_sources = [*mkt_stale]

    db_available = svc.settings.db_path.is_file()
    report_impact: dict[str, Any] | None = None
    if db_available:
        sys_data = system(svc, None, collector_root).data
        fresh_data = freshness(svc, None).data
        for row in fresh_data.rows:
            if row.status == "STALE":
                stale_sources.append({
                    "source": f"bars:{row.ticker or row.security_id}",
                    "layer": "database",
                    "state": row.status,
                    "security_id": row.security_id,
                    "ticker": row.ticker,
                    "last_bar": str(row.last_bar) if row.last_bar else None,
                    "coverage_pct": row.coverage_pct,
                    "missing": row.missing,
                    "origin": row.origin,
                })
        latest_run = sys_data.runs[0] if sys_data.runs else None
        report_impact, rep_outages, rep_stale = _classify_report_impact(svc, latest_run)
        outage_sources.extend(rep_outages)
        stale_sources.extend(rep_stale)

    staging_summary: dict[str, Any] | None = None
    if staging_home is not None and svc.mode == "real":
        try:
            sg = StagingService(svc, staging_home, collector_root=collector_root).summary().data
            staging_summary = {
                "home_name": sg.home_name,
                "series": sg.series,
                "rejected": sg.rejected,
                "first_session": sg.first_session,
                "last_session": sg.last_session,
                "decision": sg.decision,
                "warnings": list(sg.warnings),
                "unresolved": sg.unresolved,
            }
        except NotFound:
            staging_summary = None

    has_signal = db_available or bool(runs) or mkt_signal or staging_summary is not None
    if not has_signal:
        overall_state = "MISSING"
    elif outage_sources or (m_outcome and m_outcome.get("state") == "FAILED") or m_status.get("state") == "FAILED":
        overall_state = "OUTAGE"
    elif stale_sources:
        overall_state = "STALE"
    elif quota_or_bot_blocked or m_status.get("state") == "PARTIAL" or (
        report_impact is not None and report_impact.get("status") == "PARTIAL"
    ):
        overall_state = "PARTIAL"
    else:
        overall_state = "OK"

    return {
        "overall_state": overall_state,
        "calendar_verified": calendar_verified,
        "calendar_verification": calendar_verification,
        "outage_sources": outage_sources,
        "quota_or_bot_blocked": quota_or_bot_blocked,
        "stale_sources": stale_sources,
        "market_data_status": m_status,
        "market_outcome": m_outcome,
        "staging_summary": staging_summary,
        "report_impact": report_impact,
        "latest_collector_run_trace": traces[0] if traces else None,
        "recent_collector_run_traces": traces,
    }


def _critical_pipeline_note(outcome: Any) -> str | None:
    if not isinstance(outcome, dict):
        return None
    mp = outcome.get("market_pipeline")
    if not isinstance(mp, dict):
        return None
    raw_state = mp.get("state")
    if not isinstance(raw_state, str) or not raw_state.strip():
        return None
    pstate = raw_state.strip()
    if pstate.upper() == "OK":
        return None
    pub = mp.get("published")
    if pub is True:
        return f"The market pipeline reported {pstate} and published the snapshot."
    if pub is False:
        return f"The market pipeline reported {pstate} and did not publish a snapshot."
    return f"The market pipeline reported {pstate} and its publication state is not recorded."


def _read_run_json(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        return data if isinstance(data, dict) else None
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return None


def _resolve_run_log(run_dir: Path, recorded: Any, fallback_name: str) -> Path | None:
    candidates: list[Path] = []
    if isinstance(recorded, str) and recorded.strip():
        raw = Path(recorded.strip())
        candidates.append(raw)
        candidates.append(run_dir / raw.name)
    candidates.append(run_dir / fallback_name)
    for c in candidates:
        try:
            if c.is_file():
                return c
        except OSError:
            continue
    return None


def _read_text_tail(path: Path | None, *, limit: int = 400) -> str:
    if path is None:
        return ""
    try:
        text = path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""
    return text[-limit:] if len(text) > limit else text


def _parse_iso_dt(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    raw = value.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _parse_compact_stamp(stamp: str) -> datetime | None:
    s = (stamp or "").strip()
    if len(s) < 15 or s[8] != "T":
        return None
    try:
        return datetime.strptime(s[:15], "%Y%m%dT%H%M%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _load_capture_failures(
    collector_root: Path,
    filename: str,
    *,
    snapshot_errors_only: bool = False,
) -> list[tuple[datetime | None, dict[str, Any]]]:
    caps_dir = collector_root / "captures"
    if not caps_dir.is_dir():
        return []
    out: list[tuple[datetime | None, dict[str, Any]]] = []
    for cap in sorted(caps_dir.iterdir()):
        meta_path = cap / filename
        if not cap.is_dir() or not meta_path.is_file():
            continue
        rec = _read_run_json(meta_path)
        if rec is None:
            if snapshot_errors_only:
                continue
            out.append((
                _parse_compact_stamp(cap.name),
                {
                    "capture": cap.name,
                    "attempt_id": None,
                    "task_id": None,
                    "started_at_utc": None,
                    "finished_at_utc": None,
                    "error": f"{filename} cannot be read",
                    "request_errors": [],
                    "source_urls": [],
                },
            ))
            continue
        error_text = rec.get("error") if isinstance(rec.get("error"), str) else ""
        if snapshot_errors_only:
            if rec.get("kind") != "snapshot" or not error_text.strip():
                continue
        reqs = [r for r in (rec.get("requests") or []) if isinstance(r, dict)]
        req_errors = list(dict.fromkeys(
            str(r.get("error")).strip()
            for r in reqs
            if isinstance(r.get("error"), str) and r.get("error").strip()
        ))
        source_urls = list(dict.fromkeys(
            str(u).strip()
            for r in reqs
            for u in [r.get("source_url") or r.get("final_url") or r.get("url")]
            if isinstance(u, str) and u.strip()
        ))
        started_raw = rec.get("started_at_utc") or rec.get("fetched_at_utc")
        if not started_raw and reqs:
            started_raw = reqs[0].get("started_at_utc") or reqs[0].get("fetched_at_utc")
        cap_dt = _parse_iso_dt(started_raw) or _parse_compact_stamp(cap.name)
        out.append((
            cap_dt,
            {
                "capture": cap.name,
                "attempt_id": rec.get("attempt_id"),
                "task_id": rec.get("task_id"),
                "started_at_utc": started_raw,
                "finished_at_utc": rec.get("finished_at_utc"),
                "error": rec.get("error"),
                "request_errors": req_errors,
                "source_urls": source_urls,
            },
        ))
    return out


def _load_interrupted_captures(collector_root: Path) -> list[tuple[datetime | None, dict[str, Any]]]:
    return _load_capture_failures(collector_root, "interruption.json")


def _load_failed_snapshot_captures(collector_root: Path) -> list[tuple[datetime | None, dict[str, Any]]]:
    return _load_capture_failures(collector_root, "provenance.json", snapshot_errors_only=True)


def _matching_interrupted_captures(
    interrupted_caps: list[tuple[datetime | None, dict[str, Any]]],
    run_start: datetime | None,
    run_end: datetime | None,
    *,
    has_failed_steps: bool,
) -> list[dict[str, Any]]:
    if not interrupted_caps or run_start is None:
        return []
    start_floor = run_start.replace(microsecond=0)
    end_ceil = (run_end + timedelta(seconds=1)) if run_end is not None else None
    matched: list[dict[str, Any]] = []
    for cap_dt, info in interrupted_caps:
        if cap_dt is None:
            continue
        if cap_dt < start_floor:
            continue
        if end_ceil is not None:
            if cap_dt <= end_ceil:
                matched.append(info)
        elif has_failed_steps and cap_dt.date() == run_start.date():
            matched.append(info)
    return matched


def trace_collector_runs(
    collector_root: Path | None,
    *,
    market_home: Path | None = None,
    limit: int = 6,
) -> list[dict[str, Any]]:
    """Trace recent scheduled collector runs from run.json -> failed step stderr -> market-pipeline snapshot."""
    if not collector_root:
        return []
    root = Path(collector_root)
    runs_dir = root / "runs"
    if not runs_dir.is_dir():
        return []
    interrupted_caps = _load_interrupted_captures(root)
    failed_snapshot_caps = _load_failed_snapshot_captures(root)
    dirs = sorted((p for p in runs_dir.iterdir() if p.is_dir()), key=lambda p: p.name, reverse=True)[:max(1, limit)]
    traces: list[dict[str, Any]] = []
    m_home = Path(market_home) if market_home is not None else None
    for d in dirs:
        rec = _read_run_json(d / "run.json")
        if rec is None:
            traces.append({
                "stamp": d.name,
                "finished_at_utc": None,
                "readable": False,
                "outcome_state": None,
                "outcome_exit_code": None,
                "failed_steps": [],
                "interrupted_captures": [],
                "failed_snapshot_captures": [],
                "snapshot_capture_error_note": None,
                "reasons": [],
                "market_pipeline": None,
                "admission": None,
                "production_eligible": None,
            })
            continue
        outcome = rec.get("outcome") if isinstance(rec.get("outcome"), dict) else {}
        raw_steps = rec.get("steps") if isinstance(rec.get("steps"), list) else []
        failed_steps: list[dict[str, Any]] = []
        mp_step: dict[str, Any] | None = None
        for step in raw_steps:
            if not isinstance(step, dict):
                continue
            name = str(step.get("step") or "")
            if name == "market-pipeline":
                mp_step = step
            code = step.get("exit_code")
            timed_out = bool(step.get("timed_out"))
            if (code is not None and code != 0) or timed_out:
                stderr_p = _resolve_run_log(d, step.get("stderr"), f"{name}.stderr.txt")
                failed_steps.append({
                    "step": name,
                    "exit_code": code,
                    "timed_out": timed_out,
                    "optional": bool(step.get("optional")),
                    "stderr_tail": _read_text_tail(stderr_p),
                })
        mp_verdict = outcome.get("market_pipeline") if isinstance(outcome.get("market_pipeline"), dict) else None
        mp_stdout_p = _resolve_run_log(
            d,
            mp_step.get("stdout") if isinstance(mp_step, dict) else None,
            "market-pipeline.stdout.txt",
        )
        mp_stdout = _read_run_json(mp_stdout_p) if mp_stdout_p is not None else None
        mp_trace: dict[str, Any] | None = None
        if mp_verdict is not None or mp_stdout is not None:
            mp_out = mp_stdout.get("outcome") if isinstance(mp_stdout, dict) and isinstance(mp_stdout.get("outcome"), dict) else {}
            snap_file = mp_stdout.get("snapshot_file") if isinstance(mp_stdout, dict) else None
            snap_exists = False
            if isinstance(snap_file, str) and snap_file.strip():
                sp = Path(snap_file.strip())
                snap_exists = sp.is_file() or (m_home is not None and (m_home / sp.name).is_file())
            substeps = []
            if isinstance(mp_stdout, dict) and isinstance(mp_stdout.get("steps"), list):
                for sub in mp_stdout["steps"]:
                    if isinstance(sub, dict):
                        substeps.append({
                            "step": sub.get("step"),
                            "exit_code": sub.get("exit_code"),
                            "timed_out": bool(sub.get("timed_out")),
                        })
            mp_trace = {
                "verdict_state": (mp_verdict or {}).get("state") or mp_out.get("state"),
                "published": (mp_verdict or {}).get("published") if (mp_verdict or {}).get("published") is not None else mp_out.get("published"),
                "snapshot_file": snap_file,
                "snapshot_exists": snap_exists,
                "mubasher_capture": mp_stdout.get("mubasher_capture") if isinstance(mp_stdout, dict) else None,
                "mubasher_capture_note": mp_stdout.get("mubasher_capture_note") if isinstance(mp_stdout, dict) else None,
                "substeps": substeps,
            }
        run_stamp = str(rec.get("started_stamp_utc") or d.name)
        run_start = _parse_iso_dt(rec.get("started_at_utc")) or _parse_compact_stamp(run_stamp)
        run_end = _parse_iso_dt(rec.get("finished_at_utc"))
        matched_intr = _matching_interrupted_captures(
            interrupted_caps,
            run_start,
            run_end,
            has_failed_steps=bool(failed_steps),
        )
        matched_failed_snaps = _matching_interrupted_captures(
            failed_snapshot_caps,
            run_start,
            run_end,
            has_failed_steps=True,
        )
        snapshot_capture_error_note: str | None = None
        if matched_failed_snaps:
            first_err = str(matched_failed_snaps[0].get("error") or "snapshot capture failed").strip()
            snapshot_capture_error_note = f"{len(matched_failed_snaps)} snapshot capture(s) failed ({first_err})"
            if any(
                isinstance(step, dict) and step.get("step") == "egx-market-observation" and step.get("exit_code") == 0
                for step in raw_steps
            ):
                snapshot_capture_error_note += "; egx-market-observation exited 0 despite failed snapshot capture"
        traces.append({
            "stamp": run_stamp,
            "finished_at_utc": rec.get("finished_at_utc"),
            "readable": True,
            "outcome_state": outcome.get("state"),
            "outcome_exit_code": outcome.get("exit_code"),
            "failed_steps": failed_steps,
            "interrupted_captures": matched_intr,
            "failed_snapshot_captures": matched_failed_snaps,
            "snapshot_capture_error_note": snapshot_capture_error_note,
            "reasons": list(outcome.get("reasons") or []) if isinstance(outcome.get("reasons"), list) else [],
            "market_pipeline": mp_trace,
            "admission": rec.get("admission"),
            "production_eligible": rec.get("production_eligible"),
        })
    return traces


__all__ = [
    "research",
    "system",
    "freshness",
    "collector_runs",
    "scheduled_task",
    "source_outage_and_staleness_summary",
    "trace_collector_runs",
    "TASK_NAME",
]
