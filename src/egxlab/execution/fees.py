"""Fee profiles: the one place research, replay, sizing and daily reports get modeled order fees from.

``Settings.cost_profile`` (default ``owner-flat-egp2``) names a profile in ``config/fee_profiles.json``:

* ``flat_per_order`` (:class:`FlatOrderFee`): a fixed amount per executed order ID, buy or sell. Charged once
  per order however many partial fills it has (the whole charge is attributed to the first execution); an
  order with no execution costs 0; a replacement order with a new ID is a new order. Every other fee is an
  explicit modeling exclusion, never evidence of a zero charge. Status ``OWNER_MODEL``: provenance is the
  owner's instruction, not a VERIFIED tariff, so no rule evidence is required or fabricated.
* ``rule_schedule`` (:class:`RuleScheduleFee`): the RuleBook fee schedule, with the profile's mandatory
  obligations passed as ``required`` (a missing mandatory component blocks in strict mode) and the context
  attributes it needs (e.g. broker, plan) checked before any rule lookup.

Both return the RuleBook's :class:`OrderCostBreakdown` / :class:`CostBreakdown`, so callers book them the same
way. Profiles change modeled fees only: spread, slippage, liquidity, partial fills, settlement and corporate
actions stay in the execution simulation, and fees already entered in the ACTUAL ledger are never rewritten.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable, Literal, Mapping, Protocol, Sequence

from egxlab import contracts as C
from egxlab.config import ROOT
from egxlab.execution.rules import (COST_RULES, LAB_SCOPE, ZERO, CostBreakdown, CostLine, D, Execution, ExecutionCost,
                                    OrderCostBreakdown, RuleBook, TradeContext, UnknownRule)

PROFILES_PATH = ROOT / "config" / "fee_profiles.json"
DEFAULT_PROFILE = "owner-flat-egp2"
OWNER_MODEL = "OWNER_MODEL"
RESULT_BASIS = "after modeled fees"
FEE_KEYS = ("rate", "buy_rate", "sell_rate", "fixed", "min", "max")


class CostProfileError(ValueError):
    """Unknown or malformed fee profile (a configuration error, never silently defaulted)."""


@dataclass(frozen=True)
class FeeProfile:
    profile_id: str
    kind: Literal["flat_per_order", "rule_schedule", "scenario"]
    status: str
    label: str
    result_basis: str = RESULT_BASIS
    currency: str | None = None
    fixed_per_order: Decimal | None = None
    required: tuple[str, ...] = ()
    requires_context: tuple[str, ...] = ()
    excluded: tuple[str, ...] = ()
    provenance: str = ""
    # scenario kind only (None elsewhere, and absent from describe() for the other kinds so their identity is unchanged)
    version: str | None = None
    effective_from: date | None = None
    buy_rate: Decimal | None = None             # fraction of executed trade value (0.011 = 1.1 %)
    sell_rate: Decimal | None = None
    min_per_order: Decimal | None = None
    max_per_order: Decimal | None = None

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "FeeProfile":
        kind = d.get("kind")
        if kind not in ("flat_per_order", "rule_schedule", "scenario"):
            raise CostProfileError(f"fee profile {d.get('profile_id')!r}: unknown kind {kind!r}")
        pid = d.get("profile_id")

        def dec(key: str) -> Decimal | None:
            v = d.get(key)
            if v is None:
                return None
            try:
                x = Decimal(str(v))
            except InvalidOperation:
                raise CostProfileError(f"fee profile {pid}: {key} {v!r} is not a decimal number") from None
            if not x.is_finite():
                raise CostProfileError(f"fee profile {pid}: {key} {v!r} is not finite")
            return x

        eff = d.get("effective_from")
        if eff is not None:
            try:
                eff = date.fromisoformat(str(eff))
            except ValueError:
                raise CostProfileError(f"fee profile {pid}: effective_from {eff!r} is not an ISO date") from None
        p = cls(profile_id=str(d["profile_id"]), kind=kind, status=str(d["status"]), label=str(d["label"]),
                result_basis=str(d.get("result_basis", RESULT_BASIS)), currency=d.get("currency"),
                fixed_per_order=dec("fixed_per_order"),
                required=tuple(d.get("required", ())), requires_context=tuple(d.get("requires_context", ())),
                excluded=tuple(d.get("excluded", ())), provenance=str(d.get("provenance", "")),
                **({} if kind != "scenario" else dict(
                    version=None if d.get("version") is None else str(d["version"]), effective_from=eff,
                    buy_rate=dec("buy_rate"), sell_rate=dec("sell_rate"), min_per_order=dec("min_per_order"),
                    max_per_order=dec("max_per_order"))))
        if kind == "scenario":
            _check_scenario(p)
        if kind == "flat_per_order":
            if p.fixed_per_order is None or p.fixed_per_order < 0 or not p.currency:
                raise CostProfileError(f"fee profile {p.profile_id}: flat_per_order needs currency and fixed_per_order >= 0")
            if p.status == C.Verification.VERIFIED.value:
                raise CostProfileError(f"fee profile {p.profile_id}: an owner model is never a VERIFIED tariff")
        bad = [k for k in p.requires_context if k not in ("market", "segment", "instrument", "currency", "broker", "plan")]
        if bad:
            raise CostProfileError(f"fee profile {p.profile_id}: unknown context attribute(s) {bad}")
        return p

    def describe(self) -> dict[str, Any]:
        """What the report shows about the fee model (hashed by ``definition.cost_identity``: keys for the original
        kinds must not change)."""
        out = {"profile_id": self.profile_id, "kind": self.kind, "status": self.status, "label": self.label,
               "result_basis": self.result_basis, "currency": self.currency,
               "fixed_per_order": None if self.fixed_per_order is None else str(self.fixed_per_order),
               "required": list(self.required), "excluded": list(self.excluded), "provenance": self.provenance}
        if self.kind == "scenario":
            s = lambda v: None if v is None else str(v)  # noqa: E731
            out.update({"version": self.version, "effective_from": self.effective_from.isoformat(),
                        "buy_rate": s(self.buy_rate), "sell_rate": s(self.sell_rate),
                        "min_per_order": s(self.min_per_order), "max_per_order": s(self.max_per_order),
                        "formula": SCENARIO_FORMULA, "units": {
                            "fixed_per_order": f"{self.currency} per executed order ID",
                            "buy_rate": "fraction of executed trade value on BUY orders (0.011 = 1.1 %)",
                            "sell_rate": "fraction of executed trade value on SELL orders (0.011 = 1.1 %)",
                            "min_per_order": f"{self.currency} per executed order ID (floor)",
                            "max_per_order": f"{self.currency} per executed order ID (cap)"}})
        return out


SCENARIO = "SCENARIO"
SCENARIO_FORMULA = ("per executed order ID: min(max(fixed + rate[side] x executed value, minimum), maximum); "
                    "an order with no execution costs 0; no rounding is applied")


def _check_scenario(p: FeeProfile) -> None:
    def bad(msg: str) -> CostProfileError:
        return CostProfileError(f"fee profile {p.profile_id}: {msg}")

    if p.status != SCENARIO:
        raise bad(f"a scenario profile's status must be SCENARIO (got {p.status!r}); it is never a verified tariff")
    if not p.currency:
        raise bad("scenario needs a currency")
    if not p.version:
        raise bad("scenario needs a version (each edit is a new version)")
    if p.effective_from is None:
        raise bad("scenario needs an effective_from date")
    for k in ("fixed_per_order", "min_per_order", "max_per_order", "buy_rate", "sell_rate"):
        v = getattr(p, k)
        if v is not None and v < 0:
            raise bad(f"{k} must be >= 0")
    for k in ("buy_rate", "sell_rate"):
        v = getattr(p, k)
        if v is not None and v >= 1:
            raise bad(f"{k} {v} is a fraction of trade value and must be < 1 (0.011 means 1.1 %)")
    if p.max_per_order is not None and p.max_per_order <= 0:
        # a zero cap charges nothing on every order whatever the other terms say (T-061 review): set no cap instead
        raise bad("max_per_order must be above zero when set (leave it unset for no cap)")
    if p.max_per_order is not None and p.max_per_order < (p.min_per_order or ZERO):
        raise bad("max_per_order must be >= min_per_order")


@lru_cache(maxsize=8)
def _load(path: str) -> dict[str, FeeProfile]:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    out: dict[str, FeeProfile] = {}
    for d in raw.get("profiles", []):
        p = FeeProfile.from_dict(d)
        if p.profile_id in out:
            raise CostProfileError(f"duplicate fee profile {p.profile_id}")
        out[p.profile_id] = p
    return out


# ----------------------------------------------------------------------------------------- home profiles (T-060)
# Owner-entered SCENARIO profiles kept in a home's own store: append-only, one record per version, never edited in
# place. They are visible only to a caller that passes that home's store; a caller without it does not know a ``home-``
# id and raises (fail closed), so no run is ever priced with a substitute.
HOME_PREFIX = "home-"
_HOME_ID = re.compile(r"home-[a-z0-9][a-z0-9.-]{0,46}")          # 52 characters at most, as documented
_CURRENCY = re.compile(r"[A-Z]{3}")
_CHARGING_KEYS = ("fixed_per_order", "buy_rate", "sell_rate", "min_per_order")
HOME_KEYS = ("label", "currency", "fixed_per_order", "buy_rate", "sell_rate", "min_per_order", "max_per_order",
             "effective_from", "excluded")


class UserFeeProfile(C.Record):
    record_id: str                       # <profile_id>@v<version>
    profile_id: str
    version: int
    saved_at: datetime
    origin: C.Origin = C.Origin.MANUAL
    definition: dict[str, Any]           # the owner's terms (HOME_KEYS only), as saved


def _home_profile(rec: UserFeeProfile) -> FeeProfile:
    d = dict(rec.definition)
    label = str(d.get("label") or "").strip()
    if not label.upper().startswith("SCENARIO"):
        label = f"SCENARIO: {label}"
    return FeeProfile.from_dict({
        **d, "label": label, "profile_id": rec.profile_id, "kind": "scenario", "status": SCENARIO,
        "version": str(rec.version),
        "provenance": (f"Owner-entered scenario saved in this home (version {rec.version}, saved "
                       f"{rec.saved_at.isoformat()}); an editable assumption, not a verified fee schedule.")})


def home_versions(store: Any, profile_id: str) -> list[UserFeeProfile]:
    """Every saved version of one home profile, oldest first."""
    return sorted((r for r in store.query(UserFeeProfile) if r.profile_id == profile_id), key=lambda r: r.version)


def _home_profiles(store: Any) -> dict[str, FeeProfile]:
    latest: dict[str, UserFeeProfile] = {}
    for r in store.query(UserFeeProfile):
        if r.profile_id not in latest or r.version > latest[r.profile_id].version:
            latest[r.profile_id] = r
    return {pid: _home_profile(r) for pid, r in latest.items()}


class _PinnedHomeProfiles:
    """A store whose saved home fee-profile versions are frozen as first read; every other read passes through. One run
    resolves its profile at several sites (pricing, the recorded description, the cost identity, the rules in force), so
    a save made while it runs must not let them disagree (T-060 review 5)."""

    def __init__(self, store: Any) -> None:
        self._store = store
        self._rows = tuple(store.query(UserFeeProfile))

    def query(self, cls: Any, **kw: Any) -> list[Any]:
        if cls is UserFeeProfile and not kw:
            return list(self._rows)
        return self._store.query(cls, **kw)

    def __getattr__(self, name: str) -> Any:
        if name.startswith("_"):             # never recurse through a half-built copy (copy/pickle skip __init__)
            raise AttributeError(name)
        return getattr(self._store, name)


def pin_home_profiles(store: Any) -> Any:
    """``store`` with its home fee profiles frozen for the rest of one run (idempotent; ``None`` stays ``None``)."""
    return store if store is None or isinstance(store, _PinnedHomeProfiles) else _PinnedHomeProfiles(store)


def _normalise(definition: Mapping[str, Any]) -> dict[str, Any]:
    unknown = sorted(set(definition) - set(HOME_KEYS) - {"profile_id"})
    if unknown:
        raise CostProfileError(f"a home profile takes only {', '.join(HOME_KEYS)}; got {', '.join(unknown)}")
    out: dict[str, Any] = {}
    for k in HOME_KEYS:
        v = definition.get(k)
        if v is None or (isinstance(v, str) and v.strip() == ""):
            continue
        if k == "excluded":
            out[k] = [str(x) for x in v]
        elif k == "currency":
            ccy = str(v).strip().upper()
            if not _CURRENCY.fullmatch(ccy):
                raise CostProfileError(f"currency {v!r} must be a three-letter ISO code such as EGP")
            out[k] = ccy
        elif k in ("label", "effective_from"):
            out[k] = str(v).strip()
        else:
            try:
                d = Decimal(str(v).strip())
            except InvalidOperation:
                raise CostProfileError(f"{k} {v!r} is not a decimal number") from None
            if not d.is_finite():
                raise CostProfileError(f"{k} {v!r} is not a finite decimal number")
            out[k] = "0" if d == 0 else format(d.normalize(), "f")   # plain notation ("10", never "1E+1"); "-0" is "0"
    return out


def save_user_fee_profile(store: Any, definition: Mapping[str, Any], *, saved_at: datetime) -> tuple[UserFeeProfile, bool]:
    """Append a home profile version. Returns (record, new): an identical save returns the latest version unchanged; any
    change appends version n+1. Validated as a SCENARIO profile before anything is written."""
    if saved_at.utcoffset() is None:
        raise ValueError("saved_at must be timezone-aware")
    pid = str(definition.get("profile_id") or "")
    if not _HOME_ID.fullmatch(pid):
        raise CostProfileError(f"a home profile id must look like {HOME_PREFIX}<lowercase letters, digits, '.' or '-'> "
                               f"(at most 52 characters); got {pid!r}")
    if pid in load_profiles():
        raise CostProfileError(f"{pid} is a shipped profile and cannot be replaced from a home")
    norm = _normalise(definition)
    if not norm.get("label"):
        raise CostProfileError("a home profile needs a label that says what it models")
    if not any(Decimal(norm[k]) > 0 for k in _CHARGING_KEYS if k in norm):
        # owner decision pending (T-060 review, ESCALATE): a silent zero-cost model would flatter results
        raise CostProfileError(f"a home profile must set at least one fee term above zero ({', '.join(_CHARGING_KEYS)}); "
                               "a zero-cost profile is not accepted")
    versions = home_versions(store, pid)
    if versions and versions[-1].definition == norm:
        return versions[-1], False
    version = versions[-1].version + 1 if versions else 1
    rec = UserFeeProfile(record_id=f"{pid}@v{version}", profile_id=pid, version=version, saved_at=saved_at, definition=norm)
    _home_profile(rec)                   # raises CostProfileError on any invalid term, before the write
    with store.tx():
        store.put(rec, id_field="record_id")
    return rec, True


def load_profiles(path: str | Path | None = None, store: Any = None) -> dict[str, FeeProfile]:
    """Shipped profiles, plus the latest version of each home profile when the home's ``store`` is given."""
    out = dict(_load(str(path or PROFILES_PATH)))
    if store is not None:
        home = _home_profiles(store)
        clash = sorted(set(home) & set(out))
        if clash:
            raise CostProfileError(f"home profile(s) {', '.join(clash)} collide with shipped profiles")
        out.update(home)
    return out


def get_profile(profile_id: str | None = None, path: str | Path | None = None, store: Any = None) -> FeeProfile:
    pid = profile_id or DEFAULT_PROFILE
    profiles = load_profiles(path, store)
    if pid not in profiles:
        hint = (" (a home profile is visible only with its home's store)" if pid.startswith(HOME_PREFIX) and store is None
                else "")
        raise CostProfileError(f"unknown fee profile {pid!r}{hint} (known: {', '.join(sorted(profiles))})")
    return profiles[pid]


class CostModel(Protocol):
    profile: FeeProfile

    def order_costs(self, side: Literal["BUY", "SELL"], executions: Sequence[Execution], ctx: TradeContext | None = None, *,
                    strict: bool = True, required: Iterable[C.RuleType | str] | None = None,
                    placed_on: date | None = None, intended_notional: Decimal | None = None,
                    closed: bool = False) -> OrderCostBreakdown: ...

    def costs(self, side: Literal["BUY", "SELL"], quantity: Decimal, price: Decimal, on_date: date,
              ctx: TradeContext | None = None, *, strict: bool = True,
              required: Iterable[C.RuleType | str] | None = None) -> CostBreakdown: ...

    def scaled(self, multiplier: float) -> "CostModel": ...


def _executions(side: str, executions: Sequence[Execution]) -> list[tuple[Decimal, Decimal, date]]:
    if side not in ("BUY", "SELL"):
        raise ValueError("side must be BUY or SELL")
    ex = [(D(q), D(p), s) for q, p, s in executions]
    if any(q <= 0 or p < 0 for q, p, _ in ex):
        raise ValueError("execution quantity must be positive and price non-negative")
    return ex


@dataclass(frozen=True)
class FlatOrderFee:
    """``profile.fixed_per_order`` per executed order ID; ``required`` is ignored (other fees are excluded by profile)."""

    profile: FeeProfile
    multiplier: Decimal = Decimal(1)

    @property
    def rule_id(self) -> str:
        return f"fee_profile:{self.profile.profile_id}" + ("" if self.multiplier == 1 else f"*x{self.multiplier}")

    @property
    def component(self) -> str:
        return f"{C.RuleType.COMMISSION.value}:flat_per_order"

    def order_costs(self, side, executions, ctx=None, *, strict=True, required=None, placed_on=None,
                    intended_notional=None, closed=False) -> OrderCostBreakdown:
        ex = _executions(side, executions)
        when = placed_on or (ex[0][2] if ex else date.min)
        ccy = (ctx or LAB_SCOPE).currency
        unknown: tuple[str, ...] = ()
        fee = (self.profile.fixed_per_order or ZERO) * self.multiplier
        if ccy is not None and ccy != self.profile.currency:
            err = UnknownRule(C.RuleType.COMMISSION, when, f"fee profile {self.profile.profile_id} is "
                              f"{self.profile.currency}-denominated; trade currency {ccy}")
            if strict:
                raise err
            unknown, fee = (self.component,), ZERO
        notionals = [q * p for q, p, _ in ex]
        lines: list[CostLine] = []
        execs: list[ExecutionCost] = []
        for k, (q, p, s) in enumerate(ex):     # the whole charge sits on the first execution; later fills add 0
            a = CostLine(self.component, C.RuleType.COMMISSION, self.rule_id, "order", "attribution", fee if k == 0 else ZERO, k)
            execs.append(ExecutionCost(k, q, p, s, notionals[k], (a,)))
        if ex:                                  # no execution, no fee
            lines.append(CostLine(self.component, C.RuleType.COMMISSION, self.rule_id, "order", "charge", fee))
        return OrderCostBreakdown(side, tuple(execs), tuple(lines), (self.rule_id,) if ex else (), unknown,
                                  None if intended_notional is None else D(intended_notional))

    def costs(self, side, quantity, price, on_date, ctx=None, *, strict=True, required=None) -> CostBreakdown:
        ex = [(D(quantity), D(price), on_date)] if quantity > 0 else []
        oc = self.order_costs(side, ex, ctx, strict=strict, placed_on=on_date)
        return CostBreakdown(side, D(quantity), D(price), D(quantity) * D(price), oc.total, ZERO, ZERO,
                             oc.rule_ids, oc.unknown, oc.lines)

    def scaled(self, multiplier: float) -> "FlatOrderFee":
        return replace(self, multiplier=self.multiplier * Decimal(str(multiplier)))


@dataclass(frozen=True)
class ScenarioOrderFee:
    """A SCENARIO profile (an editable assumption, never a verified tariff): per executed order ID,
    ``min(max(fixed + rate[side] x executed value, minimum), maximum)``. Charged once per order however many partial
    fills; each fill is attributed the increase in the order charge it causes, so the parts sum exactly to the charge
    and an earlier fill's part never changes when later fills arrive (replay books fill by fill). A trade before ``effective_from`` or in another currency is an unknown term: it raises in strict mode and
    is listed as unknown and costed at zero otherwise. ``required`` is ignored (other fees are outside the scenario)."""

    profile: FeeProfile
    multiplier: Decimal = Decimal(1)

    @property
    def rule_id(self) -> str:
        p = self.profile
        return f"fee_profile:{p.profile_id}@{p.version}" + ("" if self.multiplier == 1 else f"*x{self.multiplier}")

    @property
    def component(self) -> str:
        return f"{C.RuleType.COMMISSION.value}:scenario"

    def charge(self, side: str, executed_value: Decimal) -> Decimal:
        p = self.profile
        rate = (p.buy_rate if side == "BUY" else p.sell_rate) or ZERO
        fee = max((p.fixed_per_order or ZERO) + rate * executed_value, p.min_per_order or ZERO)
        if p.max_per_order is not None:
            fee = min(fee, p.max_per_order)
        return fee * self.multiplier

    def order_costs(self, side, executions, ctx=None, *, strict=True, required=None, placed_on=None,
                    intended_notional=None, closed=False) -> OrderCostBreakdown:
        ex = _executions(side, executions)
        p = self.profile
        when = placed_on or (min(s for _, _, s in ex) if ex else date.min)
        ccy = (ctx or LAB_SCOPE).currency
        problem = None
        if ex and p.effective_from is not None and min(s for _, _, s in ex) < p.effective_from:
            problem = f"fee profile {p.profile_id}@{p.version} is effective from {p.effective_from}; execution on {when}"
        elif ccy is not None and ccy != p.currency:
            problem = f"fee profile {p.profile_id} is {p.currency}-denominated; trade currency {ccy}"
        notionals = [q * px for q, px, _ in ex]
        total_value = sum(notionals, ZERO)
        unknown: tuple[str, ...] = ()
        fee = self.charge(side, total_value) if ex else ZERO
        if problem is not None:
            if strict:
                raise UnknownRule(C.RuleType.COMMISSION, when, problem)
            unknown, fee = (self.component,), ZERO
        # incremental attribution: fill k carries charge(value through k) - charge(value through k-1). Replay books
        # executions[-1] of the cumulative order at each fill, so earlier parts must not move as fills arrive; the parts
        # telescope to the order charge exactly and are >= 0 because the charge never falls as executed value grows
        shares: list[Decimal] = []
        if problem is None:
            cum, prev = ZERO, ZERO
            for n in notionals:
                cum += n
                now = self.charge(side, cum)
                shares.append(now - prev)
                prev = now
        else:
            shares = [ZERO] * len(notionals)
        execs = [ExecutionCost(k, q, px, s, notionals[k],
                               (CostLine(self.component, C.RuleType.COMMISSION, self.rule_id, "order", "attribution",
                                         shares[k], k),))
                 for k, (q, px, s) in enumerate(ex)]
        lines = ((CostLine(self.component, C.RuleType.COMMISSION, self.rule_id, "order", "charge", fee),) if ex else ())
        return OrderCostBreakdown(side, tuple(execs), lines, (self.rule_id,) if ex else (), unknown,
                                  None if intended_notional is None else D(intended_notional))

    def costs(self, side, quantity, price, on_date, ctx=None, *, strict=True, required=None) -> CostBreakdown:
        ex = [(D(quantity), D(price), on_date)] if quantity > 0 else []
        oc = self.order_costs(side, ex, ctx, strict=strict, placed_on=on_date)
        return CostBreakdown(side, D(quantity), D(price), D(quantity) * D(price), oc.total, ZERO, ZERO,
                             oc.rule_ids, oc.unknown, oc.lines)

    def scaled(self, multiplier: float) -> "ScenarioOrderFee":
        return replace(self, multiplier=self.multiplier * Decimal(str(multiplier)))


def scale_rulebook_fees(rb: RuleBook, multiplier: float) -> RuleBook:
    """Copy of ``rb`` with every money/rate term of COMMISSION / EXCHANGE_FEE / TAX multiplied (cost stress);
    fee level and refund policy unchanged. Stored rule versions are untouched; a local simulation assumption."""
    m = Decimal(str(multiplier))
    out = []
    for r in rb.rules:
        if r.rule_type in COST_RULES:
            v = dict(r.value)
            for k in FEE_KEYS:
                if k in v and v[k] is not None:
                    v[k] = str(Decimal(str(v[k])) * m)
            r = r.model_copy(update={"value": v, "rule_id": f"{r.rule_id}*x{multiplier}"})
        out.append(r)
    return RuleBook(out, allow_origins=rb.allow_origins)


@dataclass(frozen=True)
class RuleScheduleFee:
    """RuleBook fees with the profile's mandatory obligations; a caller's ``required`` adds to them."""

    profile: FeeProfile
    rulebook: RuleBook
    extra_required: tuple[C.RuleType | str, ...] = field(default=())

    def _required(self, required: Iterable[C.RuleType | str] | None) -> tuple[C.RuleType | str, ...]:
        base: tuple[C.RuleType | str, ...] = self.profile.required or COST_RULES
        return tuple(dict.fromkeys([*base, *self.extra_required, *(required or ())]))

    def _check_context(self, ctx: TradeContext | None, when: date) -> None:
        c = ctx or LAB_SCOPE
        missing = [k for k in self.profile.requires_context if c.value(k) is None]
        if missing:
            raise UnknownRule(C.RuleType.COMMISSION, when, f"fee profile {self.profile.profile_id} needs "
                              f"{', '.join(missing)} from owner settings; context {c.describe()}")

    def order_costs(self, side, executions, ctx=None, *, strict=True, required=None, placed_on=None,
                    intended_notional=None, closed=False) -> OrderCostBreakdown:
        self._check_context(ctx, placed_on or (executions[0][2] if executions else date.min))
        return self.rulebook.order_costs(side, executions, ctx, strict=strict, required=self._required(required),
                                         placed_on=placed_on, intended_notional=intended_notional, closed=closed)

    def costs(self, side, quantity, price, on_date, ctx=None, *, strict=True, required=None) -> CostBreakdown:
        self._check_context(ctx, on_date)
        return self.rulebook.costs(side, quantity, price, on_date, ctx, strict=strict, required=self._required(required))

    def scaled(self, multiplier: float) -> "RuleScheduleFee":
        return replace(self, rulebook=scale_rulebook_fees(self.rulebook, multiplier))


def cost_model(profile: FeeProfile | str | None, rulebook: RuleBook, store: Any = None) -> CostModel:
    p = profile if isinstance(profile, FeeProfile) else get_profile(profile, store=store)
    if p.kind == "flat_per_order":
        return FlatOrderFee(p)
    if p.kind == "scenario":
        return ScenarioOrderFee(p)
    return RuleScheduleFee(p, rulebook)


def cost_model_for(settings: Any, rulebook: RuleBook, store: Any = None) -> CostModel:
    """The configured profile (``settings.cost_profile``; default ``owner-flat-egp2``); a home profile needs ``store``."""
    return cost_model(getattr(settings, "cost_profile", None) or DEFAULT_PROFILE, rulebook, store=store)


def round_trip(model: CostModel, quantity: Decimal, price: Decimal, on_date: date, ctx: TradeContext | None = None
               ) -> tuple[Decimal, Decimal]:
    """(fees, notional) of buying then selling ``quantity`` at ``price`` as two single-execution orders."""
    q, p = D(quantity), D(price)
    fees = model.costs("BUY", q, p, on_date, ctx).total + model.costs("SELL", q, p, on_date, ctx).total
    return fees, q * p


__all__ = ["CostModel", "CostProfileError", "DEFAULT_PROFILE", "FeeProfile", "FlatOrderFee", "OWNER_MODEL", "RESULT_BASIS",
           "RuleScheduleFee", "SCENARIO", "ScenarioOrderFee", "UserFeeProfile", "HOME_PREFIX", "home_versions",
           "save_user_fee_profile", "cost_model", "cost_model_for", "get_profile", "load_profiles", "round_trip",
           "scale_rulebook_fees"]
