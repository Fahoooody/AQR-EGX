"""Opt-in hypothetical competition short-selling rules, constraints, and Decimal simulation (T-101).

All default paths remain strictly long-only (`DEFAULT_SHORTING_PROFILE = "short-disabled-long-only"`).
Real-market shorting fails closed with ``UNVERIFIED_EGX_SHORT_RULES`` until primary broker tariffs, official
EGX eligible-ISIN lists, commercial launch evidence, and an explicit owner Rule 7 amendment exist.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Mapping, Sequence

from egxlab import contracts as C
from egxlab.contracts import content_hash

HOME_SHORT_PREFIX = "home-short-"
DEFAULT_SHORTING_PROFILE = "short-disabled-long-only"
HYPOTHETICAL_BASIS = "HYPOTHETICAL_COMPETITION_SHORTING"
ALLOWED_SHORT_BASES = frozenset({"LONG_ONLY_DISABLED", HYPOTHETICAL_BASIS})
ALLOWED_SHORT_STRATEGIES = frozenset({"pairs", "factors", "hedge"})
SHORT_KEYS = (
    "label",
    "enabled",
    "basis",
    "effective_from",
    "annual_borrow_bps",
    "short_rebate_bps_annual",
    "locate_fee_egp",
    "initial_cash_margin_pct",
    "maintenance_coverage_pct",
    "cure_days",
    "max_short_exposure_pct",
    "max_single_position_pct",
    "uptick_rule_required",
    "dividend_in_lieu_multiplier",
    "eligible_strategies",
)
_HOME_SHORT_ID_RE = re.compile(r"^home-short-[a-z0-9][a-z0-9.-]{0,40}$")
_SHIPPED_SHORT_ID_RE = re.compile(r"^short-[a-z0-9][a-z0-9.-]{0,45}$")
_DAYS_IN_YEAR = Decimal("365")
_HUNDRED = Decimal("100")
_TEN_THOUSAND = Decimal("10000")


class ShortingRefused(ValueError):
    """Raised when shorting parameters, strategy eligibility, margin, borrow terms, or real-market gates fail."""


def _dec(name: str, raw: Any, *, min_value: Decimal = Decimal("0"), max_value: Decimal | None = None) -> Decimal:
    if isinstance(raw, bool) or raw is None:
        raise ShortingRefused(f"{name} must be a decimal number, got {raw!r}")
    text = str(raw).strip()
    if not text:
        raise ShortingRefused(f"{name} cannot be blank")
    try:
        d = Decimal(text)
    except InvalidOperation:
        raise ShortingRefused(f"{name} {raw!r} is not a valid decimal number") from None
    if not d.is_finite():
        raise ShortingRefused(f"{name} {raw!r} must be finite")
    if d < min_value:
        raise ShortingRefused(f"{name} must be >= {min_value}, got {d}")
    if max_value is not None and d > max_value:
        raise ShortingRefused(f"{name} must be <= {max_value}, got {d}")
    return d


def _fmt(d: Decimal) -> str:
    return "0" if d == 0 else format(d.normalize(), "f")


def _parse_date(raw: Any) -> date:
    if isinstance(raw, date) and not isinstance(raw, datetime):
        return raw
    if not isinstance(raw, str) or not raw.strip():
        raise ShortingRefused(f"effective_from must be YYYY-MM-DD, got {raw!r}")
    try:
        return date.fromisoformat(raw.strip())
    except ValueError as exc:
        raise ShortingRefused(f"effective_from must be YYYY-MM-DD, got {raw!r}") from exc


def _parse_int(name: str, raw: Any, *, min_value: int, max_value: int) -> int:
    if isinstance(raw, bool):
        raise ShortingRefused(f"{name} must be an integer, not bool")
    try:
        v = int(str(raw).strip()) if isinstance(raw, str) else int(raw)
    except (TypeError, ValueError) as exc:
        raise ShortingRefused(f"{name} must be an integer, got {raw!r}") from exc
    if v < min_value or v > max_value:
        raise ShortingRefused(f"{name} must be in {min_value}..{max_value}, got {v}")
    return v


def _parse_bool(name: str, raw: Any) -> bool:
    if isinstance(raw, bool):
        return raw
    raise ShortingRefused(f"{name} must be a JSON boolean (true/false), got {raw!r}")


@dataclass(frozen=True)
class ShortingProfile:
    """Versioned, dated opt-in competition shorting profile (never real-market authorized)."""

    profile_id: str
    label: str
    enabled: bool
    basis: str
    effective_from: date
    annual_borrow_bps: Decimal | None
    short_rebate_bps_annual: Decimal
    locate_fee_egp: Decimal
    initial_cash_margin_pct: Decimal
    maintenance_coverage_pct: Decimal
    cure_days: int
    max_short_exposure_pct: Decimal
    max_single_position_pct: Decimal
    uptick_rule_required: bool
    dividend_in_lieu_multiplier: Decimal
    eligible_strategies: tuple[str, ...]
    version: str
    provenance: str
    real_market_execution_allowed: bool = False
    rule7_status: str = "UNAMENDED_WORKER_RULE_7_REAL_BLOCKED"

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "ShortingProfile":
        pid = str(raw.get("profile_id") or "").strip()
        if not (_HOME_SHORT_ID_RE.fullmatch(pid) or _SHIPPED_SHORT_ID_RE.fullmatch(pid)):
            raise ShortingRefused(f"invalid shorting profile_id {pid!r}")
        if raw.get("real_market_execution_allowed") is True:
            raise ShortingRefused(
                "UNVERIFIED_EGX_SHORT_RULES: real_market_execution_allowed cannot be enabled without verified "
                "broker schedules, official EGX eligible ISINs, commercial go-live date, and owner Rule 7 amendment"
            )
        label = str(raw.get("label") or "").strip()
        if not label or len(label) > 200:
            raise ShortingRefused("label must be 1..200 characters")
        enabled = _parse_bool("enabled", raw.get("enabled", False))
        basis = str(raw.get("basis") or (HYPOTHETICAL_BASIS if enabled else "LONG_ONLY_DISABLED")).strip().upper()
        if basis not in ALLOWED_SHORT_BASES:
            raise ShortingRefused(
                f"basis must be one of {sorted(ALLOWED_SHORT_BASES)}, got {basis!r}; verified real-market claims refused"
            )
        if not enabled:
            basis = "LONG_ONLY_DISABLED"
        borrow_raw = raw.get("annual_borrow_bps")
        if enabled and (borrow_raw is None or str(borrow_raw).strip() == ""):
            raise ShortingRefused("MISSING_BORROW_ASSUMPTION: enabled shorting profile must state annual_borrow_bps")
        borrow_bps = _dec("annual_borrow_bps", borrow_raw, max_value=Decimal("10000")) if borrow_raw is not None else None
        rebate_bps = _dec("short_rebate_bps_annual", raw.get("short_rebate_bps_annual", "0"), max_value=Decimal("5000"))
        if borrow_bps is not None and rebate_bps > borrow_bps:
            raise ShortingRefused("short_rebate_bps_annual cannot exceed annual_borrow_bps")
        init_margin = _dec("initial_cash_margin_pct", raw.get("initial_cash_margin_pct", "50"), min_value=Decimal("0"), max_value=Decimal("200"))
        maint_cov = _dec("maintenance_coverage_pct", raw.get("maintenance_coverage_pct", "140"), min_value=Decimal("100"), max_value=Decimal("300"))
        if enabled and (_HUNDRED + init_margin) <= maint_cov:
            raise ShortingRefused(
                f"initial total coverage (100% + {init_margin}%) must exceed maintenance_coverage_pct ({maint_cov}%)"
            )
        strats_raw = raw.get("eligible_strategies") if enabled else ()
        strats = tuple(dict.fromkeys(str(s).strip() for s in (strats_raw or ()) if str(s).strip()))
        if enabled:
            bad = [s for s in strats if s not in ALLOWED_SHORT_STRATEGIES]
            if bad or not strats:
                raise ShortingRefused(
                    f"eligible_strategies must be a non-empty subset of {sorted(ALLOWED_SHORT_STRATEGIES)}, got {list(strats)}"
                )
        max_exp = _dec("max_short_exposure_pct", raw.get("max_short_exposure_pct", "0" if not enabled else "30"), max_value=Decimal("100"))
        max_single = _dec("max_single_position_pct", raw.get("max_single_position_pct", "0" if not enabled else "10"), max_value=Decimal("100"))
        if max_single > max_exp and enabled:
            raise ShortingRefused("max_single_position_pct cannot exceed max_short_exposure_pct")
        return cls(
            profile_id=pid,
            label=label,
            enabled=enabled,
            basis=basis,
            effective_from=_parse_date(raw.get("effective_from", "2026-11-01")),
            annual_borrow_bps=borrow_bps,
            short_rebate_bps_annual=rebate_bps,
            locate_fee_egp=_dec("locate_fee_egp", raw.get("locate_fee_egp", "0"), max_value=Decimal("100000")),
            initial_cash_margin_pct=init_margin,
            maintenance_coverage_pct=maint_cov,
            cure_days=_parse_int("cure_days", raw.get("cure_days", 2), min_value=0, max_value=10),
            max_short_exposure_pct=max_exp,
            max_single_position_pct=max_single,
            uptick_rule_required=_parse_bool("uptick_rule_required", raw.get("uptick_rule_required", True)),
            dividend_in_lieu_multiplier=_dec("dividend_in_lieu_multiplier", raw.get("dividend_in_lieu_multiplier", "1"), min_value=Decimal("1"), max_value=Decimal("2")),
            eligible_strategies=strats,
            version=str(raw.get("version") or "1").strip(),
            provenance=str(raw.get("provenance") or "Opt-in hypothetical competition shorting scenario").strip(),
            real_market_execution_allowed=False,
        )

    def describe(self) -> dict[str, Any]:
        return {
            "profile_id": self.profile_id,
            "label": self.label,
            "enabled": self.enabled,
            "basis": self.basis,
            "effective_from": self.effective_from.isoformat(),
            "annual_borrow_bps": _fmt(self.annual_borrow_bps) if self.annual_borrow_bps is not None else None,
            "short_rebate_bps_annual": _fmt(self.short_rebate_bps_annual),
            "locate_fee_egp": _fmt(self.locate_fee_egp),
            "initial_cash_margin_pct": _fmt(self.initial_cash_margin_pct),
            "maintenance_coverage_pct": _fmt(self.maintenance_coverage_pct),
            "cure_days": self.cure_days,
            "max_short_exposure_pct": _fmt(self.max_short_exposure_pct),
            "max_single_position_pct": _fmt(self.max_single_position_pct),
            "uptick_rule_required": self.uptick_rule_required,
            "dividend_in_lieu_multiplier": _fmt(self.dividend_in_lieu_multiplier),
            "eligible_strategies": list(self.eligible_strategies),
            "version": self.version,
            "real_market_execution_allowed": False,
            "rule7_status": self.rule7_status,
            "provenance": self.provenance,
        }

    def identity(self) -> str:
        return f"{self.profile_id}@{content_hash(self.describe())[:16]}"


_SHIPPED_SHORT_SPECS: tuple[dict[str, Any], ...] = (
    {
        "profile_id": "short-disabled-long-only",
        "label": "Long-only baseline (short selling disabled)",
        "enabled": False,
        "basis": "LONG_ONLY_DISABLED",
        "effective_from": "2023-09-25",
        "annual_borrow_bps": None,
        "short_rebate_bps_annual": "0",
        "locate_fee_egp": "0",
        "initial_cash_margin_pct": "0",
        "maintenance_coverage_pct": "100",
        "cure_days": 0,
        "max_short_exposure_pct": "0",
        "max_single_position_pct": "0",
        "uptick_rule_required": True,
        "dividend_in_lieu_multiplier": "1",
        "eligible_strategies": [],
        "version": "1",
        "provenance": "Default long-only baseline enforcing Rule 7 across all default execution and scorecard paths.",
    },
    {
        "profile_id": "short-competition-fra155",
        "label": "HYPOTHETICAL COMPETITION: FRA 155/2026 structure (50% margin, 140% call, 350 bps borrow)",
        "enabled": True,
        "basis": HYPOTHETICAL_BASIS,
        "effective_from": "2026-11-01",
        "annual_borrow_bps": "350",
        "short_rebate_bps_annual": "0",
        "locate_fee_egp": "25",
        "initial_cash_margin_pct": "50",
        "maintenance_coverage_pct": "140",
        "cure_days": 2,
        "max_short_exposure_pct": "30",
        "max_single_position_pct": "10",
        "uptick_rule_required": True,
        "dividend_in_lieu_multiplier": "1",
        "eligible_strategies": ["pairs", "factors", "hedge"],
        "version": "1",
        "provenance": (
            "Structure as reported in secondary summaries for FRA Decision 155/2026 (unarchived; 50% cash margin -> 150% "
            "coverage, 140% margin call, 2-session cure window, uptick test, dividend-in-lieu) paired with HYPOTHETICAL "
            "350 bps annual borrow & EGP 25 locate cost. Official FRA/Gazette texts, broker tariffs, commercial launch date, "
            "and eligible EGX ISINs remain UNVERIFIED."
        ),
    },
)


def shipped_shorting_profiles() -> dict[str, ShortingProfile]:
    return {s["profile_id"]: ShortingProfile.from_dict(s) for s in _SHIPPED_SHORT_SPECS}


class UserShortingProfile(C.Record):
    record_id: str
    profile_id: str
    version: int
    saved_at: datetime
    origin: C.Origin = C.Origin.MANUAL
    definition: dict[str, Any]


def _home_short_profile(rec: UserShortingProfile) -> ShortingProfile:
    d = dict(rec.definition)
    enabled = _parse_bool("enabled", d.get("enabled", False))
    prefix = HYPOTHETICAL_BASIS if enabled else "LONG_ONLY_DISABLED"
    label = str(d.get("label") or "").strip()
    if not label.upper().startswith("HYPOTHETICAL") and enabled:
        label = f"HYPOTHETICAL: {label}"
    return ShortingProfile.from_dict({
        **d,
        "profile_id": rec.profile_id,
        "label": label,
        "basis": prefix,
        "version": str(rec.version),
        "provenance": (
            f"Owner-entered opt-in shorting scenario (version {rec.version}, saved {rec.saved_at.isoformat()}); "
            "hypothetical competition assumption only, blocked from real-market execution."
        ),
    })


def home_shorting_versions(store: Any, profile_id: str) -> list[UserShortingProfile]:
    return sorted(
        (r for r in store.query(UserShortingProfile) if r.profile_id == profile_id),
        key=lambda r: r.version,
    )


class _PinnedHomeShortingProfiles:
    def __init__(self, store: Any) -> None:
        self._store = store
        self._rows = tuple(store.query(UserShortingProfile))

    def query(self, cls: Any, **kw: Any) -> list[Any]:
        if cls is UserShortingProfile and not kw:
            return list(self._rows)
        return self._store.query(cls, **kw)

    def __getattr__(self, name: str) -> Any:
        if name.startswith("_"):
            raise AttributeError(name)
        return getattr(self._store, name)


def pin_home_shorting_profiles(store: Any) -> Any:
    if store is None or isinstance(store, _PinnedHomeShortingProfiles):
        return store
    return _PinnedHomeShortingProfiles(store)


def load_shorting_profiles(store: Any = None) -> dict[str, ShortingProfile]:
    out = dict(shipped_shorting_profiles())
    if store is not None:
        latest: dict[str, UserShortingProfile] = {}
        for r in store.query(UserShortingProfile):
            if r.profile_id not in latest or r.version > latest[r.profile_id].version:
                latest[r.profile_id] = r
        out.update({pid: _home_short_profile(r) for pid, r in latest.items()})
    return out


def get_shorting_profile(profile_id: str, *, store: Any = None) -> ShortingProfile:
    if profile_id.startswith(HOME_SHORT_PREFIX) and store is None:
        raise ShortingRefused(f"shorting profile {profile_id!r} belongs to one home store; pass store")
    profiles = load_shorting_profiles(store=store)
    if profile_id not in profiles:
        raise ShortingRefused(f"unknown shorting profile {profile_id!r}")
    return profiles[profile_id]


def save_user_shorting_profile(
    store: Any,
    definition: Mapping[str, Any],
    *,
    saved_at: datetime,
) -> tuple[UserShortingProfile, bool]:
    if saved_at.utcoffset() is None:
        raise ValueError("saved_at must be timezone-aware")
    pid = str(definition.get("profile_id") or "").strip()
    if not _HOME_SHORT_ID_RE.fullmatch(pid):
        raise ShortingRefused(f"home shorting id must start with {HOME_SHORT_PREFIX!r} (<= 52 chars), got {pid!r}")
    if pid in shipped_shorting_profiles():
        raise ShortingRefused(f"{pid} is a shipped profile and cannot be overwritten")
    unknown = sorted(set(definition) - set(SHORT_KEYS) - {"profile_id"})
    if unknown:
        raise ShortingRefused(f"unknown field(s): {', '.join(unknown)}")
    candidate = ShortingProfile.from_dict({**definition, "profile_id": pid, "version": "1"})
    norm = {k: candidate.describe()[k] for k in SHORT_KEYS}
    versions = home_shorting_versions(store, pid)
    if versions and versions[-1].definition == norm:
        return versions[-1], False
    version = versions[-1].version + 1 if versions else 1
    rec = UserShortingProfile(
        record_id=f"{pid}@v{version}",
        profile_id=pid,
        version=version,
        saved_at=saved_at,
        definition=norm,
    )
    _home_short_profile(rec)
    with store.tx():
        store.put(rec, id_field="record_id")
    return rec, True


def assert_real_market_short_allowed(profile: ShortingProfile) -> None:
    """Fail closed against real EGX execution regardless of profile settings until Rule 7 and live evidence gate pass."""
    if not profile.enabled:
        return
    raise ShortingRefused(
        f"UNVERIFIED_EGX_SHORT_RULES: shorting profile {profile.profile_id!r} is hypothetical competition research "
        "only; real-market execution is blocked (Rule 7 unamended, live commercial go-live, official eligible ISIN list, "
        "and primary broker tariffs remain unverified)."
    )


def simulate_short_backtest(
    profile: ShortingProfile,
    *,
    strategy: str,
    sessions: Sequence[Mapping[str, Any]],
    initial_equity_egp: Decimal | int | float | str = Decimal("100000"),
    mode: str = "competition_hypothetical",
) -> dict[str, Any]:
    """Run deterministic Decimal short-book simulation with segregated proceeds, margin calls, borrow & dividend-in-lieu."""
    if mode not in ("competition_hypothetical", "real"):
        raise ShortingRefused(
            f"UNVERIFIED_EGX_SHORT_RULES: unsupported simulation mode {mode!r}; "
            "only 'competition_hypothetical' (or 'real' with shorting disabled) is permitted"
        )
    if mode == "real":
        assert_real_market_short_allowed(profile)
    strat = strategy.strip()
    if profile.enabled and strat not in profile.eligible_strategies:
        raise ShortingRefused(
            f"INELIGIBLE_STRATEGY: strategy {strat!r} is outside profile {profile.profile_id!r} eligible list "
            f"{list(profile.eligible_strategies)}"
        )
    if profile.enabled and profile.annual_borrow_bps is None:
        raise ShortingRefused("MISSING_BORROW_ASSUMPTION: annual_borrow_bps is required when shorting is enabled")

    equity0 = _dec("initial_equity_egp", initial_equity_egp, min_value=Decimal("1"))
    cash = equity0
    locked_proceeds = Decimal("0")
    posted_margin = Decimal("0")
    shares = Decimal("0")
    cum_borrow = Decimal("0")
    cum_locate = Decimal("0")
    cum_dividends = Decimal("0")
    call_days = 0
    margin_calls = 0
    forced_covers = 0
    uptick_blocks = 0
    margin_insufficient_blocks = 0
    prev_date: date | None = None
    ledger_rows: list[dict[str, Any]] = []

    for row in sessions:
        sdate = _parse_date(row["session_date"])
        if prev_date is not None and sdate <= prev_date:
            raise ShortingRefused(f"sessions must strictly advance chronologically: {sdate} <= {prev_date}")
        px = _dec("close_price", row["close_price"], min_value=Decimal("0.0001"))
        dps = _dec("dividend_per_share", row.get("dividend_per_share", "0"))
        target_w = _dec("target_short_weight", row.get("target_short_weight", "0"), max_value=Decimal("1"))
        prior_tick_up = bool(row.get("prior_tick_up", True))
        force_recall = bool(row.get("force_recall", False))
        unfunded_call_today = False

        # 1. Daily holding accruals & mark-to-market before rebalance
        if shares > 0 and prev_date is not None:
            days = (sdate - prev_date).days
            liability = shares * px
            if profile.annual_borrow_bps is not None:
                net_rate = profile.annual_borrow_bps - profile.short_rebate_bps_annual
                borrow_fee = (liability * net_rate / _TEN_THOUSAND) * Decimal(days) / _DAYS_IN_YEAR
                cash -= borrow_fee
                cum_borrow += borrow_fee
            if dps > 0:
                div_due = shares * dps * profile.dividend_in_lieu_multiplier
                cash -= div_due
                cum_dividends += div_due
            collateral = locked_proceeds + posted_margin
            cov_pct = (collateral / liability) * _HUNDRED
            if cov_pct < profile.maintenance_coverage_pct:
                margin_calls += 1
                required_coll = liability * (_HUNDRED + profile.initial_cash_margin_pct) / _HUNDRED
                deficit = required_coll - collateral
                if cash >= deficit and deficit > 0:
                    cash -= deficit
                    posted_margin += deficit
                    call_days = 0
                else:
                    unfunded_call_today = True
                    call_days += 1
            else:
                call_days = 0

        # Forced cover due to unresolved margin call exceeding cure_days trading sessions or explicit recall
        recalled_now = shares > 0 and (
            force_recall
            or (unfunded_call_today and profile.cure_days == 0)
            or (call_days > profile.cure_days)
        )
        if recalled_now:
            cover_cost = shares * px
            cash += locked_proceeds + posted_margin - cover_cost
            locked_proceeds = Decimal("0")
            posted_margin = Decimal("0")
            shares = Decimal("0")
            call_days = 0
            forced_covers += 1

        # 2. Target short exposure rebalance (strictly 0 when disabled or not yet effective)
        equity_now = cash + locked_proceeds + posted_margin - (shares * px)
        effective_allowed = profile.enabled and sdate >= profile.effective_from and not recalled_now
        # Single-name simulation enforces min(total_exposure_cap, single_name_cap).
        max_w = min(profile.max_short_exposure_pct, profile.max_single_position_pct) / _HUNDRED
        eff_w = min(target_w, max_w) if effective_allowed else Decimal("0")
        desired_notional = max(Decimal("0"), equity_now * eff_w)
        desired_shares = desired_notional / px

        if desired_shares < shares:
            close_shares = shares - desired_shares
            frac = close_shares / shares
            released_proceeds = locked_proceeds * frac
            released_margin = posted_margin * frac
            cover_cost = close_shares * px
            locked_proceeds -= released_proceeds
            posted_margin -= released_margin
            cash += released_proceeds + released_margin - cover_cost
            shares = desired_shares
        elif desired_shares > shares:
            if call_days > 0:
                margin_insufficient_blocks += 1
            elif profile.uptick_rule_required and not prior_tick_up:
                uptick_blocks += 1
            else:
                add_shares = desired_shares - shares
                add_notional = add_shares * px
                margin_req = add_notional * profile.initial_cash_margin_pct / _HUNDRED
                locate = profile.locate_fee_egp
                if cash >= margin_req + locate:
                    cash -= margin_req + locate
                    cum_locate += locate
                    posted_margin += margin_req
                    locked_proceeds += add_notional
                    shares = desired_shares
                else:
                    margin_insufficient_blocks += 1

        equity_end = cash + locked_proceeds + posted_margin - (shares * px)
        ledger_rows.append({
            "session_date": sdate.isoformat(),
            "close_price": _fmt(px),
            "short_shares": _fmt(shares),
            "unencumbered_cash": _fmt(cash),
            "locked_proceeds": _fmt(locked_proceeds),
            "posted_margin": _fmt(posted_margin),
            "equity_egp": _fmt(equity_end),
        })
        prev_date = sdate

    final_eq = cash + locked_proceeds + posted_margin - (shares * _dec("close_price", sessions[-1]["close_price"])) if sessions else equity0
    net_ret = (final_eq - equity0) / equity0
    total_frictions = cum_borrow + cum_locate + cum_dividends
    gross_eq = final_eq + total_frictions
    gross_ret = (gross_eq - equity0) / equity0
    return {
        "evidence_status": profile.basis,
        "real_market_execution_allowed": False,
        "profile_id": profile.profile_id,
        "profile_identity": profile.identity(),
        "strategy": strat,
        "initial_equity_egp": _fmt(equity0),
        "final_equity_egp": _fmt(final_eq),
        "gross_return": float(gross_ret),
        "net_return": float(net_ret),
        "borrow_cost_egp": _fmt(cum_borrow),
        "locate_cost_egp": _fmt(cum_locate),
        "dividend_in_lieu_egp": _fmt(cum_dividends),
        "margin_calls": margin_calls,
        "forced_covers": forced_covers,
        "uptick_blocks": uptick_blocks,
        "margin_insufficient_blocks": margin_insufficient_blocks,
        "modelling_caveats": [
            "No bankruptcy floor: cash and equity may go negative across large gap moves.",
            "Borrow fee accrues on end-of-period close price over elapsed calendar days.",
            "cure_days counts consecutive trading sessions with an unfunded margin call.",
            "Summary returns are emitted as float converted from internal Decimal calculations.",
            "Reported FRA 2%/5% investor and 40% free-float lending pool caps are not modeled here.",
        ],
        "ledger": ledger_rows,
    }


def compare_long_only_vs_short(
    short_profile: ShortingProfile,
    *,
    strategy: str,
    sessions: Sequence[Mapping[str, Any]],
    initial_equity_egp: Decimal | int | float | str = Decimal("100000"),
) -> dict[str, Any]:
    """Compare identical sessions under a no-short (flat cash) baseline vs opt-in hypothetical shorting."""
    long_only = shipped_shorting_profiles()[DEFAULT_SHORTING_PROFILE]
    baseline = simulate_short_backtest(
        long_only,
        strategy=strategy,
        sessions=sessions,
        initial_equity_egp=initial_equity_egp,
    )
    short_run = simulate_short_backtest(
        short_profile,
        strategy=strategy,
        sessions=sessions,
        initial_equity_egp=initial_equity_egp,
    )
    return {
        "evidence_status": HYPOTHETICAL_BASIS,
        "real_market_execution_allowed": False,
        "baseline_kind": "FLAT_CASH_NO_SHORT",
        "note": (
            "Side-by-side comparison under identical inputs against a no-short (flat cash, 0% return) baseline; "
            "no long equity leg is modeled. Shorting leg uses hypothetical competition assumptions and does not "
            "authorize real EGX short trades."
        ),
        "long_only": baseline,
        "short_enabled": short_run,
        "net_return_diff": short_run["net_return"] - baseline["net_return"],
    }


def scorecard_short_preview(
    profile: ShortingProfile,
    *,
    strategy: str,
    sessions: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Compute a scorecard preview tagged HYPOTHETICAL_COMPETITION_SHORTING (never real-market promoted)."""
    res = simulate_short_backtest(profile, strategy=strategy, sessions=sessions)
    return {
        "scorecard_kind": "short_preview",
        "evidence_status": res["evidence_status"],
        "real_market_execution_allowed": False,
        "forward_ready": False,
        "profile_identity": res["profile_identity"],
        "strategy": strategy,
        "net_return": res["net_return"],
        "forced_covers": res["forced_covers"],
    }


COMPETITION_SHORTING_RULES: dict[str, Any] = {
    "competition_allowed_hypothetical": True,
    "real_market_execution_allowed": False,
    "reference_framework": "FRA Decision 155/2026 secondary summary (unverified primary text)",
    "required_initial_cash_margin_pct": Decimal("50"),
    "required_maintenance_coverage_pct": Decimal("140"),
    "max_short_exposure_pct": Decimal("30"),
    "max_single_position_pct": Decimal("10"),
    "uptick_rule_required": True,
    "borrow_required": True,
}


@dataclass(frozen=True)
class ShortEligibilityDecision:
    symbol: str
    strategy: str
    mode: str
    eligible: bool
    reasons: tuple[str, ...]
    annual_borrow_bps: str | None
    locate_fee_egp: str
    initial_cash_margin_pct: str
    maintenance_coverage_pct: str
    real_market_execution_allowed: bool
    evidence_status: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "strategy": self.strategy,
            "mode": self.mode,
            "eligible": self.eligible,
            "reasons": list(self.reasons),
            "annual_borrow_bps": self.annual_borrow_bps,
            "locate_fee_egp": self.locate_fee_egp,
            "initial_cash_margin_pct": self.initial_cash_margin_pct,
            "maintenance_coverage_pct": self.maintenance_coverage_pct,
            "real_market_execution_allowed": self.real_market_execution_allowed,
            "evidence_status": self.evidence_status,
        }


def assess_short_eligibility(
    symbol: str,
    profile: ShortingProfile,
    *,
    strategy: str,
    mode: str = "competition_hypothetical",
    security_shortable: bool | None = None,
    borrow_available: bool = True,
    eligible_universe: frozenset[str] | set[str] | None = None,
) -> ShortEligibilityDecision:
    """Reconcile short-selling eligibility, configurable borrow/locate terms, and Rule 7 gates for a symbol."""
    sym = str(symbol or "").strip().upper()
    strat = str(strategy or "").strip()
    reasons: list[str] = []
    if not sym:
        reasons.append("INVALID_SYMBOL")
    if mode == "real":
        if profile.enabled:
            reasons.append("UNVERIFIED_EGX_SHORT_RULES")
    elif mode != "competition_hypothetical":
        reasons.append("UNSUPPORTED_MODE")

    if not profile.enabled:
        reasons.append("SHORTING_DISABLED_LONG_ONLY")
    else:
        if strat not in profile.eligible_strategies:
            reasons.append("INELIGIBLE_STRATEGY")
        if profile.annual_borrow_bps is None:
            reasons.append("MISSING_BORROW_ASSUMPTION")
        if not borrow_available:
            reasons.append("BORROW_UNAVAILABLE")
        if security_shortable is False:
            reasons.append("SECURITY_NOT_SHORTABLE")
        elif eligible_universe is not None and sym not in {s.strip().upper() for s in eligible_universe}:
            reasons.append("NOT_IN_ELIGIBLE_SHORT_UNIVERSE")

    if profile.real_market_execution_allowed:
        reasons.append("UNVERIFIED_EGX_SHORT_RULES")
    return ShortEligibilityDecision(
        symbol=sym,
        strategy=strat,
        mode=mode,
        eligible=len(reasons) == 0,
        reasons=tuple(reasons),
        annual_borrow_bps=_fmt(profile.annual_borrow_bps) if profile.annual_borrow_bps is not None else None,
        locate_fee_egp=_fmt(profile.locate_fee_egp),
        initial_cash_margin_pct=_fmt(profile.initial_cash_margin_pct),
        maintenance_coverage_pct=_fmt(profile.maintenance_coverage_pct),
        real_market_execution_allowed=bool(profile.real_market_execution_allowed),
        evidence_status=profile.basis,
    )


def reconcile_shorting_profile(
    profile: ShortingProfile,
    *,
    competition_rules: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Verify whether a ShortingProfile satisfies competition requirements and market-rule guardrails."""
    rules = dict(COMPETITION_SHORTING_RULES)
    if competition_rules:
        rules.update(competition_rules)
    findings: list[str] = []
    if profile.real_market_execution_allowed:
        findings.append("REAL_MARKET_SHORTING_UNVERIFIED")
    if profile.enabled:
        if not bool(rules.get("competition_allowed_hypothetical", True)):
            findings.append("COMPETITION_SHORTING_NOT_PERMITTED")
        if profile.annual_borrow_bps is None or profile.annual_borrow_bps < Decimal("0"):
            findings.append("MISSING_OR_INVALID_BORROW_COST")
        elif bool(rules.get("borrow_required", True)) and profile.annual_borrow_bps <= Decimal("0"):
            findings.append("BORROW_COST_MUST_BE_POSITIVE")
        if profile.initial_cash_margin_pct < Decimal(str(rules["required_initial_cash_margin_pct"])):
            findings.append("INITIAL_MARGIN_BELOW_RULE_MINIMUM")
        if profile.maintenance_coverage_pct < Decimal(str(rules["required_maintenance_coverage_pct"])):
            findings.append("MAINTENANCE_MARGIN_BELOW_RULE_MINIMUM")
        if profile.max_short_exposure_pct > Decimal(str(rules["max_short_exposure_pct"])):
            findings.append("GROSS_SHORT_EXPOSURE_EXCEEDS_CAP")
        if profile.max_single_position_pct > Decimal(str(rules["max_single_position_pct"])):
            findings.append("SINGLE_NAME_SHORT_EXCEEDS_CAP")
        if bool(rules["uptick_rule_required"]) and not profile.uptick_rule_required:
            findings.append("UPTICK_RULE_DISABLED")
    return {
        "profile_id": profile.profile_id,
        "enabled": profile.enabled,
        "evidence_status": profile.basis,
        "real_market_execution_allowed": bool(profile.real_market_execution_allowed),
        "competition_compliant": len(findings) == 0,
        "findings": findings,
        "borrow_cost_bps": _fmt(profile.annual_borrow_bps) if profile.annual_borrow_bps is not None else None,
        "locate_fee_egp": _fmt(profile.locate_fee_egp),
    }


__all__ = [
    "ALLOWED_SHORT_BASES",
    "ALLOWED_SHORT_STRATEGIES",
    "COMPETITION_SHORTING_RULES",
    "DEFAULT_SHORTING_PROFILE",
    "HOME_SHORT_PREFIX",
    "HYPOTHETICAL_BASIS",
    "ShortEligibilityDecision",
    "ShortingProfile",
    "ShortingRefused",
    "UserShortingProfile",
    "assess_short_eligibility",
    "assert_real_market_short_allowed",
    "compare_long_only_vs_short",
    "get_shorting_profile",
    "home_shorting_versions",
    "load_shorting_profiles",
    "pin_home_shorting_profiles",
    "reconcile_shorting_profile",
    "save_user_shorting_profile",
    "scorecard_short_preview",
    "shipped_shorting_profiles",
    "simulate_short_backtest",
]
