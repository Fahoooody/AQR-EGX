"""Itemized fee estimate for one EGX order under a chosen broker, plan and trade date (T-063).

The estimate prices through the same :class:`~egxlab.execution.rules.RuleBook` code path runs use, and keeps four kinds of
term apart, component by component (never merged into one silent number):

* ``VERIFIED``: a REAL/MANUAL rule version with VERIFIED primary evidence, usable by real runs. ``FIXTURE``: a FIXTURE/DEMO
  rule usable only because this book allows it (demo and tests); it is labelled, never presented as verified.
* ``UNVERIFIED``: the single applicable version exists but is not usable (no VERIFIED primary evidence). Its amount is a
  what-if computed by the same arithmetic, shown separately and never added to the usable total.
* ``CONFLICT``: two or more versions tie for the same component (same specificity and effective date), e.g. two readings
  of one broker article. Each interpretation's amount is shown; none is chosen.
* ``MISSING``: no version applies, the context lacks an attribute a version needs (broker, plan), or a term the order
  needs is undeclared (a fee level for a multi-fill order). A missing term has no amount: it is never priced at zero.

Selection of the usable version is :meth:`RuleBook.get` itself. Classification of a component that is not usable
(UNVERIFIED / CONFLICT / MISSING) looks at the versions RuleBook would have weighed on that date for that context: the
most specific scope, then the latest ``effective_from``. A what-if amount is computed by pricing that one version in a
throwaway one-rule book (an in-memory FIXTURE copy; nothing is stored, and the version is reported with its real origin).

Identity: every version is shown as ``<rule_id>@<sha16>``, the same string ``definition.rules_in_force`` pins in a saved
run, so a run's fee terms can be matched line by line with an estimate.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Iterable, Literal, Sequence

from egxlab import contracts as C
from egxlab.contracts import content_hash
from egxlab.execution.rules import (COST_RULES, ZERO, D, RuleBook, ScopeError, TradeContext, UnknownRule,
                                    _parse_required, canonical_component, component_spellings, parse_scope)

Status = Literal["VERIFIED", "FIXTURE", "UNVERIFIED", "CONFLICT", "MISSING"]
EXCLUDED = {C.Verification.REJECTED, C.Verification.SUPERSEDED, C.Verification.QUARANTINED}
# The mandatory EGX obligation inventory (fee profile ``egx-broker-schedule`` in config/fee_profiles.json).
DEFAULT_OBLIGATIONS = ("COMMISSION:brokerage", "EXCHANGE_FEE:EGX", "EXCHANGE_FEE:MCDR", "EXCHANGE_FEE:FRA",
                       "EXCHANGE_FEE:IPF", "TAX")


def rule_identity(r: C.MarketRuleVersion) -> str:
    """``<rule_id>@<sha16>``: identical to the strings ``definition.rules_in_force`` records."""
    return f"{r.rule_id}@{content_hash(r.model_dump(mode='json'))[:16]}"


@dataclass(frozen=True)
class Version:
    """One rule version behind a component line, with what it would charge on this order."""
    rule_id: str
    identity: str
    origin: str
    verification: str
    scope: str
    value: dict[str, Any]
    effective_from: date
    effective_to: date | None
    primary_source: str | None
    notes: str | None
    amount: Decimal | None              # None: this version cannot price this order (reason says why)
    per_execution: tuple[Decimal, ...]  # each fill's attributed part (sums to amount)
    reason: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {"rule_id": self.rule_id, "identity": self.identity, "origin": self.origin,
                "verification": self.verification, "scope": self.scope, "value": self.value,
                "effective_from": self.effective_from.isoformat(),
                "effective_to": None if self.effective_to is None else self.effective_to.isoformat(),
                "primary_source": self.primary_source, "notes": self.notes,
                "amount": None if self.amount is None else str(self.amount),
                "per_execution": [str(x) for x in self.per_execution], "reason": self.reason}


@dataclass(frozen=True)
class ComponentEstimate:
    component: str                      # "COMMISSION:brokerage", "EXCHANGE_FEE:MCDR", "TAX" ...
    rule_type: str
    required: bool                      # part of the mandatory obligation inventory
    status: Status
    amount: Decimal | None              # VERIFIED/FIXTURE: the charge; UNVERIFIED: the what-if; CONFLICT/MISSING: None
    versions: tuple[Version, ...]       # the version used, the candidate, or every conflicting interpretation
    reason: str

    def as_dict(self) -> dict[str, Any]:
        return {"component": self.component, "rule_type": self.rule_type, "required": self.required,
                "status": self.status, "amount": None if self.amount is None else str(self.amount),
                "versions": [v.as_dict() for v in self.versions], "reason": self.reason}


@dataclass(frozen=True)
class FeeEstimate:
    broker: str | None
    plan: str | None
    trade_date: date
    side: str
    executions: tuple[tuple[Decimal, Decimal, date], ...]
    notional: Decimal
    components: tuple[ComponentEstimate, ...]

    @property
    def usable_total(self) -> Decimal:
        """Sum of components priced by usable versions (VERIFIED, or FIXTURE where the book allows it)."""
        return sum((c.amount for c in self.components if c.status in ("VERIFIED", "FIXTURE") and c.amount is not None),
                   ZERO)

    @property
    def unresolved(self) -> tuple[str, ...]:
        return tuple(c.component for c in self.components if c.status not in ("VERIFIED", "FIXTURE"))

    @property
    def complete(self) -> bool:
        """True only when every component is priced by a usable version: then ``usable_total`` is the estimate."""
        return not self.unresolved

    @property
    def what_if_range(self) -> tuple[Decimal, Decimal] | None:
        """Low/high total if every UNVERIFIED candidate applied and each CONFLICT took its cheapest/dearest reading.
        None while any component is MISSING or a version cannot price the order: a gap is never filled with zero."""
        lo = hi = ZERO
        for c in self.components:
            if c.status in ("VERIFIED", "FIXTURE", "UNVERIFIED"):
                if c.amount is None:
                    return None
                lo, hi = lo + c.amount, hi + c.amount
            elif c.status == "CONFLICT":
                amounts = [v.amount for v in c.versions]
                if any(a is None for a in amounts):
                    return None
                lo, hi = lo + min(amounts), hi + max(amounts)  # type: ignore[type-var]
            else:
                return None
        return lo, hi

    @property
    def identity(self) -> str:
        """Content hash of the inputs and every version identity and status: two estimates with the same identity used
        the same terms."""
        return content_hash({"broker": self.broker, "plan": self.plan, "trade_date": self.trade_date.isoformat(),
                             "side": self.side, "executions": [[str(q), str(p), s.isoformat()] for q, p, s in self.executions],
                             "components": [[c.component, c.status, [v.identity for v in c.versions]]
                                            for c in self.components]})[:16]

    def as_dict(self) -> dict[str, Any]:
        rng = self.what_if_range
        return {"broker": self.broker, "plan": self.plan, "trade_date": self.trade_date.isoformat(), "side": self.side,
                "executions": [{"quantity": str(q), "price": str(p), "session": s.isoformat(), "value": str(q * p)}
                               for q, p, s in self.executions],
                "notional": str(self.notional), "components": [c.as_dict() for c in self.components],
                "usable_total": str(self.usable_total.quantize(Decimal("0.01"))), "complete": self.complete, "unresolved": list(self.unresolved),
                "what_if_low": None if rng is None else str(rng[0]), "what_if_high": None if rng is None else str(rng[1]),
                "identity": self.identity}


# --------------------------------------------------------------------------------------------- helpers
def _status_of_usable(r: C.MarketRuleVersion) -> Status:
    return "VERIFIED" if r.origin in (C.Origin.REAL, C.Origin.MANUAL) else "FIXTURE"


def _component_of(r: C.MarketRuleVersion) -> str | None:
    """Canonical component of a version (None: unnamed); raises ScopeError for an unparseable scope."""
    return canonical_component(r.rule_type, parse_scope(r.scope).get("component"))


def _price(r_list: Sequence[C.MarketRuleVersion], rt: C.RuleType, comp: str | None, side: str,
           ex: Sequence[tuple[Decimal, Decimal, date]], ctx: TradeContext, placed_on: date,
           allow: Iterable[C.Origin]) -> tuple[Decimal, tuple[Decimal, ...]]:
    """Charge and per-fill attribution of component (rt, comp) in a book of ``r_list`` (raises UnknownRule)."""
    book = RuleBook(list(r_list), allow_origins=frozenset(allow))
    req = [f"{rt.value}:{comp}"] if comp else [rt]
    oc = book.order_costs(side, ex, ctx, strict=True, required=req, placed_on=placed_on)  # type: ignore[arg-type]
    label = rt.value + (f":{comp}" if comp else "")
    total = sum((x.amount for x in oc.lines if x.component == label and x.kind == "charge"), ZERO)
    parts = tuple(sum((x.amount for x in e.lines if x.component == label), ZERO) for e in oc.executions)
    return total, parts


def _version(r: C.MarketRuleVersion, amount: Decimal | None, parts: tuple[Decimal, ...], reason: str = "") -> Version:
    return Version(r.rule_id, rule_identity(r), r.origin.value, r.verification.value, r.scope, dict(r.value),
                   r.effective_from, r.effective_to, r.primary_source, r.notes, amount, parts, reason)


def _what_if(r: C.MarketRuleVersion, rt: C.RuleType, comp: str | None, side: str, ex, ctx, placed_on) -> Version:
    """Price one not-usable version on its own (an in-memory FIXTURE copy in a one-rule book; never stored)."""
    try:
        amt, parts = _price([r.model_copy(update={"origin": C.Origin.FIXTURE})], rt, comp, side, ex, ctx, placed_on,
                            {C.Origin.FIXTURE})
        return _version(r, amt, parts)
    except UnknownRule as e:
        return _version(r, None, (), e.detail or str(e))


def _top_tier(rules: Sequence[C.MarketRuleVersion], rt: C.RuleType, comp: str | None, on: date, ctx: TradeContext,
              allow: Iterable[C.Origin]) -> tuple[list[C.MarketRuleVersion], list[str]]:
    """The versions RuleBook's selection would weigh for (rt, comp) on ``on`` in ``ctx``: allowed origin, effective,
    not excluded, scope matching the context, most specific, latest effective_from - per spelling of the obligation.
    When versions under two alias spellings both apply, RuleBook.get refuses a duplicate obligation (AmbiguousRule), so
    every spelling's top tier is returned and the caller reports a CONFLICT. Also the context attributes they lack."""
    allowed = frozenset(allow)
    tops: list[C.MarketRuleVersion] = []
    undecided: set[str] = set()
    for sp in component_spellings(rt, comp):
        t, need = _top_tier_spelling(rules, rt, sp, on, ctx, allowed)
        tops.extend(t)
        undecided.update(need)
    return tops, sorted(undecided)


def _top_tier_spelling(rules: Sequence[C.MarketRuleVersion], rt: C.RuleType, spelling: str | None, on: date,
                       ctx: TradeContext, allowed: frozenset[C.Origin]) -> tuple[list[C.MarketRuleVersion], list[str]]:
    match: list[tuple[C.MarketRuleVersion, int]] = []
    undecided: set[str] = set()
    for r in rules:
        if r.rule_type != rt or r.origin not in allowed or r.verification in EXCLUDED or r.effective_from > on or \
                (r.effective_to is not None and on >= r.effective_to):
            continue
        try:
            sc = parse_scope(r.scope)
        except ScopeError:
            continue
        if sc.get("component") != spelling:
            continue
        need, mismatch = [], False
        for k, v in sc.constraints:
            if k == "component":
                continue
            cv = ctx.value(k)
            if cv is None:
                need.append(k)
            elif cv != v:
                mismatch = True
                break
        if mismatch:
            continue
        if need:
            undecided.update(need)
            continue
        match.append((r, sc.specificity))
    if not match:
        return [], sorted(undecided)
    best = max(s for _, s in match)
    top = [r for r, s in match if s == best]
    latest = max(r.effective_from for r in top)
    return [r for r in top if r.effective_from == latest], sorted(undecided)


# --------------------------------------------------------------------------------------------- estimate
def estimate(rules: Sequence[C.MarketRuleVersion], *, side: Literal["BUY", "SELL"],
             executions: Sequence[tuple[Any, Any, date]], broker: str | None, plan: str | None,
             trade_date: date | None = None, allow_origins: Iterable[C.Origin] = (C.Origin.REAL,),
             obligations: Sequence[str] = DEFAULT_OBLIGATIONS, base_ctx: TradeContext | None = None) -> FeeEstimate:
    """Itemized fees of one order (``executions`` = its fills in order: quantity, price, session) placed on
    ``trade_date`` (default: the first fill's session) for ``broker`` / ``plan``. ``obligations`` are the mandatory
    components (``"TYPE:component"`` or a bare type, as in fee profiles); any other component with an applicable version
    is listed too (``required`` False)."""
    if side not in ("BUY", "SELL"):
        raise ValueError("side must be BUY or SELL")
    ex = tuple((D(q), D(p), s) for q, p, s in executions)
    if not ex:
        raise ValueError("an estimate needs at least one execution")
    if any(q <= 0 or p <= 0 for q, p, _ in ex):
        raise ValueError("execution quantity and price must be positive")
    placed_on = trade_date or ex[0][2]
    if any(s < placed_on for _, _, s in ex):
        raise ValueError("an execution cannot precede the trade date")
    ctx = (base_ctx or TradeContext(market="EGX", instrument="equity", currency="EGP")).with_(broker=broker, plan=plan)
    allow = frozenset(allow_origins)
    book = RuleBook(list(rules), allow_origins=allow)
    req_types, req_comps = _parse_required(obligations)

    # every (type, component) to show: the required ones, plus any component with a version for this type on this date
    wanted: list[tuple[C.RuleType, str | None, bool]] = []
    for rt in COST_RULES:
        present: set[str | None] = set()
        for r in rules:
            if r.rule_type == rt and r.verification not in EXCLUDED and r.effective_from <= placed_on \
                    and (r.effective_to is None or placed_on < r.effective_to):
                try:
                    present.add(_component_of(r))
                except ScopeError:
                    continue
        comps = {c for t, c in req_comps if t == rt}
        named = sorted(comps | {c for c in present if c is not None})
        for c in named:
            wanted.append((rt, c, c in comps or rt in req_types))
        if None in present or (rt in req_types and not named):
            wanted.append((rt, None, rt in req_types))

    out: list[ComponentEstimate] = []
    for rt, comp, required in wanted:
        label = rt.value + (f":{comp}" if comp else "")
        same = []
        for r in rules:
            try:
                if r.rule_type == rt and _component_of(r) == comp:
                    same.append(r)
            except ScopeError:
                continue
        strict_reason = ""
        try:
            used: C.MarketRuleVersion | None = book.get(rt, placed_on, ctx, component=comp)
        except UnknownRule as e:
            strict_reason = e.detail or str(e)
            used = None
        if used is not None:
            try:
                amt, parts = _price(same, rt, comp, side, ex, ctx, placed_on, allow)
                out.append(ComponentEstimate(label, rt.value, required, _status_of_usable(used), amt,
                                             (_version(used, amt, parts),), ""))
            except UnknownRule as e:   # usable version, but a term this order needs is undeclared (e.g. fee level)
                out.append(ComponentEstimate(label, rt.value, required, "MISSING", None,
                                             (_version(used, None, (), e.detail or str(e)),), e.detail or str(e)))
            continue
        top, need = _top_tier(rules, rt, comp, placed_on, ctx, allow)
        if not top and not need and not required:
            continue   # an optional component with no version for this context (e.g. another plan's row) is not owed
        if need and not top:
            out.append(ComponentEstimate(label, rt.value, required, "MISSING", None, (),
                                         f"applicability unknown: choose a {' and a '.join(need)}"))
        elif not top:
            out.append(ComponentEstimate(label, rt.value, required, "MISSING", None, (),
                                         f"no version applies on {placed_on} ({strict_reason})"))
        elif len(top) > 1:
            out.append(ComponentEstimate(label, rt.value, required, "CONFLICT", None,
                                         tuple(_what_if(r, rt, comp, side, ex, ctx, placed_on) for r in
                                               sorted(top, key=lambda r: r.rule_id)),
                                         f"{len(top)} versions tie (same scope and effective date); none is chosen"))
        else:
            v = _what_if(top[0], rt, comp, side, ex, ctx, placed_on)
            out.append(ComponentEstimate(label, rt.value, required, "UNVERIFIED", v.amount, (v,),
                                         strict_reason if v.amount is not None else f"{strict_reason}; {v.reason}"))
    notional = sum((q * p for q, p, _ in ex), ZERO)
    return FeeEstimate(broker, plan, placed_on, side, ex, notional, tuple(out))


# --------------------------------------------------------------------------------------------- catalogue and options
def catalogue_rules(path: Any) -> list[C.MarketRuleVersion]:
    """Rows of the public rule catalogue (``config/market_rules_public.csv``) as REAL research candidates, read only and
    never stored. A row is VERIFIED only when it says so and carries primary evidence (``sha256:``); anything else is
    UNVERIFIED. A malformed row is skipped (the catalogue is research material, not a run input)."""
    import csv
    import json
    from pathlib import Path

    out: list[C.MarketRuleVersion] = []
    with Path(path).open(encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            try:
                if (r.get("verification") or "").strip().upper() in ("REJECTED", "SUPERSEDED", "QUARANTINED"):
                    continue   # never a candidate (RuleBook excludes these versions too)
                src = (r.get("primary_source") or "").strip() or None
                verified = (r.get("verification") or "").strip().upper() == "VERIFIED" and bool(src) and \
                    C.PRIMARY_EVIDENCE_RE.search(src or "") is not None
                basis = (r.get("effective_from_basis") or "").strip()
                notes = (r.get("notes") or "").strip()
                out.append(C.MarketRuleVersion(
                    rule_id=r["rule_id"], rule_type=C.RuleType(r["rule_type"].strip().upper()), scope=r["scope"],
                    value=json.loads(r["value_json"]), effective_from=date.fromisoformat(r["effective_from"]),
                    effective_to=date.fromisoformat(r["effective_to"]) if (r.get("effective_to") or "").strip() else None,
                    origin=C.Origin.REAL, primary_source=src,
                    verification=C.Verification.VERIFIED if verified else C.Verification.UNVERIFIED,
                    notes=(f"[effective_from basis: {basis}] " if basis else "") + notes or None))
            except (KeyError, ValueError, TypeError):
                continue
    return out


def broker_plans(rules: Sequence[C.MarketRuleVersion]) -> list[tuple[str, str | None]]:
    """(broker, plan) pairs some cost version is scoped to (plan None: a broker-wide version)."""
    seen: set[tuple[str, str | None]] = set()
    for r in rules:
        if r.rule_type not in COST_RULES:
            continue
        try:
            sc = parse_scope(r.scope)
        except ScopeError:
            continue
        if sc.get("broker"):
            seen.add((str(sc.get("broker")), sc.get("plan")))
    return sorted(seen, key=lambda x: (x[0], x[1] or ""))


__all__ = ["ComponentEstimate", "DEFAULT_OBLIGATIONS", "FeeEstimate", "Version", "broker_plans", "catalogue_rules",
           "estimate", "rule_identity"]
