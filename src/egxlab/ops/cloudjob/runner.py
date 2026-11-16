"""Execute the plan and report one verdict.

The rules the runner keeps, all of them inherited from ``Run-Collection.ps1`` and none of them softened:

* Every step's real exit code is kept, in its own log, in the run record and in the outcome's failed list.
* A timeout is exit 124, not "finished".
* An unreadable child exit code refuses success instead of assuming it.
* A nonzero code is never converted to success: an optional-source failure stops being *critical*, it does not stop
  being a failure, and a PARTIAL build stops being invisible, it does not stop being PARTIAL.
* A launcher that cannot report its outcome at all is ERROR (4), and it says so in its own record.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from egxlab.ops.cloudjob import (ADMISSION, CRITICAL, DEGRADED_MARKET_OUTPUT, DEGRADED_OPTIONAL_SOURCE, ERROR,
                                 EXIT_CODES, HEALTHY, NOTE, PIPELINE_FATAL_STATES, VERSION)
from egxlab.ops.cloudjob.plan import RunConfig, Step

TIMEOUT_EXIT = 124

#: The market build's own summary lines, parsed the way the Windows launcher parses them.
SNAPSHOT_LINE = re.compile(r"(?m)^Market snapshot .* -> (.+?)\s*$")
OUTCOME_LINE = re.compile(r"(?m)^\s+outcome: (\w+) \(exit (\d+)\); (published|NOT published)")
OUTCOME_OBJECT = re.compile(r'"outcome"\s*:\s*\{[^{}]*\}')
#: One compact machine-readable line printed by `market build` beside its human summary. It carries the component
#: states the pilot gate needs; reading them from prose labels would be a guess that could pass for the wrong reason.
OUTCOME_JSON_LINE = re.compile(r"(?m)^\s*outcome-json:\s*(\{.*\})\s*$")


def _stamp() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class StepResult:
    step: str
    exit_code: int
    timed_out: bool
    stdout: str
    stderr: str
    optional: bool
    started_at_utc: str
    finished_at_utc: str
    duration_seconds: float

    def as_dict(self) -> dict:
        return {"step": self.step, "exit_code": self.exit_code, "timed_out": self.timed_out,
                "stdout": self.stdout, "stderr": self.stderr, "optional": self.optional,
                "started_at_utc": self.started_at_utc, "finished_at_utc": self.finished_at_utc,
                "duration_seconds": round(self.duration_seconds, 3)}


@dataclass
class PipelineVerdict:
    state: str
    exit_code: int
    published: bool
    snapshot_file: str | None
    source: str
    publishable: bool | None = None
    component_states: dict = field(default_factory=dict)
    required_components: list = field(default_factory=list)
    failed_components: list = field(default_factory=list)
    unavailable_components: list = field(default_factory=list)
    degraded_components: list = field(default_factory=list)
    reasons: list = field(default_factory=list)

    def as_dict(self) -> dict:
        return {"state": self.state, "exit_code": self.exit_code, "published": self.published,
                "snapshot_file": self.snapshot_file, "source": self.source,
                "publishable": self.publishable, "component_states": self.component_states,
                "required_components": self.required_components, "failed_components": self.failed_components,
                "unavailable_components": self.unavailable_components,
                "degraded_components": self.degraded_components, "reasons": self.reasons}


def _tail(text: str, limit: int = 2000) -> str:
    text = (text or "").strip()
    return text if len(text) <= limit else "…" + text[-limit:]


def run_step(step: Step, config: RunConfig, run_dir: Path) -> StepResult:
    """Run one step, keeping its stdout, stderr and exit code as evidence.

    The child's working directory is the folder that holds its script for a collector step (``collect.py`` imports
    ``inspect_data`` from beside itself) and the repository root for the market build (so ``python -m egxlab.cli``
    resolves the same package the run records).
    """
    workdir = Path(config.app_root) if step.kind == "market" else Path(config.collector_dir)
    script = Path(config.collector_dir) / step.argv[0] if step.kind == "collector" else None
    argv = [config.python, "-X", "utf8", str(script), *step.argv[1:]] if script else list(step.argv)
    stdout_path = run_dir / f"{step.name}.stdout.txt"
    stderr_path = run_dir / f"{step.name}.stderr.txt"
    started = _stamp()
    began = datetime.now(timezone.utc)
    timed_out = False
    code: int | None = None
    with stdout_path.open("wb") as out, stderr_path.open("wb") as err:
        try:
            completed = subprocess.run(argv, cwd=str(workdir), stdout=out, stderr=err,
                                       timeout=step.timeout_seconds, check=False)
            code = completed.returncode
        except subprocess.TimeoutExpired:
            timed_out = True
            code = TIMEOUT_EXIT
        except OSError as exc:                       # the interpreter or the script is missing: not a step result
            err.write(f"\nlauncher could not start the step: {type(exc).__name__}: {exc}\n".encode())
            code = None
    finished = _stamp()
    if code is None:                                  # refuse to report success for an exit code we never saw
        detail = ""
        try:
            detail = _tail(stderr_path.read_text(encoding="utf-8", errors="replace"), 400)
        except OSError:
            pass
        raise RuntimeError(f"step {step.name} did not produce an exit code ({detail or 'no stderr'})")
    return StepResult(step=step.name, exit_code=code, timed_out=timed_out,
                      stdout=str(stdout_path), stderr=str(stderr_path), optional=step.optional,
                      started_at_utc=started, finished_at_utc=finished,
                      duration_seconds=(datetime.now(timezone.utc) - began).total_seconds())


def _verdict_from_outcome(outcome: dict, text: str, source: str) -> PipelineVerdict:
    """Build one verdict from the build's own outcome object, keeping its component-level facts."""
    snapshot = SNAPSHOT_LINE.search(text)
    published = outcome.get("published")
    if published is None:
        published = outcome.get("publishable")
    return PipelineVerdict(
        state=str(outcome.get("state") or "UNKNOWN"), exit_code=int(outcome.get("exit_code") or 0),
        published=bool(published), snapshot_file=snapshot.group(1) if snapshot else None, source=source,
        publishable=(None if outcome.get("publishable") is None else bool(outcome["publishable"])),
        component_states=dict(outcome.get("component_states") or {}),
        required_components=list(outcome.get("required") or []),
        failed_components=list(outcome.get("failed_components") or []),
        unavailable_components=list(outcome.get("unavailable_components") or []),
        degraded_components=list(outcome.get("degraded_components") or []),
        reasons=list(outcome.get("reasons") or []),
    )


def read_pipeline_verdict(result: StepResult) -> tuple[PipelineVerdict | None, bool]:
    """The market build's verdict, and whether a zero exit left no readable verdict at all.

    The compact ``outcome-json:`` line is preferred because it carries component states. The older readings — a whole
    printed document, a tail beginning at ``{`` and an isolated outcome object — remain as fallbacks. A stray line must
    not turn "no verdict" into "healthy"; when none parses the verdict is unknown, which is a degraded market half.
    """
    text = ""
    path = Path(result.stdout)
    if path.is_file():
        text = path.read_text(encoding="utf-8", errors="replace")
    machine = OUTCOME_JSON_LINE.search(text)
    if machine:
        try:
            outcome = json.loads(machine.group(1))
        except ValueError:
            outcome = None
        if isinstance(outcome, dict) and outcome.get("state"):
            return _verdict_from_outcome(outcome, text, "outcome-json line"), False

    sources = [text]
    opens = [m.start() for m in re.finditer(r"(?m)^\{", text)]
    if opens:
        start = opens[-1]
        closes = [m.start() for m in re.finditer(r"(?m)^\}", text)]
        if closes and closes[-1] > start:
            sources.append(text[start:closes[-1] + 1])
        else:
            sources.append(text[start:])
    match = OUTCOME_OBJECT.search(text)
    if match:
        sources.append("{" + match.group(0) + "}")
    for source in sources:
        if not source:
            continue
        try:
            record = json.loads(source)
        except ValueError:
            continue
        outcome = record.get("outcome") if isinstance(record, dict) else None
        if isinstance(outcome, dict) and outcome.get("state"):
            return _verdict_from_outcome(outcome, text, "printed run record"), False
    # The summary lines are the normal fallback: the build prints them, not a JSON record.
    line = OUTCOME_LINE.search(text)
    if line:
        snapshot = SNAPSHOT_LINE.search(text)
        return (PipelineVerdict(state=line.group(1), exit_code=int(line.group(2)),
                                published=line.group(3) == "published",
                                snapshot_file=snapshot.group(1) if snapshot else None,
                                source="summary lines"), False)
    return None, result.exit_code == 0


def judge(results: list[StepResult], pipeline: PipelineVerdict | None, pipeline_unreadable: bool) -> dict:
    """The run's outcome, computed exactly as the Windows launcher computes it."""
    failed = [r for r in results if r.exit_code != 0]
    critical = [r for r in failed if not r.optional]
    optional_failed = [r for r in failed if r.optional]
    pipeline_critical = pipeline is not None and pipeline.state in PIPELINE_FATAL_STATES
    pipeline_partial = pipeline is not None and pipeline.state == "PARTIAL"

    reasons: list[str] = []
    degradations: list[dict] = []
    for result in critical:
        reasons.append(f"required step {result.step} exited {result.exit_code}")
    if pipeline_critical:
        reasons.append(f"the market pipeline reported {pipeline.state}")
    for result in optional_failed:
        degradations.append({"kind": "optional_source_failed", "step": result.step, "exit_code": result.exit_code,
                             "timed_out": result.timed_out,
                             "detail": "an optional source failed; its log, its step record and the snapshot "
                                       "component are unchanged"})
        reasons.append(f"optional step {result.step} exited {result.exit_code}")
    if pipeline_partial:
        degradations.append({"kind": "market_partial", "step": "market-pipeline", "exit_code": pipeline.exit_code,
                             "timed_out": False,
                             "detail": f"the build reported PARTIAL and published={str(pipeline.published).lower()}"})
        reasons.append(f"the market pipeline published a PARTIAL snapshot (its own exit code {pipeline.exit_code})")
    if pipeline_unreadable:
        step = next((r for r in results if r.step == "market-pipeline"), None)
        degradations.append({"kind": "market_verdict_unreadable", "step": "market-pipeline",
                             "exit_code": step.exit_code if step else 0, "timed_out": bool(step and step.timed_out),
                             "detail": "the pipeline exited 0 but left no readable verdict, so the market half is "
                                       "unverified"})
        reasons.append("the market pipeline exited 0 but its verdict could not be read")

    if critical or pipeline_critical:
        state = CRITICAL
    elif pipeline_partial or pipeline_unreadable:
        state = DEGRADED_MARKET_OUTPUT
    elif optional_failed:
        state = DEGRADED_OPTIONAL_SOURCE
    else:
        state = HEALTHY
    return {"state": state, "exit_code": EXIT_CODES[state],
            "failed_steps": [r.step for r in failed],
            "optional_failed_steps": [r.step for r in optional_failed],
            "optional_steps": [r.step for r in results if r.optional],
            "market_pipeline": pipeline.as_dict() if pipeline else None,
            "degradations": degradations, "reasons": reasons, "error": None}


def run_plan(steps: list[Step], config: RunConfig, run_dir: Path, *, run_id: str, now: str | None = None) -> dict:
    """Run every step in order and return the run record. Never raises for a step's own failure."""
    run_dir = Path(run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    started = now or _stamp()
    results: list[StepResult] = []
    refusals: list[dict] = []
    for step in steps:
        result = run_step(step, config, run_dir)
        results.append(result)
        # A 401/403/429 means the source refused this run. The collector already stops its own batch and records a 24 h
        # cooldown; the launcher keeps going, because the remaining steps are different sources and different work.
        # What it must not do is stay silent about it, so the refusal is recorded next to the step's own log.
        if step.kind == "collector":
            for status in _source_refusals(Path(result.stdout)):
                refusals.append({"step": step.name, "http_status": status})
    pipeline, unreadable = (None, False)
    market_result = next((r for r in results if r.step == "market-pipeline"), None)
    if market_result is not None:
        pipeline, unreadable = read_pipeline_verdict(market_result)
    outcome = judge(results, pipeline, unreadable)
    record = {
        "run_id": run_id, "started_stamp_utc": started, "finished_at_utc": _stamp(),
        "collector_version_expected": VERSION, "steps": [r.as_dict() for r in results], "outcome": outcome,
        "collector_root": str(config.collector_root), "market_home": str(config.market_home),
        "snapshot_file": pipeline.snapshot_file if pipeline else None,
        "source_refusals": refusals,
        "limits": {"batch_size": config.batch_size, "interval": config.interval,
                   "daily_call_cap": config.daily_call_cap, "snapshot_phase": config.snapshot_phase,
                   "refresh_symbols": list(config.refresh_symbols)},
        "admission": ADMISSION, "production_eligible": False, "note": NOTE,
    }
    write_json(run_dir / "run.json", record)
    return record


def _source_refusals(stdout_path: Path) -> list[int]:
    """Which refusals (401/403/429) this step's own log records.

    ``collect.py`` prints one JSON object per attempted task and stops its batch on those statuses. Reading them from
    the step's log keeps the fact in the evidence rather than in a second guess about the source's behaviour. The plan
    is not interrupted here: the collector has already stopped what it was asked to stop, and the remaining steps
    belong to other sources.
    """
    try:
        text = stdout_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    statuses: list[int] = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            value = json.loads(line)
        except ValueError:
            continue
        if isinstance(value, dict) and value.get("http_status") in (401, 403, 429):
            statuses.append(int(value["http_status"]))
    return statuses


def write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    temporary.replace(path)


def error_record(run_id: str, message: str, steps: list[StepResult] | None = None) -> dict:
    """The record a launcher writes when it could not get as far as a verdict (exit 4)."""
    return {"run_id": run_id, "started_stamp_utc": _stamp(), "finished_at_utc": None,
            "steps": [r.as_dict() for r in (steps or [])],
            "outcome": {"state": ERROR, "exit_code": EXIT_CODES[ERROR], "failed_steps": [], "optional_failed_steps": [],
                        "optional_steps": [], "market_pipeline": None, "degradations": [],
                        "reasons": [f"the launcher failed: {message}"], "error": message},
            "admission": ADMISSION, "production_eligible": False,
            "note": "The launcher failed before it could report an outcome; any steps it did complete are recorded."}


def main_guard(exc: BaseException) -> int:
    """Print a launcher failure the way ``collect.py`` prints its own, and return the ERROR code."""
    print(json.dumps({"error": f"{type(exc).__name__}: {exc}", "admission": ADMISSION}), file=sys.stderr)
    return EXIT_CODES[ERROR]
