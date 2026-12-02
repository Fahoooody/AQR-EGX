"""The step plan: what the daily run executes, in which order, under which limits.

This is the portable form of ``Run-Collection.ps1``. Two things matter for the comparison to hold:

1. **The order and the arguments.** The evening whole-market observation runs first, then the bounded history refresh,
   then the two history batches, then the optional document sample, then status and the collection report, and the
   market build last. A step that ran before still runs before; a limit that was passed is passed.
2. **The classification.** Only the public-document sample is optional. Everything else the run was asked to do is
   required, so a required step's non-zero exit is a critical failure and not a degradation.

The limits themselves (2 s between calls, 25 calls per Cairo day, the 24 h cooldown on 401/403/429, at most two
network attempts per task per day, one snapshot capture per phase per day) are enforced inside ``collect.py`` and are
not re-implemented here. This module passes them through, validates them against the collector's own bounds before a
single request is made, and records them in the run record so the record says what was asked for.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field, replace
from pathlib import Path

# The collector's own parser bounds (collect.py, main()): limit 1-25, interval 2-60 s, daily cap 1-25. A plan outside
# them is refused before anything runs, because the collector would refuse it anyway and a partially executed run is
# worse than a run that never started.
LIMIT_MIN, LIMIT_MAX = 1, 25
INTERVAL_MIN, INTERVAL_MAX = 2.0, 60.0
CAP_MIN, CAP_MAX = 1, 25

SYMBOL_RE = re.compile(r"[A-Z0-9][A-Z0-9.-]{0,25}\.CA\Z")
PHASES = ("probe", "evening")

#: Steps whose failure degrades the run instead of failing it. Declared once, exactly as Run-Collection.ps1 does.
OPTIONAL_STEPS = ("public-document-sample",)


@dataclass(frozen=True)
class Step:
    """One process the run executes, with its evidence files and its classification."""

    name: str
    argv: tuple[str, ...]              # argv after the interpreter
    kind: str = "collector"            # "collector" (script in the collector folder) or "market" (this repository's CLI)
    optional: bool = False
    timeout_seconds: int = 900

    def as_dict(self) -> dict:
        return {"name": self.name, "argv": list(self.argv), "kind": self.kind, "optional": self.optional,
                "timeout_seconds": self.timeout_seconds}


@dataclass(frozen=True)
class RunConfig:
    """Everything the plan needs, resolved from the environment or from flags. No value here is a secret."""

    collector_dir: Path                  # the folder holding collect.py and its siblings
    app_root: Path                       # this repository, for `python -m egxlab.cli`
    collector_root: Path                 # the collector's state directory (data/), restored into the job
    market_home: Path                    # where the built snapshots are published
    python: str = "python3"
    batch_size: int = 10
    refresh_symbols: tuple[str, ...] = ("COMI.CA", "INFI.CA", "ARAB.CA")
    snapshot_phase: str = "evening"
    interval: float = 2.0
    daily_call_cap: int = 25
    step_timeout_seconds: int = 900
    pipeline_timeout_seconds: int = 1800
    skip_documents: bool = False
    mubasher_export: Path | None = None
    units_path: Path | None = None

    def validated(self) -> "RunConfig":
        """Refuse a plan the collector would refuse, before any request is made."""
        if not LIMIT_MIN <= self.batch_size <= LIMIT_MAX:
            raise ValueError(f"batch size must be {LIMIT_MIN}-{LIMIT_MAX}, got {self.batch_size}")
        if not INTERVAL_MIN <= self.interval <= INTERVAL_MAX:
            raise ValueError(f"interval must be {INTERVAL_MIN:g}-{INTERVAL_MAX:g} s, got {self.interval:g}")
        if not CAP_MIN <= self.daily_call_cap <= CAP_MAX:
            raise ValueError(f"daily call cap must be {CAP_MIN}-{CAP_MAX}, got {self.daily_call_cap}")
        if self.snapshot_phase not in PHASES:
            raise ValueError(f"snapshot phase must be one of {PHASES}, got {self.snapshot_phase!r}")
        if len(self.refresh_symbols) > 5:
            raise ValueError("at most five refresh symbols are allowed")
        for symbol in self.refresh_symbols:
            if not SYMBOL_RE.fullmatch(symbol):
                raise ValueError(f"refresh symbol is not a mapped Cairo ticker: {symbol!r}")
        if self.refresh_symbols and len(self.refresh_symbols) > self.batch_size:
            raise ValueError("refresh symbols must not exceed the batch size (the collector uses --limit for them)")
        return self

    def as_dict(self) -> dict:
        return {"collector_dir": str(self.collector_dir), "app_root": str(self.app_root),
                "collector_root": str(self.collector_root), "market_home": str(self.market_home),
                "batch_size": self.batch_size, "refresh_symbols": list(self.refresh_symbols),
                "snapshot_phase": self.snapshot_phase, "interval": self.interval,
                "daily_call_cap": self.daily_call_cap, "step_timeout_seconds": self.step_timeout_seconds,
                "pipeline_timeout_seconds": self.pipeline_timeout_seconds, "skip_documents": self.skip_documents,
                "mubasher_export": str(self.mubasher_export) if self.mubasher_export else None,
                "units_path": str(self.units_path) if self.units_path else None}


def _flag(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(name)
    return value if value not in (None, "") else default


def _flag_bool(name: str, default: bool = False) -> bool:
    value = _flag(name)
    if value is None:
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


def config_from_env(*, collector_dir: Path, app_root: Path, collector_root: Path, market_home: Path) -> RunConfig:
    """Read the run's limits from ``AQR_*`` variables, defaulting to today's scheduled values.

    The defaults are the ones the Windows task passes: batch 10, the three refresh symbols, the evening phase, a 2 s
    interval and the 25-call Cairo-day cap. A deployment that wants different limits states them explicitly.
    """
    symbols = _flag("AQR_REFRESH_SYMBOLS")
    refresh = tuple(s.strip() for s in symbols.split(",") if s.strip()) if symbols is not None else (
        "COMI.CA", "INFI.CA", "ARAB.CA")
    units = _flag("AQR_UNITS")
    mubasher = _flag("AQR_MUBASHER_EXPORT")
    return RunConfig(
        collector_dir=Path(collector_dir), app_root=Path(app_root),
        collector_root=Path(collector_root), market_home=Path(market_home),
        python=_flag("AQR_PYTHON", "python3") or "python3",
        batch_size=int(_flag("AQR_BATCH_SIZE", "10") or 10),
        refresh_symbols=refresh,
        snapshot_phase=(_flag("AQR_SNAPSHOT_PHASE", "evening") or "evening").lower(),
        interval=float(_flag("AQR_INTERVAL", "2.0") or 2.0),
        daily_call_cap=int(_flag("AQR_DAILY_CALL_CAP", "25") or 25),
        step_timeout_seconds=int(_flag("AQR_STEP_TIMEOUT", "900") or 900),
        pipeline_timeout_seconds=int(_flag("AQR_PIPELINE_TIMEOUT", "1800") or 1800),
        skip_documents=_flag_bool("AQR_SKIP_DOCUMENTS", False),
        mubasher_export=Path(mubasher) if mubasher else None,
        units_path=Path(units) if units else None,
    )


def pending_backfills(collector_root: Path) -> dict[str, bool]:
    """Which sources still have pending backfill tasks, read from ``manifest.json`` (never from the database).

    ``Run-Collection.ps1`` reads the same file for the same reason: the collector writes it after every transaction, so
    it is current, and reading it does not take the collector's lock or open its database. When the manifest is absent
    the plan cannot know, and the run must not guess: it fails closed instead of silently switching every history batch
    to ``--daily``.
    """
    path = Path(collector_root) / "manifest.json"
    if not path.is_file():
        raise ValueError(f"{collector_root} has no manifest.json: run the collector's plan step against the current "
                         "mapping before scheduling this job")
    document = json.loads(path.read_text(encoding="utf-8"))
    pending = {"yahoo": False, "egx": False}
    for row in document.get("tasks") or []:
        source = row.get("source")
        if source in pending and row.get("kind") == "backfill" and row.get("state") == "pending" and row.get("tasks"):
            pending[source] = True
    return pending


def plan_steps(config: RunConfig, pending: dict[str, bool]) -> list[Step]:
    """The ordered plan, built exactly as the Windows launcher builds it."""
    config = config.validated()
    root = str(config.collector_root)
    limits = ("--interval", f"{config.interval:g}", "--daily-call-cap", str(config.daily_call_cap))
    steps: list[Step] = []

    # 1. The evening whole-market observation. One capture per phase per Cairo day; a repeated invocation reuses it.
    steps.append(Step(
        name="egx-market-observation",
        argv=("collect.py", "--root", root, "collect", "--source", "egx", "--snapshot",
              "--snapshot-phase", config.snapshot_phase, "--limit", "1", *limits),
        timeout_seconds=config.step_timeout_seconds))

    # 2. The bounded full-history refresh of the named current securities, at most one capture per name and Cairo day.
    if config.refresh_symbols:
        steps.append(Step(
            name="egx-history-refresh",
            argv=("collect.py", "--root", root, "collect", "--source", "egx", "--refresh",
                  "--limit", str(len(config.refresh_symbols)), "--symbols", *config.refresh_symbols, *limits),
            timeout_seconds=config.step_timeout_seconds))

    # 3. The two history batches. `--daily` only when that source has no pending backfill, which is what the Windows
    #    launcher decides from the same manifest.
    for source in ("yahoo", "egx"):
        argv = ("collect.py", "--root", root, "collect", "--source", source, "--limit", str(config.batch_size), *limits)
        if not pending.get(source):
            argv += ("--daily",)
        steps.append(Step(name=f"{source}-history", argv=argv, timeout_seconds=config.step_timeout_seconds))

    # 4. The optional public-document sample. Optional because the collector declares it so, and because its failure
    #    has always been a degradation rather than a critical failure.
    if not config.skip_documents:
        steps.append(Step(
            name="public-document-sample",
            argv=("collect_documents.py", "--root", root, "--limit", "1"),
            optional=True, timeout_seconds=config.step_timeout_seconds))

    # 5. Status and the human-readable report, both read-only against the state directory.
    steps.append(Step(name="status", argv=("collect.py", "--root", root, "status"),
                      timeout_seconds=config.step_timeout_seconds))
    steps.append(Step(name="collection-report", argv=("build_report.py", "--root", root),
                      timeout_seconds=config.step_timeout_seconds))

    # 6. The market build. `--allow-partial` keeps a PARTIAL publication from being an exit-code failure, exactly as
    #    Run-Market-Pipeline.ps1 does; the verdict is still read from stdout and still degrades the run.
    market_argv = [config.python, "-m", "egxlab.cli", "market", "build",
                   "--collector-root", root, "--market-home", str(config.market_home), "--allow-partial"]
    if config.mubasher_export:
        market_argv += ["--mubasher-export", str(config.mubasher_export)]
    if config.units_path:
        market_argv += ["--units", str(config.units_path)]
    steps.append(Step(name="market-pipeline", argv=tuple(market_argv), kind="market",
                      timeout_seconds=config.pipeline_timeout_seconds))
    return steps


def with_step_timeouts(config: RunConfig, steps: list[Step]) -> RunConfig:
    """Convenience for callers that adjust one timeout after building the plan."""
    return replace(config, step_timeout_seconds=config.step_timeout_seconds, pipeline_timeout_seconds=(
        next((s.timeout_seconds for s in steps if s.name == "market-pipeline"), config.pipeline_timeout_seconds)))
