"""Deterministic offline provider for the exploratory loop (labelled fixture: no network, no spending).

It reads the evidence packet or result view inside ``<evidence>`` tags, as a model would, and answers with fixed rules.
That lets the whole loop be exercised and tested without API calls. Its outputs are marked ``is_mock`` and its usage
as unknown. They demonstrate software behaviour. They are not research judgement and carry no investment meaning.

Researcher rules, applied to the packet's focus experiment in this order:
1. **No earlier experiment:** 20-session cross-sectional momentum, citing the campaign's sources.
2. **Positive before the fee stress but not at doubled fees, rebalance under 10 sessions:** the same rules,
   rebalanced half as often.
3. **Plain momentum fails the interval or deflated-Sharpe check:** volatility-scaled momentum.
4. **Momentum-type signal that still fails those checks:** a 60-session lookback.
5. **Regime breakdown with enough sessions in both labels, DOWN worse than UP:** a trend-gated signal. The
   restricted interface cannot express it, so software blocks it honestly.
6. **Otherwise:** no proposal.

Every rule skips a configuration that the packet shows was already tested. ``script`` replaces the rules with fixed
outputs for adversarial tests.
"""
from __future__ import annotations

import json
import re
from typing import Any

from egxlab.agents.providers import ProviderResult, RunBudget
from egxlab.contracts import canonical_json

MOM = {"op": "ts_return", "args": [{"field": "close"}], "window": 20}
MOM60 = {"op": "ts_return", "args": [{"field": "close"}], "window": 60}
VOLMOM = {"op": "div", "args": [MOM, {"op": "ts_std", "args": [{"op": "ts_log_return", "args": [{"field": "close"}],
                                                                "window": 1}], "window": 20}]}
TREND_GATED = {"op": "where", "args": [{"op": "market_trend", "args": [{"field": "close"}], "window": 60}, MOM, {"const": 0}]}
_EVIDENCE = re.compile(r"<evidence>\n(.*)\n</evidence>", re.S)


def _payload(user: str) -> dict[str, Any]:
    m = _EVIDENCE.search(user)
    return json.loads(m.group(1)) if m else {}


def _pct(v: Any) -> str:
    return f"{float(v) * 100:.4g}%"


def _f(v: Any) -> str:
    return f"{float(v):.4g}"


def researcher_rules(packet: dict[str, Any]) -> dict[str, Any]:
    from egxlab.research.evidence import canonical_expr, required_fields, strategy_variants

    items = packet.get("items", [])
    by_id = {it["item_id"]: it for it in items}
    sources = [it["item_id"] for it in items if it["kind"] == "source"]
    focus = by_id.get(packet.get("focus_item") or "")

    def tried(expr: dict, params: dict, grid: list) -> bool:
        vs = sorted(canonical_json(v) for v in strategy_variants(params, grid))
        ce = canonical_expr(expr)
        return any(it.get("expr") and canonical_expr(it["expr"]) == ce
                   and sorted(canonical_json(v) for v in it.get("variants") or []) == vs for it in items)

    cands: list[dict[str, Any]] = []
    if focus is None:
        cands.append(dict(
            title="20-session cross-sectional momentum", kind="new", cites=sources, parent_item="", expr=MOM,
            params={"rebalance": 5}, grid=[{"top_k": 2}, {"top_k": 3}],
            mechanism="Securities with the strongest 20-session price change may keep outperforming over the next "
                      "rebalance period (cross-sectional momentum, as described in the cited source).",
            differs_from="First experiment of this campaign; the packet holds no earlier experiment.",
            falsification="The after-fee mean is not above zero with its 90% interval, or the edge disappears at "
                          "doubled fees.",
            why_worth_cost="A simple, widely documented baseline: its result sets the reference for later variants."))
    elif focus.get("outcome") in ("PASSED_CHECKS", "FAILED_CHECKS"):
        fc = set(focus.get("failed_checks") or [])
        variants = focus.get("variants") or [{}]
        reb = int(variants[0].get("rebalance", 5))
        grid = [{"top_k": k} for k in sorted({int(v.get("top_k", 3)) for v in variants})]
        expr = focus.get("expr") or MOM
        fid = focus["item_id"]
        if "net_mean_2x_cost" in fc and (focus.get("metrics") or {}).get("net_mean", 0) > 0 and reb < 10:
            cands.append(dict(
                title=f"{focus.get('title') or 'Momentum'}, rebalanced every {reb * 2} sessions", kind="variant",
                cites=[fid], parent_item=fid, expr=expr, params={"rebalance": reb * 2}, grid=grid,
                mechanism="Fee drag: the earlier run lost its edge at doubled fees. Rebalancing half as often halves "
                          "the number of orders, so if fees explain the shortfall the doubled-fee mean should improve.",
                differs_from="Same signal and selection grid; only the rebalance interval changes.",
                falsification="The mean at doubled fees stays at or below zero, which contradicts the fee-drag explanation.",
                why_worth_cost="One parameter change isolates the fee-drag explanation at the cost of a few trials."))
        if fc & {"net_mean_ci_low", "deflated_sharpe_prob"} and canonical_expr(expr) == canonical_expr(MOM):
            cands.append(dict(
                title="Volatility-scaled 20-session momentum", kind="new", cites=[fid], parent_item=fid, expr=VOLMOM,
                params={"rebalance": reb}, grid=grid,
                mechanism="Ranking on momentum per unit of recent volatility may favour steadier trends over noisy "
                          "jumps, which could narrow the interval of the after-fee mean.",
                differs_from="Divides the earlier signal by its 20-session volatility; rebalance and grid unchanged.",
                falsification="The interval of the after-fee mean still includes zero, or the deflated Sharpe "
                              "probability does not improve.",
                why_worth_cost="Tests a common explanation for unstable momentum results with one new signal."))
        if fc & {"net_mean_ci_low", "deflated_sharpe_prob"} and canonical_expr(expr) != canonical_expr(MOM60):
            cands.append(dict(
                title="60-session cross-sectional momentum", kind="variant", cites=[fid], parent_item=fid, expr=MOM60,
                params={"rebalance": reb}, grid=grid,
                mechanism="A longer lookback may capture slower trends and trade less on short-lived moves.",
                differs_from="Plain momentum with a 60-session lookback instead of 20.",
                falsification="The interval of the after-fee mean still includes zero.",
                why_worth_cost="A single lookback change checks whether the horizon, not the idea, is the problem."))
        rows = {r["label"]: r for r in (focus.get("regimes") or {}).get("rows", [])}
        up, down = rows.get("UP"), rows.get("DOWN")
        if up and down and not up["small_sample"] and not down["small_sample"] and down["mean"] < up["mean"]:
            cands.append(dict(
                title="Momentum switched off in falling markets", kind="new", cites=[fid], parent_item=fid,
                expr=TREND_GATED, params={"rebalance": reb}, grid=grid,
                mechanism="Returns were lower in sessions labelled DOWN; a market-trend filter might avoid them. This "
                          "is an untested hypothesis, not a finding.",
                differs_from="Adds a market-level trend condition to the earlier momentum signal.",
                falsification="Returns in DOWN sessions do not improve once the filter is applied.",
                why_worth_cost="It directly tests the regime observation, if the interface can express it."))
    for c in cands:
        if not tried(c["expr"], c["params"], c["grid"]):
            if packet.get("supported", {}).get("source_before"):
                c["cites"] = list(dict.fromkeys([*c["cites"], *sources]))
            c["required_data"] = required_fields(c["expr"], strategy_variants(c["params"], c["grid"]))
            c["horizon_sessions"] = int(c["params"]["rebalance"])
            return {"proposals": [c], "no_proposal_reason": ""}
    why = ("the focus experiment ended without a statistical result" if focus is not None
           and focus.get("outcome") not in ("PASSED_CHECKS", "FAILED_CHECKS") else
           "every rule-based next step for this evidence has already been tested")
    return {"proposals": [], "no_proposal_reason": f"No defensible next experiment: {why}."}


def critic_rules(view: dict[str, Any]) -> dict[str, Any]:
    """The fixture critic answers exactly like the software checklist (``research.loop.checklist_critique``)."""
    from egxlab.research.loop import checklist_critique

    return checklist_critique(view)


class FixtureResearchProvider:
    """Provider protocol implementation for the loop's two roles; labelled mock, usage unknown, never billed."""

    name = "fixture"
    model = "fixture-rules/1"

    def __init__(self, script: dict[str, list[dict[str, Any]]] | None = None):
        self.script = {k: list(v) for k, v in (script or {}).items()}
        self.calls: list[dict[str, Any]] = []

    def complete(self, *, role: str, system: str, user: str, schema: dict[str, Any], max_output_tokens: int,
                 budget: RunBudget) -> ProviderResult:
        # Reserved and settled like a real request (so the loop's accounting is exercised offline), but nothing is sent:
        # no token estimate is charged and usage is recorded as unknown.
        att = budget.reserve(role=role, provider=self.name, model=self.model, system=system, user=user,
                             max_output_tokens=0, is_mock=True, est_input_tokens=0)
        self.calls.append({"role": role, "system": system, "user": user})
        key = "researcher" if role.startswith("Strategy Researcher") else "critic"
        payload = _payload(user)
        if self.script.get(key):
            entry = self.script[key].pop(0)
            data = entry(payload) if callable(entry) else entry
        else:
            data = researcher_rules(payload) if key == "researcher" else critic_rules(payload)
        return budget.settle(att, outcome="RESPONSE_OK", data=data)


__all__ = ["FixtureResearchProvider", "researcher_rules", "critic_rules", "MOM", "MOM60", "VOLMOM", "TREND_GATED"]
