"""Versioned market/broker rules for simulation. Unknown rules block; nothing is invented.

Usability (enforced here, not by importers)
-------------------------------------------
* REAL / MANUAL rules are usable only when ``verification == VERIFIED`` **and** the rule carries
  primary evidence (``primary_source`` containing ``sha256:<64 hex>`` of an archived primary page).
* FIXTURE / DEMO rules are usable only when the RuleBook was explicitly built to allow them.
* REJECTED / SUPERSEDED / QUARANTINED versions are never used.

Scope grammar (``MarketRuleVersion.scope``)
-------------------------------------------
``;``-separated ``key=value`` pairs, keys in {market, segment, instrument, currency, broker,
component, plan}; e.g. ``market=EGX;broker=thndr;plan=standard;component=brokerage``. An empty scope
applies everywhere. Legacy spellings are parsed: ``EGX`` -> market=EGX; ``EGX:equities`` /
``EGX:listed_equities`` -> market=EGX;instrument=equity; ``broker:<x>`` -> broker=x;
``EGX:main_market_high_and_moderate_activity`` -> market=EGX;segment=main_high_moderate; ``sim`` ->
simulation assumption that applies to any context (meaningful for MAX_PARTICIPATION; a REAL/MANUAL
rule of another type with ``sim`` scope is unusable). Anything else is an unparseable scope and blocks.

Selection: ``RuleBook.get(rule_type, on_date, ctx, component=...)`` considers allowed versions
effective on the date with that ``component`` (None = no component key). A version whose constrained
key has no value in the :class:`TradeContext` makes applicability unknown -> ``UnknownRule`` naming
the attribute (never guessed). Among matching versions the most specific (most constrained keys)
wins, then the latest ``effective_from``. Within that winning tier unusable versions (e.g. an
UNVERIFIED research twin of a VERIFIED row) are set aside; if none is usable -> ``UnknownRule`` (a newer
or more specific unverified version is never bypassed by falling back to an older/generic one); two or
more usable versions -> ``AmbiguousRule``.

Mandatory obligations (``required`` of ``order_costs`` / ``costs`` / ``reconcile``): a ``"TYPE:component"``
entry (either spelling of an aliased component) must resolve to exactly one applicable, usable version;
an absent row, a row for another scope, an unusable or ambiguous one -> ``UnknownRule`` in strict mode,
listed in ``unknown`` (costed at zero, never silently) otherwise. An exemption is an explicit, evidenced
zero-rate version, never an absent row. A bare rule type only requires the components that have rows,
so a caller with a complete schedule passes its fee profile's obligation list (egxlab.execution.fees).

Rule value conventions (``MarketRuleVersion.value``)
---------------------------------------------------
* SETTLEMENT_LAG_SESSIONS: ``{"sessions": 2}``  (trade session + N sessions of the calendar)
* COMMISSION / EXCHANGE_FEE / TAX (fee schedule; one row per component, components told apart by the
  scope's ``component=`` key, e.g. EXCHANGE_FEE rows component=EGX / MCDR / FRA / IPF; ``risk_insurance``
  is an alias of IPF (COMPONENT_ALIASES: one obligation, canonical label, both spellings -> AmbiguousRule)):
  ``{"level": "order"|"execution", "rate": "0.001" | "buy_rate"/"sell_rate", "fixed": "2", "min": "0",
  "max": "5000", "refund": {"basis": "unexecuted_rate"|"recompute_on_executed"}}`` (all but a rate or
  ``fixed`` optional). Component amount on notional N > 0 = clamp(money(rate*N + fixed), min, max);
  N == 0 -> 0.

  - ``level == "order"``: charged on the order's *cumulative executed* notional - the fixed part once
    per order, the rate on the cumulative notional, the component's min/max applied to the order total.
    Execution k is attributed A(cum_k) - A(cum_{k-1}) so fill-by-fill booking sums exactly to the
    order total and never repeats the fixed fee.
  - ``level == "execution"``: charged per individual execution with its own min/max/rounding.
  - ``level`` absent: undeclared. For a single-execution order both levels give the identical amount,
    so it is computed; for 2+ executions it is ``UnknownRule`` (never guessed).
  - ``refund`` (order level only): charged in full at placement on the *intended* notional (a
    ``placement`` line) and, once the order is closed (cancel/expiry/complete), refunded as a separate
    negative ``refund`` line - ``unexecuted_rate``: money(rate * unexecuted notional);
    ``recompute_on_executed``: A(intended) - A(executed). Never netted silently.
* Rounding (declared convention): each component amount is rounded half-up to the piastre (0.01) at
  its level - per execution for execution-level components, on the cumulative order amount for
  order-level components.
* TICK_SIZE: ``{"bands": [[upper_price_or_null, tick], ...]}`` (price <= upper uses tick)
* LOT_SIZE: ``{"lot": 1}``;  PRICE_LIMIT: ``{"up": "0.2", "down": "0.2"}``
* MAX_PARTICIPATION: ``{"cap": "0.1"}``  (simulation assumption, not a market rule)
"""
from __future__ import annotations

from dataclasses import dataclass, field, fields, replace
from datetime import date
from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, Decimal
from typing import Any, Iterable, Literal, Sequence

from egxlab import contracts as C

PIASTRE = Decimal("0.01")
ZERO = Decimal(0)
_EXCLUDED_VERIFICATION = {C.Verification.REJECTED, C.Verification.SUPERSEDED, C.Verification.QUARANTINED}
COST_RULES = (C.RuleType.COMMISSION, C.RuleType.EXCHANGE_FEE, C.RuleType.TAX)
LEVELS = ("order", "execution")
REFUND_BASES = ("unexecuted_rate", "recompute_on_executed")


class UnknownRule(LookupError):
    def __init__(self, rule_type: C.RuleType, on_date: date, detail: str = ""):
        self.rule_type, self.on_date, self.detail = rule_type, on_date, detail
        super().__init__(f"unknown rule: {rule_type.value} on {on_date.isoformat()}" + (f" ({detail})" if detail else ""))


class AmbiguousRule(UnknownRule):
    pass


class NotApplicable(UnknownRule):
    """No version's scope matches the (fully known) context."""


class ScopeError(ValueError):
    pass


def D(v: object) -> Decimal:
    return v if isinstance(v, Decimal) else Decimal(str(v))


def money(v: Decimal) -> Decimal:
    """Declared convention: each cost item is rounded half-up to the piastre."""
    return v.quantize(PIASTRE, rounding=ROUND_HALF_UP)


# ------------------------------------------------------------------------------------- scope
SCOPE_KEYS = ("market", "segment", "instrument", "currency", "broker", "component", "plan")
_LEGACY_SCOPES: dict[str, dict[str, str]] = {
    "EGX": {"market": "EGX"},
    "EGX:equities": {"market": "EGX", "instrument": "equity"},
    "EGX:listed_equities": {"market": "EGX", "instrument": "equity"},
    "EGX:main_market_high_and_moderate_activity": {"market": "EGX", "segment": "main_high_moderate"},
}


@dataclass(frozen=True)
class Scope:
    constraints: tuple[tuple[str, str], ...] = ()
    sim: bool = False

    def get(self, key: str) -> str | None:
        return dict(self.constraints).get(key)

    @property
    def specificity(self) -> int:
        return sum(1 for k, _ in self.constraints if k != "component")


def parse_scope(text: str | None) -> Scope:
    s = (text or "").strip()
    if s == "sim":
        return Scope(sim=True)
    if s in _LEGACY_SCOPES:
        return Scope(tuple(sorted(_LEGACY_SCOPES[s].items())))
    if s.startswith("broker:") and "=" not in s and ";" not in s:
        b = s[len("broker:"):].strip()
        if not b:
            raise ScopeError(f"empty broker in scope {text!r}")
        return Scope((("broker", b),))
    out: dict[str, str] = {}
    for part in (p.strip() for p in s.split(";")):
        if not part:
            continue
        k, sep, v = part.partition("=")
        k, v = k.strip(), v.strip()
        if not sep or not v:
            raise ScopeError(f"unparseable scope {text!r}: expected key=value pairs")
        if k not in SCOPE_KEYS:
            raise ScopeError(f"unknown scope key {k!r} in {text!r} (allowed: {', '.join(SCOPE_KEYS)})")
        if k in out:
            raise ScopeError(f"duplicate scope key {k!r} in {text!r}")
        out[k] = v
    return Scope(tuple(sorted(out.items())))


@dataclass(frozen=True)
class TradeContext:
    """What is known about the trade. ``None`` = unknown; a rule constrained on an unknown attribute blocks."""

    market: str | None = "EGX"
    segment: str | None = None
    instrument: str | None = None
    currency: str | None = None
    broker: str | None = None
    plan: str | None = None

    def value(self, key: str) -> str | None:
        return getattr(self, key) if key in _CTX_KEYS else None

    def with_(self, **kw: Any) -> "TradeContext":
        return replace(self, **kw)

    def describe(self) -> str:
        return ";".join(f"{k}={getattr(self, k) if getattr(self, k) is not None else '?'}" for k in _CTX_KEYS)


_CTX_KEYS = tuple(f.name for f in fields(TradeContext))
# The lab's declared product scope (README: "Egyptian equities"): EGX-listed equities. Segment, currency,
# broker and plan are not known from it. Used when a caller supplies no context.
LAB_SCOPE = TradeContext(market="EGX", instrument="equity")


# ------------------------------------------------------------------------------- cost results
@dataclass(frozen=True)
class CostLine:
    component: str                 # "COMMISSION:brokerage", "EXCHANGE_FEE:MCDR", "TAX" ...
    rule_type: C.RuleType
    rule_id: str
    level: str                     # "order" | "execution" | "undeclared" (single execution only)
    kind: str                      # "charge" | "attribution" | "placement" | "refund"
    amount: Decimal
    execution: int | None = None   # execution index for execution-level charges / attributions


@dataclass(frozen=True)
class ExecutionCost:
    index: int
    quantity: Decimal
    price: Decimal
    session: date
    notional: Decimal
    lines: tuple[CostLine, ...]    # execution-level charges + this execution's share of order-level charges

    def _sum(self, rt: C.RuleType | None = None) -> Decimal:
        return sum((x.amount for x in self.lines if rt is None or x.rule_type == rt), ZERO)

    @property
    def total(self) -> Decimal:
        return self._sum()

    @property
    def commission(self) -> Decimal:
        return self._sum(C.RuleType.COMMISSION)

    @property
    def exchange_fee(self) -> Decimal:
        return self._sum(C.RuleType.EXCHANGE_FEE)

    @property
    def tax(self) -> Decimal:
        return self._sum(C.RuleType.TAX)


@dataclass(frozen=True)
class OrderCostBreakdown:
    side: str
    executions: tuple[ExecutionCost, ...]
    lines: tuple[CostLine, ...]    # order-level charges (cumulative), execution-level charges, placement, refund
    rule_ids: tuple[str, ...] = ()
    unknown: tuple[str, ...] = ()  # components that were unknown (non-strict mode only); costed at zero, listed
    intended_notional: Decimal | None = None

    @property
    def total(self) -> Decimal:
        return sum((x.amount for x in self.lines), ZERO)

    @property
    def placement(self) -> Decimal:
        return sum((x.amount for x in self.lines if x.kind == "placement"), ZERO)

    @property
    def refund(self) -> Decimal:
        return sum((x.amount for x in self.lines if x.kind == "refund"), ZERO)

    @property
    def attributed_total(self) -> Decimal:
        return sum((e.total for e in self.executions), ZERO)

    def by_component(self) -> dict[str, Decimal]:
        out: dict[str, Decimal] = {}
        for x in self.lines:
            out[x.component] = out.get(x.component, ZERO) + x.amount
        return out


@dataclass(frozen=True)
class CostBreakdown:
    side: str
    quantity: Decimal
    price: Decimal
    notional: Decimal
    commission: Decimal
    exchange_fee: Decimal
    tax: Decimal
    rule_ids: tuple[str, ...] = ()
    unknown: tuple[str, ...] = ()        # components that were unknown (non-strict mode only)
    lines: tuple[CostLine, ...] = ()

    @property
    def total(self) -> Decimal:
        return self.commission + self.exchange_fee + self.tax

    @property
    def cash_out(self) -> Decimal:       # buy: what leaves cash
        return self.notional + self.total

    @property
    def cash_in(self) -> Decimal:        # sell: what arrives in cash
        return self.notional - self.total


Execution = tuple[Decimal, Decimal, date]          # (quantity, price, session)


# ------------------------------------------------------------------------- component aliases
# Two spellings of ONE fee obligation, per rule type: {alias: canonical}. Source: the Thndr order-fees
# article (https://support.thndr.app/en/articles/638558-thndr-order-fees, captured on the owner's PC; see
# docs/handoff/review_m4/published_fee_facts.csv and source_capture_manifest.json) identifies "risk
# insurance" as the investor protection fund (IPF). This states only that the two labels name the same
# obligation; it admits no rate, level or effective date. Consequences (enforced by RuleBook.get):
#   * lookups, cost-line labels and ``required`` entries use the canonical name (a requirement naming
#     either spelling is satisfied by a row under the other spelling);
#   * when versions under BOTH spellings apply to the context on the date the obligation is a duplicate
#     -> AmbiguousRule (never charged twice); an undecided alias next to a usable row also blocks.
COMPONENT_ALIASES: dict[C.RuleType, dict[str, str]] = {
    C.RuleType.EXCHANGE_FEE: {"risk_insurance": "IPF"},
}


def canonical_component(rt: C.RuleType, component: str | None) -> str | None:
    """The canonical name of ``component`` for rule type ``rt`` (unchanged when it has no alias)."""
    if component is None:
        return None
    return COMPONENT_ALIASES.get(rt, {}).get(component, component)


def component_spellings(rt: C.RuleType, component: str | None) -> tuple[str | None, ...]:
    """Every spelling of the obligation ``component`` names: canonical first, then its aliases (sorted)."""
    canon = canonical_component(rt, component)
    if canon is None:
        return (None,)
    return (canon, *sorted(a for a, c in COMPONENT_ALIASES.get(rt, {}).items() if c == canon))


def _label(rt: C.RuleType, component: str | None) -> str:
    return rt.value + (f":{component}" if component else "")


def _parse_required(required: Iterable[C.RuleType | str]) -> tuple[set[C.RuleType], set[tuple[C.RuleType, str]]]:
    """Split ``required`` into whole rule types and (type, canonical component) obligations."""
    types: set[C.RuleType] = set()
    comps: set[tuple[C.RuleType, str]] = set()
    for x in required:
        if isinstance(x, C.RuleType):
            types.add(x)
            continue
        t, _, comp = str(x).partition(":")
        rt = C.RuleType(t.strip().upper())
        if comp.strip():
            comps.add((rt, canonical_component(rt, comp.strip()) or comp.strip()))
        else:
            types.add(rt)
    return types, comps


# ------------------------------------------------------------------------------------ rulebook
@dataclass
class RuleBook:
    rules: list[C.MarketRuleVersion]
    allow_origins: frozenset[C.Origin] = field(default_factory=lambda: frozenset({C.Origin.REAL}))

    def __post_init__(self) -> None:
        self.allow_origins = frozenset(self.allow_origins)

    # ------------------------------------------------------------------ lookup
    def candidates(self, rule_type: C.RuleType, on_date: date) -> list[C.MarketRuleVersion]:
        return [r for r in self.rules if r.rule_type == rule_type and r.effective_from <= on_date
                and (r.effective_to is None or on_date < r.effective_to)]

    @staticmethod
    def unusable_reason(r: C.MarketRuleVersion) -> str | None:
        """Why an allowed, non-excluded version still cannot be used (None = usable)."""
        if r.origin in (C.Origin.REAL, C.Origin.MANUAL):
            if r.verification != C.Verification.VERIFIED:
                return f"{r.rule_id} is {r.verification.value} ({r.origin.value} rules need VERIFIED primary evidence)"
            if not r.has_primary_evidence:
                return f"{r.rule_id} has no primary evidence (primary_source lacks sha256 of an archived page)"
            try:
                if parse_scope(r.scope).sim and r.rule_type != C.RuleType.MAX_PARTICIPATION:
                    return f"{r.rule_id}: 'sim' scope is only meaningful for MAX_PARTICIPATION"
            except ScopeError as e:
                return f"{r.rule_id}: {e}"
        return None

    def _considered(self, rule_type: C.RuleType, on_date: date) -> list[C.MarketRuleVersion]:
        cands = self.candidates(rule_type, on_date)
        considered = [r for r in cands if r.origin in self.allow_origins and r.verification not in _EXCLUDED_VERIFICATION]
        if not considered:
            refused = sorted({r.origin.value for r in cands if r.origin not in self.allow_origins})
            detail = f"{'/'.join(refused)} rule refused (not allowed in this mode)" if refused else (
                "no usable version" if cands else "no version effective on this date")
            raise UnknownRule(rule_type, on_date, detail)
        return considered

    def _scoped(self, rule_type: C.RuleType, on_date: date) -> list[tuple[C.MarketRuleVersion, Scope]]:
        out = []
        for r in self._considered(rule_type, on_date):
            try:
                out.append((r, parse_scope(r.scope)))
            except ScopeError as e:
                raise UnknownRule(rule_type, on_date, f"rule {r.rule_id}: {e}") from None
        return out

    def get(self, rule_type: C.RuleType, on_date: date, ctx: TradeContext | None = None, *,
            component: str | None = None) -> C.MarketRuleVersion:
        """Select the one usable version of ``rule_type`` / ``component`` (either spelling of an aliased
        obligation, see COMPONENT_ALIASES) for ``ctx`` on ``on_date``."""
        ctx = ctx or LAB_SCOPE
        spellings = component_spellings(rule_type, component)
        if len(spellings) == 1:
            return self._select(rule_type, on_date, ctx, spellings[0])
        canon = spellings[0]
        found: dict[str, C.MarketRuleVersion] = {}
        blocked: list[tuple[str, UnknownRule]] = []
        not_applicable: NotApplicable | None = None
        for sp in spellings:
            try:
                found[sp] = self._select(rule_type, on_date, ctx, sp)
            except NotApplicable as e:
                not_applicable = not_applicable or e
            except UnknownRule as e:
                blocked.append((sp, e))
        if len(found) > 1:
            raise AmbiguousRule(rule_type, on_date, f"duplicate obligation component={canon}: versions under "
                                + " and ".join(f"{sp} ({r.rule_id})" for sp, r in found.items())
                                + " both apply; " + "/".join(spellings) + " name one obligation (COMPONENT_ALIASES)")
        if blocked:
            sp, e = blocked[0]
            if found:
                raise type(e)(rule_type, on_date, f"component={canon}: alias spelling {sp} is undecided ({e.detail}); "
                              "a duplicate obligation cannot be ruled out")
            raise e
        if found:
            return next(iter(found.values()))
        assert not_applicable is not None
        raise not_applicable

    def _select(self, rule_type: C.RuleType, on_date: date, ctx: TradeContext, component: str | None) -> C.MarketRuleVersion:
        """Selection among versions spelled exactly ``component`` (see module docstring)."""
        comp_txt = f" component={component}" if component else ""
        scoped = [(r, sc) for r, sc in self._scoped(rule_type, on_date) if sc.get("component") == component]
        if not scoped:
            raise NotApplicable(rule_type, on_date, f"no version for{comp_txt or ' the unnamed component'}")
        matching: list[tuple[C.MarketRuleVersion, Scope]] = []
        undecided: dict[str, list[str]] = {}
        for r, sc in scoped:
            if sc.sim:
                matching.append((r, sc))
                continue
            unknown_keys: list[str] = []
            mismatch = False
            for k, v in sc.constraints:
                if k == "component":
                    continue
                cv = ctx.value(k)
                if cv is None:
                    unknown_keys.append(k)
                elif cv != v:
                    mismatch = True
                    break
            if mismatch:
                continue
            if unknown_keys:
                undecided[r.rule_id] = unknown_keys
            else:
                matching.append((r, sc))
        if undecided:
            attrs = sorted({k for ks in undecided.values() for k in ks})
            raise UnknownRule(rule_type, on_date, f"applicability unknown{comp_txt}: context has no {', '.join(attrs)} "
                              f"(needed by {', '.join(sorted(undecided))})")
        if not matching:
            raise NotApplicable(rule_type, on_date, f"no version{comp_txt} applies to {ctx.describe()}")
        best = max(sc.specificity for _, sc in matching)
        top = [r for r, sc in matching if sc.specificity == best]
        latest = max(r.effective_from for r in top)
        top = [r for r in top if r.effective_from == latest]
        bad = [why for r in top if (why := self.unusable_reason(r))]
        top = [r for r in top if not self.unusable_reason(r)]
        if not top:
            raise UnknownRule(rule_type, on_date, "; ".join(bad))
        if len(top) > 1:
            raise AmbiguousRule(rule_type, on_date, f"{len(top)} versions{comp_txt} effective from {latest}: "
                                + ", ".join(sorted(r.rule_id for r in top)))
        return top[0]

    def has(self, rule_type: C.RuleType, on_date: date, ctx: TradeContext | None = None) -> bool:
        try:
            self.get(rule_type, on_date, ctx)
            return True
        except UnknownRule:
            return False

    def all_of(self, rule_type: C.RuleType) -> list[C.MarketRuleVersion]:
        """All allowed, non-excluded versions of one type (e.g. settlement lags for a SettlementPolicy);
        usability is re-checked by ``get`` on the RuleBook built from them."""
        return [r for r in self.rules if r.rule_type == rule_type and r.origin in self.allow_origins
                and r.verification not in _EXCLUDED_VERIFICATION]

    # ----------------------------------------------------------------- helpers
    def tick(self, price: Decimal, on_date: date, ctx: TradeContext | None = None) -> Decimal:
        bands = self.get(C.RuleType.TICK_SIZE, on_date, ctx).value["bands"]
        for upper, tick in sorted(bands, key=lambda b: (b[0] is None, D(b[0]) if b[0] is not None else 0)):
            if upper is None or price <= D(upper):
                return D(tick)
        raise UnknownRule(C.RuleType.TICK_SIZE, on_date, f"no band covers price {price}")

    def round_tick(self, price: Decimal, on_date: date, mode: Literal["nearest", "down", "up"] = "nearest",
                   ctx: TradeContext | None = None) -> Decimal:
        t = self.tick(price, on_date, ctx)
        rnd = {"nearest": ROUND_HALF_UP, "down": ROUND_FLOOR, "up": ROUND_CEILING}[mode]
        return ((price / t).quantize(Decimal(1), rounding=rnd) * t).normalize()

    def lot(self, on_date: date, ctx: TradeContext | None = None) -> Decimal:
        lot = D(self.get(C.RuleType.LOT_SIZE, on_date, ctx).value["lot"])
        if lot <= 0:
            raise UnknownRule(C.RuleType.LOT_SIZE, on_date, "non-positive lot")
        return lot

    def round_lot(self, qty: Decimal, on_date: date, ctx: TradeContext | None = None) -> Decimal:
        lot = self.lot(on_date, ctx)
        return max(Decimal(0), (qty / lot).to_integral_value(rounding=ROUND_FLOOR) * lot)

    def participation_cap(self, on_date: date, ctx: TradeContext | None = None) -> Decimal:
        return D(self.get(C.RuleType.MAX_PARTICIPATION, on_date, ctx).value["cap"])

    # ------------------------------------------------------------------- fees
    def _components(self, rt: C.RuleType, on_date: date) -> list[str | None]:
        try:
            scoped = self._scoped(rt, on_date)
        except UnknownRule:
            return [None]                                   # let get() raise the precise error
        comps = sorted({canonical_component(rt, sc.get("component")) for _, sc in scoped}, key=lambda c: (c is not None, c or ""))
        return comps or [None]

    def order_costs(self, side: Literal["BUY", "SELL"], executions: Sequence[Execution], ctx: TradeContext | None = None, *,
                    strict: bool = True, required: Iterable[C.RuleType | str] = COST_RULES,
                    placed_on: date | None = None, intended_notional: Decimal | None = None,
                    closed: bool = False) -> OrderCostBreakdown:
        """Itemised fees of one order executed in ``executions`` (in order).

        Order-level components are selected on ``placed_on`` (default: first execution's session) and
        charged on cumulative executed notional; execution-level components are selected on each
        execution's session. ``required`` holds rule types (every applicable component of that type is
        required) and ``"TYPE:component"`` strings (that component must exist and be usable). In strict
        mode an unknown required component raises ``UnknownRule``; otherwise it is listed in ``unknown``
        and costed at zero (never silently)."""
        if side not in ("BUY", "SELL"):
            raise ValueError("side must be BUY or SELL")
        ex = [(D(q), D(p), s) for q, p, s in executions]
        if any(q <= 0 or p < 0 for q, p, _ in ex):
            raise ValueError("execution quantity must be positive and price non-negative")
        if placed_on is None:
            if not ex:
                raise ValueError("placed_on is required for an order with no executions")
            placed_on = ex[0][2]
        ctx = ctx or LAB_SCOPE
        req_types, req_comps = _parse_required(required)
        notionals = [q * p for q, p, _ in ex]
        cum = [sum(notionals[: k + 1], ZERO) for k in range(len(ex))]
        executed = cum[-1] if cum else ZERO
        if intended_notional is not None and D(intended_notional) < executed:
            raise ValueError(f"intended notional {intended_notional} below executed notional {executed}")

        lines: list[CostLine] = []
        per_exec: list[list[CostLine]] = [[] for _ in ex]
        ids: list[str] = []
        unknown: list[str] = []

        def fail(rt: C.RuleType, comp: str | None, err: UnknownRule) -> None:
            if strict and (rt in req_types or (rt, comp) in req_comps):
                raise err
            lab = _label(rt, comp)
            if lab not in unknown:
                unknown.append(lab)

        for rt in COST_RULES:
            comps = self._components(rt, placed_on)
            for rc_t, rc in sorted(req_comps, key=lambda x: x[1]):
                if rc_t == rt and rc not in comps:
                    comps.append(rc)
            applied = 0
            for comp in comps:
                lab = _label(rt, comp)
                explicitly = (rt, comp) in req_comps
                try:
                    r = self.get(rt, placed_on, ctx, component=comp)
                    level = _level(r, placed_on)
                    if level is None and len(ex) > 1:
                        raise UnknownRule(rt, placed_on, f"{r.rule_id} declares no fee level ('order' or 'execution'); "
                                          f"the order has {len(ex)} executions")
                    if level == "execution":
                        rules_k = [self.get(rt, s, ctx, component=comp) for _, _, s in ex]
                        for rk, (_, _, s) in zip(rules_k, ex):
                            _validate_fee(rk, side, s)
                            if _level(rk, s) != "execution":
                                raise UnknownRule(rt, s, f"fee level of {lab} changes within the order ({r.rule_id} -> {rk.rule_id})")
                    _validate_fee(r, side, placed_on)
                except NotApplicable as e:
                    if explicitly:
                        fail(rt, comp, e)
                    continue
                except UnknownRule as e:
                    fail(rt, comp, e)
                    applied += 1
                    continue
                applied += 1
                if level == "execution":
                    for k, (rk, n) in enumerate(zip(rules_k, notionals)):
                        amt = _amount(rk, side, n, ex[k][2])
                        line = CostLine(lab, rt, rk.rule_id, "execution", "charge", amt, k)
                        lines.append(line)
                        per_exec[k].append(line)
                        if rk.rule_id not in ids:
                            ids.append(rk.rule_id)
                    continue
                if r.rule_id not in ids:
                    ids.append(r.rule_id)
                lvl = level or "undeclared"
                refund = r.value.get("refund")
                if refund:
                    if intended_notional is None:
                        fail(rt, comp, UnknownRule(rt, placed_on, f"{r.rule_id} charges at placement (refund policy): "
                                                   "intended notional required"))
                        continue
                    placed = _amount(r, side, D(intended_notional), placed_on)
                    lines.append(CostLine(lab, rt, r.rule_id, lvl, "placement", placed))
                    for k in range(len(ex)):
                        per_exec[k].append(CostLine(lab, rt, r.rule_id, lvl, "attribution", ZERO, k))
                    if closed:
                        unexec = D(intended_notional) - executed
                        if refund["basis"] == "unexecuted_rate":
                            back = money(unexec * _rate(r, side, placed_on)) if unexec > 0 else ZERO
                        else:
                            back = placed - _amount(r, side, executed, placed_on)
                        lines.append(CostLine(lab, rt, r.rule_id, lvl, "refund", -back))
                    continue
                prev = ZERO
                for k, c in enumerate(cum):
                    a = _amount(r, side, c, placed_on)
                    per_exec[k].append(CostLine(lab, rt, r.rule_id, lvl, "attribution", a - prev, k))
                    prev = a
                lines.append(CostLine(lab, rt, r.rule_id, lvl, "charge", prev))
            if applied == 0 and not any(c_t == rt for c_t, _ in req_comps):
                fail(rt, None, NotApplicable(rt, placed_on, f"no version applies to {ctx.describe()}"))
        execs = tuple(ExecutionCost(k, q, p, s, notionals[k], tuple(per_exec[k])) for k, (q, p, s) in enumerate(ex))
        return OrderCostBreakdown(side, execs, tuple(lines), tuple(ids), tuple(unknown),
                                  None if intended_notional is None else D(intended_notional))

    def costs(self, side: Literal["BUY", "SELL"], quantity: Decimal, price: Decimal, on_date: date,
              ctx: TradeContext | None = None, *, strict: bool = True,
              required: Iterable[C.RuleType | str] = COST_RULES) -> CostBreakdown:
        """Itemised costs of a single fully-executed order of one execution (same code path as
        :meth:`order_costs`). A refund-policy component is charged on the executed notional with no refund."""
        ex = [(D(quantity), D(price), on_date)] if quantity > 0 else []
        notional = D(quantity) * D(price)
        oc = self.order_costs(side, ex, ctx, strict=strict, required=required, placed_on=on_date,
                              intended_notional=notional, closed=True)
        by = {rt: sum((x.amount for x in oc.lines if x.rule_type == rt), ZERO) for rt in COST_RULES}
        return CostBreakdown(side, D(quantity), D(price), notional, by[C.RuleType.COMMISSION], by[C.RuleType.EXCHANGE_FEE],
                             by[C.RuleType.TAX], oc.rule_ids, oc.unknown, oc.lines)


def _level(r: C.MarketRuleVersion, on_date: date) -> str | None:
    lvl = r.value.get("level")
    if lvl is None or lvl == "unknown":
        return None
    if lvl not in LEVELS:
        raise UnknownRule(r.rule_type, on_date, f"{r.rule_id}: fee level {lvl!r} is not 'order' or 'execution'")
    return lvl


def _rate(r: C.MarketRuleVersion, side: str, on_date: date) -> Decimal:
    v = r.value
    side_key = "buy_rate" if side == "BUY" else "sell_rate"
    if v.get(side_key) is not None:
        return D(v[side_key])
    if v.get("rate") is not None:
        return D(v["rate"])
    if v.get("fixed") is not None and not any(k in v for k in ("buy_rate", "sell_rate")):
        return ZERO
    raise UnknownRule(r.rule_type, on_date, f"{r.rule_id} has no {side_key} / rate")


def _validate_fee(r: C.MarketRuleVersion, side: str, on_date: date) -> None:
    _rate(r, side, on_date)
    v = r.value
    lo = D(v["min"]) if v.get("min") is not None else None
    hi = D(v["max"]) if v.get("max") is not None else None
    if lo is not None and hi is not None and lo > hi:
        raise UnknownRule(r.rule_type, on_date, f"{r.rule_id}: min {lo} above max {hi}")
    ref = v.get("refund")
    if ref:
        if _level(r, on_date) != "order":
            raise UnknownRule(r.rule_type, on_date, f"{r.rule_id}: a refund policy needs level 'order'")
        if not isinstance(ref, dict) or ref.get("basis") not in REFUND_BASES:
            raise UnknownRule(r.rule_type, on_date, f"{r.rule_id}: refund basis must be one of {', '.join(REFUND_BASES)}")


def _amount(r: C.MarketRuleVersion, side: str, notional: Decimal, on_date: date) -> Decimal:
    """clamp(money(rate*N + fixed), min, max) for N > 0; 0 for N == 0."""
    if notional <= 0:
        return ZERO
    v = r.value
    amt = money(notional * _rate(r, side, on_date) + D(v.get("fixed") or "0"))
    if v.get("min") is not None:
        amt = max(amt, money(D(v["min"])))
    if v.get("max") is not None:
        amt = min(amt, money(D(v["max"])))
    return amt


# ------------------------------------------------------------------------------ reconciliation
@dataclass(frozen=True)
class ReconciliationResult:
    case_id: str
    status: Literal["RECONCILED", "NOT_RECONCILED", "BLOCKED"]
    expected_total: Decimal
    computed_total: Decimal                 # sum of the components that could be computed
    residual: Decimal                       # expected - computed (over known components only when BLOCKED)
    components: dict[str, Decimal]
    missing: tuple[str, ...]
    rule_ids: tuple[str, ...]
    notes: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {"case_id": self.case_id, "status": self.status, "expected_total": str(self.expected_total),
                "computed_total": str(self.computed_total), "residual": str(self.residual),
                "components": {k: str(v) for k, v in self.components.items()}, "missing": list(self.missing),
                "rule_ids": list(self.rule_ids), "notes": self.notes}


def reconcile(case: dict[str, Any], rulebook: RuleBook, ctx: TradeContext | None = None) -> ReconciliationResult:
    """Recompute a published fee example with ``rulebook`` and compare to its stated total.

    BLOCKED when any component the case requires is unknown (listed in ``missing``); otherwise
    RECONCILED only when the residual is exactly zero, else NOT_RECONCILED. Numbers are never tuned."""
    on = date.fromisoformat(case["on_date"])
    execs = [(D(e["quantity"]), D(e["price"]), on) for e in case["executions"]]
    oc = rulebook.order_costs(case["side"], execs, ctx, strict=False, required=case.get("required_components", COST_RULES),
                              placed_on=on)
    expected = D(case["expected_total"])
    comps = oc.by_component()
    computed = oc.total
    missing = tuple(oc.unknown)
    status: Literal["RECONCILED", "NOT_RECONCILED", "BLOCKED"]
    status = "BLOCKED" if missing else ("RECONCILED" if computed == expected else "NOT_RECONCILED")
    return ReconciliationResult(case["case_id"], status, expected, computed, expected - computed, comps, missing, oc.rule_ids,
                                notes="residual covers the missing components and any rate/scope errors" if missing else "")


__all__ = ["RuleBook", "UnknownRule", "AmbiguousRule", "NotApplicable", "ScopeError", "CostBreakdown", "CostLine",
           "ExecutionCost", "OrderCostBreakdown", "ReconciliationResult", "TradeContext", "LAB_SCOPE", "Scope", "SCOPE_KEYS",
           "COST_RULES", "money", "PIASTRE", "parse_scope", "reconcile", "COMPONENT_ALIASES", "canonical_component",
           "component_spellings"]
