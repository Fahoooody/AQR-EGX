"""Point72 CSP-style offline point-in-time event-stream replay engine.

Replays market updates and fundamental disclosures along dual clocks:
- ``event_timestamp``: economic session or issuer release timestamp
- ``known_from``: observation / system arrival timestamp

Guarantees strict cutoff invariance: any event or revision with ``known_from > cutoff_ts`` is
completely invisible to the cutoff snapshot and cannot alter earlier replay outputs or digests.
"""
from __future__ import annotations

import hashlib
import importlib
import json
import math
from datetime import datetime, timezone
from typing import Any, Literal, Sequence

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def _ensure_aware(dt: datetime, field_name: str) -> datetime:
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError(f"{field_name} must be timezone-aware.")
    return dt.astimezone(timezone.utc)


def _canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


def detect_csp_runtime() -> bool:
    """Detect whether Point72's ``csp`` package is installed without mutating the environment."""
    try:
        importlib.import_module("csp")
        return True
    except ImportError:
        return False


class ReplayMarketEvent(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: Literal["market"] = "market"
    event_id: str = Field(min_length=1)
    symbol: str = Field(min_length=1)
    session: str = Field(min_length=1)
    event_timestamp: datetime
    known_from: datetime
    close_price: float = Field(gt=0.0, allow_inf_nan=False)
    volume: float | None = Field(default=None, ge=0.0, allow_inf_nan=False)
    revision_number: int = Field(default=1, ge=1)
    supersedes_event_id: str | None = None

    @field_validator("close_price", "volume")
    @classmethod
    def _validate_finite(cls, v: float | None) -> float | None:
        if v is not None and not math.isfinite(v):
            raise ValueError("market numeric values must be finite.")
        return v

    @model_validator(mode="after")
    def _validate_clocks(self) -> ReplayMarketEvent:
        et = _ensure_aware(self.event_timestamp, "event_timestamp")
        kf = _ensure_aware(self.known_from, "known_from")
        if kf < et:
            raise ValueError("known_from cannot precede event_timestamp.")
        return self


class ReplayDisclosureEvent(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: Literal["disclosure"] = "disclosure"
    event_id: str = Field(min_length=1)
    symbol: str = Field(min_length=1)
    fiscal_period: str = Field(min_length=1)
    metric_name: str = Field(min_length=1)
    metric_value: float = Field(allow_inf_nan=False)
    currency: str = Field(min_length=1)

    @field_validator("metric_value")
    @classmethod
    def _validate_finite_metric(cls, v: float) -> float:
        if not math.isfinite(v):
            raise ValueError("metric_value must be finite.")
        return v
    reporting_basis: Literal["CONSOLIDATED", "STANDALONE"]
    event_timestamp: datetime
    known_from: datetime
    revision_number: int = Field(default=1, ge=1)
    supersedes_event_id: str | None = None

    @model_validator(mode="after")
    def _validate_clocks(self) -> ReplayDisclosureEvent:
        et = _ensure_aware(self.event_timestamp, "event_timestamp")
        kf = _ensure_aware(self.known_from, "known_from")
        if kf < et:
            raise ValueError("known_from cannot precede event_timestamp.")
        return self


ReplayEvent = ReplayMarketEvent | ReplayDisclosureEvent


class CutoffSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cutoff_ts: datetime
    market_prices: dict[tuple[str, str], dict[str, Any]] = Field(default_factory=dict)
    disclosures: dict[tuple[str, str, str], dict[str, Any]] = Field(default_factory=dict)
    superseded_event_ids: list[str] = Field(default_factory=list)
    excluded_future_event_ids: list[str] = Field(default_factory=list)
    visible_event_count: int
    snapshot_digest: str


class PitReplayReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    engine_mode: Literal["csp_runtime", "native_monotonic_pit_engine"]
    csp_installed: bool
    total_events_ingested: int
    snapshots: list[CutoffSnapshot]


def _sort_key(ev: ReplayEvent) -> tuple[datetime, datetime, int, str]:
    return (
        ev.known_from.astimezone(timezone.utc),
        ev.event_timestamp.astimezone(timezone.utc),
        ev.revision_number,
        ev.event_id,
    )


def _evaluate_cutoff(sorted_events: list[ReplayEvent], cutoff: datetime) -> CutoffSnapshot:
    cutoff_utc = _ensure_aware(cutoff, "cutoff_ts")
    visible: list[ReplayEvent] = []
    excluded_future: list[str] = []
    for ev in sorted_events:
        if ev.known_from.astimezone(timezone.utc) <= cutoff_utc:
            visible.append(ev)
        else:
            excluded_future.append(ev.event_id)

    market_candidates: dict[tuple[str, str], list[ReplayMarketEvent]] = {}
    disc_candidates: dict[tuple[str, str, str], list[ReplayDisclosureEvent]] = {}
    for ev in visible:
        if isinstance(ev, ReplayMarketEvent):
            market_candidates.setdefault((ev.symbol, ev.session), []).append(ev)
        else:
            disc_candidates.setdefault((ev.symbol, ev.fiscal_period, ev.metric_name), []).append(ev)

    superseded: set[str] = set()
    market_prices: dict[tuple[str, str], dict[str, Any]] = {}
    for key, revs in sorted(market_candidates.items()):
        revs_sorted = sorted(revs, key=lambda x: (x.revision_number, x.known_from.astimezone(timezone.utc), x.event_id))
        winner = revs_sorted[-1]
        for loser in revs_sorted[:-1]:
            superseded.add(loser.event_id)
        if winner.supersedes_event_id:
            superseded.add(winner.supersedes_event_id)
        market_prices[key] = {
            "event_id": winner.event_id,
            "close_price": winner.close_price,
            "volume": winner.volume,
            "revision_number": winner.revision_number,
            "event_timestamp": winner.event_timestamp.astimezone(timezone.utc).isoformat(),
            "known_from": winner.known_from.astimezone(timezone.utc).isoformat(),
            "late_arrival_lag_seconds": (winner.known_from - winner.event_timestamp).total_seconds(),
        }

    disclosures: dict[tuple[str, str, str], dict[str, Any]] = {}
    for key, revs in sorted(disc_candidates.items()):
        revs_sorted = sorted(revs, key=lambda x: (x.revision_number, x.known_from.astimezone(timezone.utc), x.event_id))
        winner = revs_sorted[-1]
        for loser in revs_sorted[:-1]:
            superseded.add(loser.event_id)
        if winner.supersedes_event_id:
            superseded.add(winner.supersedes_event_id)
        disclosures[key] = {
            "event_id": winner.event_id,
            "metric_value": winner.metric_value,
            "currency": winner.currency,
            "reporting_basis": winner.reporting_basis,
            "revision_number": winner.revision_number,
            "event_timestamp": winner.event_timestamp.astimezone(timezone.utc).isoformat(),
            "known_from": winner.known_from.astimezone(timezone.utc).isoformat(),
            "late_arrival_lag_seconds": (winner.known_from - winner.event_timestamp).total_seconds(),
        }

    superseded_list = sorted(superseded)
    # Digest covers only point-in-time visible state so future arrivals/corrections never shift historical digests.
    digest_payload = {
        "cutoff_utc": cutoff_utc.isoformat(),
        "market_prices": [{"key": list(k), "value": v} for k, v in sorted(market_prices.items())],
        "disclosures": [{"key": list(k), "value": v} for k, v in sorted(disclosures.items())],
        "superseded_event_ids": superseded_list,
    }
    digest = hashlib.sha256(_canonical_json(digest_payload).encode("utf-8")).hexdigest()
    return CutoffSnapshot(
        cutoff_ts=cutoff_utc,
        market_prices=market_prices,
        disclosures=disclosures,
        superseded_event_ids=superseded_list,
        excluded_future_event_ids=excluded_future,
        visible_event_count=len(visible),
        snapshot_digest=digest,
    )


def run_pit_replay(events: Sequence[ReplayEvent], cutoffs: Sequence[datetime]) -> PitReplayReport:
    """Replay market & disclosure events strictly monotonically along ``known_from`` across ``cutoffs``."""
    seen_ids: set[str] = set()
    for ev in events:
        if ev.event_id in seen_ids:
            raise ValueError(f"Duplicate event_id in replay stream: {ev.event_id}")
        seen_ids.add(ev.event_id)
    for idx, c in enumerate(cutoffs):
        _ensure_aware(c, f"cutoffs[{idx}]")

    sorted_events = sorted(events, key=_sort_key)
    csp_installed = detect_csp_runtime()
    # _evaluate_cutoff implements the native Python replay regardless of whether csp is installed.
    mode: Literal["csp_runtime", "native_monotonic_pit_engine"] = "native_monotonic_pit_engine"
    snapshots = [_evaluate_cutoff(sorted_events, c) for c in cutoffs]
    return PitReplayReport(
        engine_mode=mode,
        csp_installed=csp_installed,
        total_events_ingested=len(sorted_events),
        snapshots=snapshots,
    )


def verify_cutoff_invariance(events: Sequence[ReplayEvent], cutoff_ts: datetime) -> bool:
    """Prove that removing all events arriving after ``cutoff_ts`` produces the exact same state & digest."""
    cutoff_utc = _ensure_aware(cutoff_ts, "cutoff_ts")
    full = run_pit_replay(events, [cutoff_utc]).snapshots[0]
    prefixed = run_pit_replay(
        [ev for ev in events if ev.known_from.astimezone(timezone.utc) <= cutoff_utc],
        [cutoff_utc],
    ).snapshots[0]
    return (
        full.snapshot_digest == prefixed.snapshot_digest
        and full.market_prices == prefixed.market_prices
        and full.disclosures == prefixed.disclosures
        and full.superseded_event_ids == prefixed.superseded_event_ids
    )
