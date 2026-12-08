"""Execution scenario and trading-rule assumptions (spread, slippage, market impact, reserves, settlement).

Every shipped and home-saved execution profile models explicit, dated ``SCENARIO`` or ``FIXTURE`` assumptions.
Nothing here fabricates verified EGX exchange microstructure or broker fill guarantees. All arithmetic stays in
``Decimal``; ``to_cost_assumptions`` bridges into ``CostAssumptions`` while pinning ``execution_identity``."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Mapping

from egxlab import contracts as C
from egxlab.contracts import content_hash
from egxlab.execution import fees as F

HOME_EXEC_PREFIX = "home-exec-"
DEFAULT_EXECUTION_PROFILE = "exec-baseline-zero"
ALLOWED_SCENARIO_BASES = frozenset({"SCENARIO", "FIXTURE"})
EXEC_KEYS = (
    "label",
    "basis",
    "effective_from",
    "fee_profile",
    "half_spread_bps",
    "slippage_bps",
    "impact_bps_at_full_volume",
    "linear_impact_bps",
    "cash_reserve_pct",
    "min_trade_egp",
    "settlement_days",
    "excluded",
)
_HOME_EXEC_ID_RE = re.compile(r"^home-exec-[a-z0-9][a-z0-9.-]{0,41}$")
_SHIPPED_EXEC_ID_RE = re.compile(r"^exec-[a-z0-9][a-z0-9.-]{0,46}$")


class ExecutionScenarioError(ValueError):
    """Raised when an execution scenario profile or rule parameter is malformed or unresolvable."""


def _parse_decimal(name: str, raw: Any, *, min_value: Decimal = Decimal("0"), max_value: Decimal | None = None,
                   strict_below_max: bool = False) -> Decimal:
    if isinstance(raw, bool) or raw is None:
        raise ExecutionScenarioError(f"{name} must be a decimal number, got {raw!r}")
    text = str(raw).strip()
    if not text:
        raise ExecutionScenarioError(f"{name} cannot be blank")
    try:
        d = Decimal(text)
    except InvalidOperation:
        raise ExecutionScenarioError(f"{name} {raw!r} is not a finite decimal number") from None
    if not d.is_finite():
        raise ExecutionScenarioError(f"{name} {raw!r} is not a finite decimal number")
    if d < min_value:
        raise ExecutionScenarioError(f"{name} must be >= {min_value}, got {d}")
    if max_value is not None:
        if strict_below_max and d >= max_value:
            raise ExecutionScenarioError(f"{name} must be < {max_value}, got {d}")
        if not strict_below_max and d > max_value:
            raise ExecutionScenarioError(f"{name} must be <= {max_value}, got {d}")
    return d


def _fmt_decimal(d: Decimal) -> str:
    return "0" if d == 0 else format(d.normalize(), "f")


def _parse_date(name: str, raw: Any) -> date:
    if isinstance(raw, date) and not isinstance(raw, datetime):
        return raw
    if not isinstance(raw, str) or not raw.strip():
        raise ExecutionScenarioError(f"{name} must be an ISO YYYY-MM-DD date, got {raw!r}")
    try:
        return date.fromisoformat(raw.strip())
    except ValueError as exc:
        raise ExecutionScenarioError(f"{name} must be an ISO YYYY-MM-DD date, got {raw!r}") from exc


def _parse_settlement_days(raw: Any) -> int:
    if isinstance(raw, bool):
        raise ExecutionScenarioError("settlement_days must be an integer 0..5, not bool")
    try:
        n = int(str(raw).strip()) if isinstance(raw, str) else int(raw)
    except (TypeError, ValueError) as exc:
        raise ExecutionScenarioError(f"settlement_days must be an integer 0..5, got {raw!r}") from exc
    if n < 0 or n > 5:
        raise ExecutionScenarioError(f"settlement_days must be between 0 and 5, got {n}")
    return n


@dataclass(frozen=True)
class ExecutionProfile:
    """Versioned, dated execution and trading-rule scenario profile."""

    profile_id: str
    label: str
    basis: str
    effective_from: date
    fee_profile: str
    half_spread_bps: Decimal
    slippage_bps: Decimal
    impact_bps_at_full_volume: Decimal
    linear_impact_bps: Decimal
    # Stored as whole percentage points [0, 100), e.g. 5 == 5% reserve (unlike fractional fields elsewhere).
    cash_reserve_pct: Decimal
    min_trade_egp: Decimal
    settlement_days: int
    version: str
    provenance: str
    excluded: tuple[str, ...] = ()

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "ExecutionProfile":
        pid = str(raw.get("profile_id") or "").strip()
        if not (_HOME_EXEC_ID_RE.fullmatch(pid) or _SHIPPED_EXEC_ID_RE.fullmatch(pid)):
            raise ExecutionScenarioError(f"invalid execution profile_id {pid!r}")
        label = str(raw.get("label") or "").strip()
        if not label or len(label) > 200:
            raise ExecutionScenarioError("execution profile label must be 1..200 characters")
        basis = str(raw.get("basis") or "SCENARIO").strip().upper()
        if basis not in ALLOWED_SCENARIO_BASES:
            raise ExecutionScenarioError(
                f"execution profile basis must be SCENARIO or FIXTURE, got {basis!r}; verified real-market claims are not allowed here"
            )
        eff = _parse_date("effective_from", raw.get("effective_from"))
        fee_pid = str(raw.get("fee_profile") or F.DEFAULT_PROFILE).strip()
        if not fee_pid:
            raise ExecutionScenarioError("fee_profile cannot be blank")
        return cls(
            profile_id=pid,
            label=label,
            basis=basis,
            effective_from=eff,
            fee_profile=fee_pid,
            half_spread_bps=_parse_decimal("half_spread_bps", raw.get("half_spread_bps", "0"), max_value=Decimal("5000")),
            slippage_bps=_parse_decimal("slippage_bps", raw.get("slippage_bps", "0"), max_value=Decimal("5000")),
            impact_bps_at_full_volume=_parse_decimal(
                "impact_bps_at_full_volume", raw.get("impact_bps_at_full_volume", "0"), max_value=Decimal("10000")
            ),
            linear_impact_bps=_parse_decimal("linear_impact_bps", raw.get("linear_impact_bps", "0"), max_value=Decimal("10000")),
            cash_reserve_pct=_parse_decimal(
                "cash_reserve_pct", raw.get("cash_reserve_pct", "0"), max_value=Decimal("100"), strict_below_max=True
            ),
            min_trade_egp=_parse_decimal("min_trade_egp", raw.get("min_trade_egp", "0"), max_value=Decimal("10000000")),
            settlement_days=_parse_settlement_days(raw.get("settlement_days", 2)),
            version=str(raw.get("version") or "1").strip(),
            provenance=str(raw.get("provenance") or "Scenario assumption").strip(),
            excluded=tuple(str(x) for x in (raw.get("excluded") or ())[:30]),
        )

    def describe(self) -> dict[str, Any]:
        return {
            "profile_id": self.profile_id,
            "basis": self.basis,
            "label": self.label,
            "version": self.version,
            "effective_from": self.effective_from.isoformat(),
            "fee_profile": self.fee_profile,
            "half_spread_bps": _fmt_decimal(self.half_spread_bps),
            "slippage_bps": _fmt_decimal(self.slippage_bps),
            "impact_bps_at_full_volume": _fmt_decimal(self.impact_bps_at_full_volume),
            "linear_impact_bps": _fmt_decimal(self.linear_impact_bps),
            "cash_reserve_pct": _fmt_decimal(self.cash_reserve_pct),
            "min_trade_egp": _fmt_decimal(self.min_trade_egp),
            "settlement_days": self.settlement_days,
            "excluded": list(self.excluded),
            "provenance": self.provenance,
        }

    def identity(self) -> str:
        return f"{self.profile_id}@{content_hash(self.describe())[:16]}"

    def estimate_trade_cost_bps(self, participation_rate: Decimal | int | float | str = Decimal("0")) -> Decimal:
        """Hand-calculable one-way execution cost estimate in bps using exact Decimal math."""
        p = _parse_decimal("participation_rate", participation_rate, min_value=Decimal("0"), max_value=Decimal("1"))
        return (
            self.half_spread_bps
            + self.slippage_bps
            + (self.linear_impact_bps * p)
            + (self.impact_bps_at_full_volume * p.sqrt())
        )

    def check_tradable(self, *, notional_egp: Decimal | int | float | str, as_of: date | None = None) -> tuple[bool, str | None]:
        """Enforce dated effective boundary and minimum order notional trading rule."""
        if as_of is not None and as_of < self.effective_from:
            return False, (
                f"EXECUTION_SCENARIO_NOT_EFFECTIVE: {self.profile_id} is effective from "
                f"{self.effective_from.isoformat()}, after session {as_of.isoformat()}"
            )
        notional = _parse_decimal("notional_egp", notional_egp, min_value=Decimal("0"))
        if notional < self.min_trade_egp:
            return False, (
                f"BELOW_MIN_TRADE_EGP: order notional {_fmt_decimal(notional)} EGP is below "
                f"min_trade_egp {_fmt_decimal(self.min_trade_egp)} EGP"
            )
        return True, None

    def to_cost_assumptions(self, *, store: Any = None) -> Any:
        """Bridge scenario terms onto CostAssumptions, verifying the linked fee_profile via store."""
        from egxlab.quant.costs import CostAssumptions

        try:
            F.get_profile(self.fee_profile, store=store)
        except Exception as exc:
            raise ExecutionScenarioError(f"linked fee_profile {self.fee_profile!r} is unavailable: {exc}") from exc
        return CostAssumptions(
            fee_profile=self.fee_profile,
            spread_bps=float(self.half_spread_bps),
            slippage_bps=float(self.slippage_bps),
            impact_bps_at_full_volume=float(self.impact_bps_at_full_volume),
            linear_impact_bps=float(self.linear_impact_bps),
            cash_reserve_pct=float(self.cash_reserve_pct),
            min_trade_egp=float(self.min_trade_egp),
            settlement_days=int(self.settlement_days),
            effective_from=self.effective_from.isoformat(),
            excluded=tuple(self.excluded),
        )


_SHIPPED_SPECS: tuple[dict[str, Any], ...] = (
    {
        "profile_id": "exec-baseline-zero",
        "label": "SCENARIO: Zero spread/slippage baseline (fees only, T+2)",
        "basis": "SCENARIO",
        "effective_from": "2023-09-25",
        "fee_profile": "owner-flat-egp2",
        "half_spread_bps": "0",
        "slippage_bps": "0",
        "impact_bps_at_full_volume": "0",
        "linear_impact_bps": "0",
        "cash_reserve_pct": "0",
        "min_trade_egp": "0",
        "settlement_days": 2,
        "version": "1",
        "provenance": "Shipped zero-slippage baseline for fee-only comparison (SCENARIO assumption, never market evidence).",
        "excluded": ["intraday queue position", "limit-up/limit-down halts"],
    },
    {
        "profile_id": "exec-liquid-bluechip",
        "label": "SCENARIO: Liquid large-cap assumption (10 bps half-spread, 5 bps slippage, T+2)",
        "basis": "SCENARIO",
        "effective_from": "2026-01-01",
        "fee_profile": "owner-flat-egp2",
        "half_spread_bps": "10",
        "slippage_bps": "5",
        "impact_bps_at_full_volume": "25",
        "linear_impact_bps": "0",
        "cash_reserve_pct": "5",
        "min_trade_egp": "500",
        "settlement_days": 2,
        "version": "1",
        "provenance": "Shipped liquid EGX scenario assumption (not empirical order-book measurement).",
        "excluded": ["auction imbalance", "odd-lot fees"],
    },
    {
        "profile_id": "exec-stressed-illiquid",
        "label": "SCENARIO: Thin-book stress test (35 bps half-spread, 25 bps slippage, 10% reserve, T+2)",
        "basis": "SCENARIO",
        "effective_from": "2026-01-01",
        "fee_profile": "scenario-pct-1.1",
        "half_spread_bps": "35",
        "slippage_bps": "25",
        "impact_bps_at_full_volume": "100",
        "linear_impact_bps": "20",
        "cash_reserve_pct": "10",
        "min_trade_egp": "1000",
        "settlement_days": 2,
        "version": "1",
        "provenance": "Shipped illiquid stress scenario for sensitivity testing (not empirical order-book measurement).",
        "excluded": ["multi-session partial fill queue"],
    },
)


def shipped_execution_profiles() -> dict[str, ExecutionProfile]:
    return {spec["profile_id"]: ExecutionProfile.from_dict(spec) for spec in _SHIPPED_SPECS}


class UserExecutionProfile(C.Record):
    record_id: str                       # <profile_id>@v<version>
    profile_id: str
    version: int
    saved_at: datetime
    origin: C.Origin = C.Origin.MANUAL
    definition: dict[str, Any]


def _home_execution_profile(rec: UserExecutionProfile) -> ExecutionProfile:
    d = dict(rec.definition)
    basis = str(d.get("basis") or "SCENARIO").strip().upper()
    label = str(d.get("label") or "").strip()
    if not label.upper().startswith(basis):
        label = f"{basis}: {label}"
    return ExecutionProfile.from_dict({
        **d,
        "profile_id": rec.profile_id,
        "label": label,
        "basis": basis,
        "version": str(rec.version),
        "provenance": (
            f"Owner-entered execution scenario saved in this home (version {rec.version}, "
            f"saved {rec.saved_at.isoformat()}); an editable assumption, never verified exchange microstructure."
        ),
    })


def home_execution_versions(store: Any, profile_id: str) -> list[UserExecutionProfile]:
    return sorted(
        (r for r in store.query(UserExecutionProfile) if r.profile_id == profile_id),
        key=lambda r: r.version,
    )


def _home_execution_profiles(store: Any) -> dict[str, ExecutionProfile]:
    latest: dict[str, UserExecutionProfile] = {}
    for r in store.query(UserExecutionProfile):
        if r.profile_id not in latest or r.version > latest[r.profile_id].version:
            latest[r.profile_id] = r
    return {pid: _home_execution_profile(r) for pid, r in latest.items()}


class _PinnedHomeExecutionProfiles:
    """Freeze home execution profile versions for one read/run pass so listing and identity cannot diverge."""

    def __init__(self, store: Any) -> None:
        self._store = store
        self._rows = tuple(store.query(UserExecutionProfile))

    def query(self, cls: Any, **kw: Any) -> list[Any]:
        if cls is UserExecutionProfile and not kw:
            return list(self._rows)
        return self._store.query(cls, **kw)

    def __getattr__(self, name: str) -> Any:
        if name.startswith("_"):
            raise AttributeError(name)
        return getattr(self._store, name)


def pin_home_execution_profiles(store: Any) -> Any:
    if store is None or isinstance(store, _PinnedHomeExecutionProfiles):
        return store
    return _PinnedHomeExecutionProfiles(store)


def _normalise_execution_definition(definition: Mapping[str, Any]) -> dict[str, Any]:
    unknown = sorted(set(definition) - set(EXEC_KEYS) - {"profile_id"})
    if unknown:
        raise ExecutionScenarioError(f"execution profile takes only {', '.join(EXEC_KEYS)}; got {', '.join(unknown)}")
    out: dict[str, Any] = {}
    out["label"] = str(definition.get("label") or "").strip()
    if not out["label"] or len(out["label"]) > 200:
        raise ExecutionScenarioError("a home execution profile needs a label (1..200 characters)")
    basis = str(definition.get("basis") or "SCENARIO").strip().upper()
    if basis not in ALLOWED_SCENARIO_BASES:
        raise ExecutionScenarioError("basis must be SCENARIO or FIXTURE")
    out["basis"] = basis
    out["effective_from"] = _parse_date("effective_from", definition.get("effective_from")).isoformat()
    out["fee_profile"] = str(definition.get("fee_profile") or F.DEFAULT_PROFILE).strip()
    out["half_spread_bps"] = _fmt_decimal(
        _parse_decimal("half_spread_bps", definition.get("half_spread_bps", "0"), max_value=Decimal("5000"))
    )
    out["slippage_bps"] = _fmt_decimal(
        _parse_decimal("slippage_bps", definition.get("slippage_bps", "0"), max_value=Decimal("5000"))
    )
    out["impact_bps_at_full_volume"] = _fmt_decimal(
        _parse_decimal("impact_bps_at_full_volume", definition.get("impact_bps_at_full_volume", "0"), max_value=Decimal("10000"))
    )
    out["linear_impact_bps"] = _fmt_decimal(
        _parse_decimal("linear_impact_bps", definition.get("linear_impact_bps", "0"), max_value=Decimal("10000"))
    )
    out["cash_reserve_pct"] = _fmt_decimal(
        _parse_decimal("cash_reserve_pct", definition.get("cash_reserve_pct", "0"), max_value=Decimal("100"), strict_below_max=True)
    )
    out["min_trade_egp"] = _fmt_decimal(
        _parse_decimal("min_trade_egp", definition.get("min_trade_egp", "0"), max_value=Decimal("10000000"))
    )
    out["settlement_days"] = _parse_settlement_days(definition.get("settlement_days", 2))
    excluded = definition.get("excluded")
    if excluded:
        out["excluded"] = [str(x).strip() for x in excluded if str(x).strip()][:30]
    return out


def load_execution_profiles(store: Any = None) -> dict[str, ExecutionProfile]:
    out = dict(shipped_execution_profiles())
    if store is not None:
        home = _home_execution_profiles(store)
        clash = sorted(set(home) & set(out))
        if clash:
            raise ExecutionScenarioError(f"home execution profile(s) {', '.join(clash)} collide with shipped profiles")
        out.update(home)
    return out


def get_execution_profile(profile_id: str, *, store: Any = None) -> ExecutionProfile:
    if profile_id.startswith(HOME_EXEC_PREFIX) and store is None:
        raise ExecutionScenarioError(
            f"execution profile {profile_id!r} belongs to one home's store, and no store was passed"
        )
    profiles = load_execution_profiles(store=store)
    if profile_id not in profiles:
        raise ExecutionScenarioError(f"unknown execution scenario profile {profile_id!r}")
    return profiles[profile_id]


def save_user_execution_profile(
    store: Any,
    definition: Mapping[str, Any],
    *,
    saved_at: datetime,
) -> tuple[UserExecutionProfile, bool]:
    if saved_at.utcoffset() is None:
        raise ValueError("saved_at must be timezone-aware")
    pid = str(definition.get("profile_id") or "").strip()
    if not _HOME_EXEC_ID_RE.fullmatch(pid):
        raise ExecutionScenarioError(
            f"a home execution profile id must start with {HOME_EXEC_PREFIX!r} plus lowercase letters/digits/'.'/'-' "
            f"(at most 52 chars); got {pid!r}"
        )
    if pid in shipped_execution_profiles():
        raise ExecutionScenarioError(f"{pid} is a shipped profile and cannot be replaced")
    norm = _normalise_execution_definition(definition)
    # Verify linked fee profile exists against this store (allowing home-* fee profiles too)
    try:
        F.get_profile(norm["fee_profile"], store=store)
    except Exception as exc:
        raise ExecutionScenarioError(f"linked fee_profile {norm['fee_profile']!r} is invalid: {exc}") from exc
    with store.tx():
        versions = home_execution_versions(store, pid)
        if versions and versions[-1].definition == norm:
            return versions[-1], False
        version = versions[-1].version + 1 if versions else 1
        rec = UserExecutionProfile(
            record_id=f"{pid}@v{version}",
            profile_id=pid,
            version=version,
            saved_at=saved_at,
            definition=norm,
        )
        _home_execution_profile(rec)
        store.put(rec, id_field="record_id")
    return rec, True


__all__ = [
    "ALLOWED_SCENARIO_BASES",
    "DEFAULT_EXECUTION_PROFILE",
    "EXEC_KEYS",
    "ExecutionProfile",
    "ExecutionScenarioError",
    "HOME_EXEC_PREFIX",
    "UserExecutionProfile",
    "get_execution_profile",
    "home_execution_versions",
    "load_execution_profiles",
    "pin_home_execution_profiles",
    "save_user_execution_profile",
    "shipped_execution_profiles",
]
