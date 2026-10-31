"""Research and Data & system read models for the local API.

Everything here is read-only: the store through a read-only handle, the owner's collector through its ``run.json`` records
(read, never written), and the Windows scheduled task through a read-only ``schtasks /Query``. A run counts as complete
only when every recorded step exited 0; a report file existing proves nothing about the steps that produced it."""
from __future__ import annotations

import csv
import io
import json
import subprocess
import sys
import threading
import time
from datetime import date
from pathlib import Path
from typing import Any

from egxlab import contracts as C
from egxlab.api import contracts as A
from egxlab.api.service import ReadService, _date, _plain, counts_of
from egxlab.ui import helpers as H
from egxlab.ui import plain

TASK_NAME = "EGX-Research-Collector-v1"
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
    return {"provider": ai.provider, "model": ai.model, "enabled": ai.provider not in ("none",),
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
                # With a failing step already visible, the step wording is the more specific one and stays.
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
            p = subprocess.run(["schtasks", "/Query", "/TN", name, "/V", "/FO", "CSV"], capture_output=True, text=True,
                               timeout=10, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            rows = list(csv.DictReader(io.StringIO(p.stdout))) if p.returncode == 0 else []
            if not rows:
                res = A.ScheduledTask(available=False, name=name, note="The task was not found or could not be read.")
            else:
                r = rows[0]
                res = A.ScheduledTask(available=True, name=name, state=r.get("Status") or r.get("Scheduled Task State"),
                                      last_run=r.get("Last Run Time"), last_result=r.get("Last Result"),
                                      next_run=r.get("Next Run Time"),
                                      note=("Read from Windows Task Scheduler. A last result other than 0 means the last "
                                            "run did not finish cleanly. The PC must be awake (not asleep or off) when a "
                                            "run is due; closing this browser does not stop scheduled runs."))
        except (OSError, subprocess.SubprocessError) as e:
            res = A.ScheduledTask(available=False, name=name, note=f"Could not query the task: {type(e).__name__}")
    with _cache_lock:
        _task_cache[name] = (now, res)
    return res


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
    data = A.System(counts=counts, blockers=blockers, notes=notes, sources=H.source_rows(), quarantine_open=len(q),
                    quarantine=q[:50], runs=runs, ledger_chain_ok=ok, ledger_broken_at=bad, memory_problems=mem_problems,
                    backups=backups, latest_backup_age_days=age, ai=json.loads(json.dumps(ai, default=str)),
                    collector=collector)
    return A.Envelope[A.System](meta=svc.meta("SYSTEM", ref), data=data)


def freshness(svc: ReadService, window: int | None) -> A.Envelope[A.Freshness]:
    """Price freshness per security over the last ``window`` sessions (cached per database state and window)."""
    from egxlab.ingest.coverage import coverage_report
    from egxlab.marketdata import sessions as market_sessions

    if window not in FRESHNESS_WINDOWS:
        raise ValueError("window must be 20, 60, 120, 250 or all")
    with svc.store() as s:
        key_row = s.conn.execute("SELECT COUNT(*), MAX(session) FROM price_bars").fetchone()
        key = (str(svc.settings.db_path), svc.mode, window, key_row[0], key_row[1])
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


__all__ = ["research", "system", "freshness", "collector_runs", "scheduled_task", "TASK_NAME"]
