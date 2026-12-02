"""``egx-exec-rules/1``: the owner's 2026-12-02 EGX execution assumptions as a RuleBook for ``execution.replay.simulate``.

Status OWNER_SUPPLIED: none of these is a verified exchange rule or tick table. Rows carry Origin.FIXTURE so no REAL
claim can be built on them (the RuleBook only uses them when it is told to allow FIXTURE), and every run returns the
assumptions it used. Defaults: daily price limit +-10% (per-security override, e.g. 20%), settlement T+2 sessions, tick
0.001 EGP (flag ``TICK_ASSUMED``: no verified tick table exists in the repo), participation cap 10% of session volume,
lot 1. Each rule is optional: a disabled limit is a +-1000% band, settlement 0 sessions, participation 100%.
Pass ``params = ReplayParams(context_for=ctx_for, round_to_tick=tick is not None, ...)`` with the returned context.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any, Mapping

from egxlab import contracts as C
from egxlab.execution.rules import LAB_SCOPE, RuleBook

VERSION = "egx-exec-rules/1"
STATUS = "OWNER_SUPPLIED"
_EFFECTIVE = date(2000, 1, 1)


def egx_exec_rulebook(*, price_limit: Decimal | str | None = "0.10", limit_overrides: Mapping[str, str] | None = None,
                      settlement_sessions: int | None = 2, tick: Decimal | str | None = "0.001",
                      participation: Decimal | str | None = "0.10", lot: int = 1):
    """Return (RuleBook, context_for, assumptions). ``None`` switches a rule off."""
    overrides = dict(limit_overrides or {})

    def rule(name: str, rt: C.RuleType, value: dict[str, Any], scope: str = "sim") -> C.MarketRuleVersion:
        return C.MarketRuleVersion(rule_id=f"{VERSION}:{name}", rule_type=rt, scope=scope, value=value,
                                   effective_from=_EFFECTIVE, origin=C.Origin.FIXTURE, notes=f"{STATUS} 2026-12-02")

    def band(x: Decimal | str | None) -> dict[str, str]:
        v = "1000" if x is None else str(x)
        return {"up": v, "down": v}

    rules = [rule("LOT", C.RuleType.LOT_SIZE, {"lot": lot}),
             rule("PRICE_LIMIT", C.RuleType.PRICE_LIMIT, band(price_limit)),
             rule("SETTLEMENT", C.RuleType.SETTLEMENT_LAG_SESSIONS, {"sessions": settlement_sessions or 0}),
             rule("MAX_PARTICIPATION", C.RuleType.MAX_PARTICIPATION,
                  {"cap": "1" if participation is None else str(participation)}),
             rule("TICK", C.RuleType.TICK_SIZE, {"bands": [[None, str(tick if tick is not None else "0.001")]]})]
    # an override applies to one security only: the context carries the security id as its segment
    rules += [rule(f"PRICE_LIMIT:{sec}", C.RuleType.PRICE_LIMIT, band(v), scope=f"segment={sec}")
              for sec, v in overrides.items()]
    assumptions = {"rules": VERSION, "status": STATUS, "verified_tariff": False,
                   "price_limit": None if price_limit is None else str(price_limit),
                   "limit_overrides": {k: str(v) for k, v in overrides.items()},
                   "settlement_sessions": settlement_sessions, "tick": None if tick is None else str(tick),
                   "participation": None if participation is None else str(participation), "lot": lot,
                   "flags": ["TICK_ASSUMED"] if tick is not None else []}
    return (RuleBook(rules, allow_origins={C.Origin.FIXTURE}),
            lambda sec: LAB_SCOPE.with_(segment=sec), assumptions)


__all__ = ["STATUS", "VERSION", "egx_exec_rulebook"]
