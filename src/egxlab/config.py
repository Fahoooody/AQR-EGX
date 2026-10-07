"""Settings loaded from ``config/egxlab.toml`` (or ``$EGXLAB_CONFIG``), with safe defaults.

No secrets live in the TOML. Optional AI provider keys are read from environment
variables named in the config, only when the owner enables that provider.
"""
from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class AIConfig:
    provider: Literal["none", "mock", "anthropic"] = "none"
    model: str | None = None
    api_key_env: str = "ANTHROPIC_API_KEY"
    max_calls_per_run: int = 6
    max_input_tokens_per_run: int = 60_000
    max_output_tokens_per_run: int = 8_000
    max_cost_usd_per_run: float = 0.25
    timeout_s: float = 60.0
    max_retries: int = 0                   # unused: automatic resends are disabled (each request is reserved and counted)


@dataclass(frozen=True)
class Settings:
    home: Path
    mode: Literal["demo", "real"] = "demo"
    timezone: str = "Africa/Cairo"
    horizons: tuple[int, ...] = (5, 20, 60)
    primary_horizon: int = 20
    stale_after_sessions: int = 1          # latest bar older than this many sessions = stale
    stale_after_calendar_days: int = 5     # real mode: last bar older than this vs the decision date = stale
    min_history_sessions: int = 120        # minimum history for an empirical forecast
    account_id: str = "main"
    risk_profile: str = "balanced"
    broker: str | None = None              # e.g. "thndr"; unknown -> broker-scoped rules block
    broker_plan: str | None = None         # e.g. "standard" / "trader"; from the owner's account schedule, never guessed
    cost_profile: str = "owner-flat-egp2"  # fee profile in config/fee_profiles.json (egxlab.execution.fees)
    ai: AIConfig = field(default_factory=AIConfig)
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def db_path(self) -> Path:
        return self.home / ("demo.sqlite" if self.mode == "demo" else "egxlab.sqlite")

    @property
    def reports_dir(self) -> Path:
        return self.home / "reports" / self.mode

    @property
    def parquet_dir(self) -> Path:
        return self.home / "parquet" / self.mode

    @property
    def backups_dir(self) -> Path:
        return self.home / "backups"


def load_settings(path: str | os.PathLike | None = None, **overrides: Any) -> Settings:
    path = Path(path or os.environ.get("EGXLAB_CONFIG", ROOT / "config" / "egxlab.toml"))
    raw: dict[str, Any] = {}
    if path.exists():
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    app = raw.get("app", {})
    home = Path(overrides.pop("home", None) or os.environ.get("EGXLAB_HOME") or app.get("home") or ROOT / "data")
    if not home.is_absolute():
        home = ROOT / home
    ai = AIConfig(**raw.get("ai", {}))
    kw: dict[str, Any] = dict(
        home=home,
        mode=app.get("mode", "demo"),
        timezone=app.get("timezone", "Africa/Cairo"),
        horizons=tuple(raw.get("forecast", {}).get("horizons", (5, 20, 60))),
        primary_horizon=raw.get("forecast", {}).get("primary_horizon", 20),
        stale_after_sessions=raw.get("data", {}).get("stale_after_sessions", 1),
        stale_after_calendar_days=raw.get("data", {}).get("stale_after_calendar_days", 5),
        min_history_sessions=raw.get("forecast", {}).get("min_history_sessions", 120),
        account_id=app.get("account_id", "main"),
        risk_profile=app.get("risk_profile", "balanced"),
        broker=app.get("broker") or None,
        broker_plan=app.get("broker_plan") or None,
        cost_profile=app.get("cost_profile") or "owner-flat-egp2",
        ai=ai,
        raw=raw,
    )
    kw.update(overrides)
    return Settings(**kw)
