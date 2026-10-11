"""Evidence binding (``evidence-binding/1``): approval evidence must be evidence for the strategy actually proposed.

At ``9fc87f3`` the runner's walk-forward selection concatenated the test segments of whichever variant each fold chose
(independently simulated books, no transition costs, DR-006) and kept only the last fold's ``deployable_params``. The
workflow packaged that last static variant with the stitched metrics, and ``approve`` trusted the packet's
``all_passed`` computed from caller-supplied metrics. The daily conversion kept ``expr``, ``top_k``, ``min_adv_value`` and
``rebalance_sessions`` and silently dropped ``liq_window``, ``cash_buffer``, ``min_trade_frac`` and ``price_basis``.

Three evaluation units are kept apart:

* ``FIXED_CANDIDATE``: one pre-specified candidate (a single distinct variant). Its out-of-sample series is one
  continuous replay of that candidate on the test segments. This is the only unit a static approval can rest on.
* ``STITCHED_SELECTION_DIAGNOSTIC``: a selection among several candidates. Useful research, but it is evidence about
  a selection procedure scored by stitching, not about the last selected static variant (whose choice used earlier
  test segments), and not a continuous-policy result. Blocking for approval.
* ``ADAPTIVE_POLICY``: a per-fold selection policy evaluated as one continuous book. Since DR-009 (2026-10-09) the
  runner's opt-in ``continuous_policy`` stage produces it; the daily lane runs one static candidate, never a policy, so it
  stays blocking. A continuous FIXED_CANDIDATE is the unit ``daily-lane/2`` can run.

``bind_selection`` derives the canonical strategy identity (expression, every runner parameter and the execution
assumptions) from the *stored* selection trial and records it with the trial's hash. ``strategy_spec`` is the lossless
daily specification. ``verify_for_approval`` re-derives everything from stored records (identity, specification, metrics,
gates, holdout count, input hashes, unit); a packet without a binding is legacy and is refused, never defaulted to
eligible. ``daily_use_problems`` repeats that check where the daily lane uses an approval and adds
``daily_lane_support``: behaviour the daily lane does not implement exactly as evaluated is refused with a reason, never
replaced by a default. Approval also requires (independent review of 2026-10-08):
* gate thresholds no laxer than the governance default (the packet's own spec is the builder's choice) and stored metrics
  that pass both;
* the runner's search accounting on the selection trial (family count matching the store, the D1 rule: no deflated
  Sharpe without two trial Sharpes);
* the hypothesis in PROMOTION_CANDIDATE status (a loop RESEARCH_CANDIDATE is "not approvable as is");
* the packet's family and its trials matching the evidence's family.

DSR and the gates themselves are unchanged; none of this certifies independence or profitability. The binding is not a
signature: it re-derives from stored records, so someone with write access to the store could still forge consistent
records (as with research memory, DR-007).
"""
from __future__ import annotations

import json
from typing import Any, Literal

from pydantic import Field

from egxlab import contracts as C
from egxlab.contracts import Record, canonical_json, content_hash
from egxlab.db.store import Store
from egxlab.execution import definition as DEF
from egxlab.features.spec import expr_from_formula

BINDING_VERSION = "evidence-binding/1"
SPEC_VERSION = "strategy-spec/2"
DAILY_LANE_VERSION = "daily-lane/1"
# daily-lane/2 runs an execution-definition (DEF.DEFINITION_VERSION) FIXED_CANDIDATE evaluated as one continuous book (DR-009): the decision,
# eligibility, sizing, rebalance timing, order lifetime and corporate-action boundaries are the research replay's own code
DAILY_LANE_V2 = "daily-lane/2"
CONTINUOUS_STAGE, CANDIDATE_STAGE = "continuous_policy", "continuous_candidate"
CONTINUOUS_KIND = f"{DEF.DEFINITION_VERSION} in one continuous book (research.continuous.run_continuous)"
# The search snapshot an approval decision may rest on: the selection must still be its family's latest trial. A later
# trial (any hypothesis, any outcome) changes the search accounting the packet was judged on, so every new promotion,
# approval and daily use of an approval is refused until the strategy is re-evaluated. No frozen-deployment scope that
# survives later research is defined; old packets and approvals stay as records.
SEARCH_FRESHNESS_VERSION = "search-freshness/1"
STRATEGY_KIND = "long-only top-k equal-weight replay (research.runner.simulate_variant)"
PARAM_KEYS = ("cash_buffer", "liq_window", "min_adv_egp", "min_trade_frac", "price_basis", "rebalance", "top_k")
EXECUTION_KEYS = ("knowledge", "allow_rule_origins", "required_cost_rules", "cost_profile", "broker", "broker_plan",
                  "initial_cash")
Unit = Literal["FIXED_CANDIDATE", "STITCHED_SELECTION_DIAGNOSTIC", "ADAPTIVE_POLICY"]
DEMO_DEMONSTRATION_PACKET = "demo-unvalidated"     # pipeline.register_demo_strategy: the labelled DEMO interface demo


class EvidenceBinding(Record):
    binding_id: str
    version: str = BINDING_VERSION
    hypothesis_id: str
    family: str
    origin: C.Origin
    selection_trial_id: str
    selection_trial_hash: str
    variant_trial_ids: list[str] = Field(default_factory=list)
    evaluation_unit: Unit
    unit_reasons: list[str] = Field(default_factory=list)
    fold_selections: list[int] = Field(default_factory=list)
    strategy_identity: str
    identity_body: dict[str, Any]
    metrics_hash: str
    data_hash: str
    config_hash: str
    code_revision: str
    approvable: bool
    blocking: list[str] = Field(default_factory=list)
    daily_lane: dict[str, Any] = Field(default_factory=dict)


def unit_problems(unit: str) -> list[str]:
    if unit == "FIXED_CANDIDATE":
        return []
    if unit == "ADAPTIVE_POLICY":
        return ["EVALUATION_UNIT_NOT_APPROVABLE: ADAPTIVE_POLICY: continuous-replay/1 evaluates the selection policy as one "
                "book, but the daily lane runs one static candidate, not a per-fold selection policy, so the policy is "
                "not deployable"]
    return [f"EVALUATION_UNIT_NOT_APPROVABLE: {unit}: stitched test segments of a selection among candidates support "
            "neither the last selected static variant nor a continuous adaptive policy"]


def fold_picks(t: C.TrialRecord) -> tuple[list[int], list[str]]:
    """The per-fold candidate indices a selection trial recorded, validated, never coerced: every fold must be an object
    whose ``selected_variant`` is a JSON integer (not a bool, a float such as 0.75 or 1.0, or a string); a fold without
    one is invalid, never skipped. Invalid folds give a reason and no picks; no folds at all give no picks (the caller
    reports the record incomplete); range is checked by the caller against the candidates."""
    folds = (t.split_spec or {}).get("folds") if isinstance(t.split_spec, dict) else None
    if folds is None or folds == []:
        return [], []
    if not isinstance(folds, list):
        return [], [f"SELECTION_INDEX_INVALID: folds is {type(folds).__name__}, not a list of per-fold selections"]
    entries = [f.get("selected_variant", "<missing>") if isinstance(f, dict) else f"<{type(f).__name__} fold>" for f in folds]
    bad = [g for g in entries if isinstance(g, bool) or not isinstance(g, int)]
    if bad:
        return [], [f"SELECTION_INDEX_INVALID: per-fold selected_variant values {bad[:3]!r} are not integral candidate "
                    "indices; the stored selection is withheld, never truncated, coerced or skipped"]
    return list(entries), []


def _derive_continuous(t: C.TrialRecord) -> dict[str, Any]:
    """A ``continuous_policy`` trial (DR-009): one candidate is a FIXED_CANDIDATE replayed as one continuous book; several
    are an ADAPTIVE_POLICY (one book, point-in-time selection), which the daily lane cannot run. The identity covers the
    full execution definition and the market rules in force when it was evaluated."""
    cfg = t.config or {}
    problems: list[str] = []
    cands = [dict(c) for c in cfg.get("candidates") or [] if isinstance(c, dict)]
    sched = cfg.get("schedule") if isinstance(cfg.get("schedule"), dict) else {}
    sels = sched.get("selections") if isinstance(sched.get("selections"), list) else []
    picks = [s.get("active") if isinstance(s, dict) else None for s in sels]
    if not cands or len(cands) != len(cfg.get("candidates") or []) or not sels or any(
            isinstance(g, bool) or not isinstance(g, int) or not 0 <= g < len(cands) for g in picks):
        problems.append("SELECTION_RECORD_INCOMPLETE: the continuous schedule's candidates or per-fold selections are "
                        "missing or invalid")
        picks = []
    if not sched or content_hash(sched) != cfg.get("schedule_hash"):
        problems.append("SCHEDULE_HASH_MISMATCH: the recorded schedule does not match its recorded hash")
    if [{k: v for k, v in c.items() if k != "definition_id"} for c in sched.get("candidates") or []] != cands:
        problems.append("SCHEDULE_CANDIDATES_MISMATCH: the schedule's candidates are not the trial's candidates")
    unit = "FIXED_CANDIDATE" if len(cands) == 1 else "ADAPTIVE_POLICY"
    if cfg.get("unit") != unit:
        problems.append(f"UNIT_MISMATCH: recorded {cfg.get('unit')!r}, the candidates make it {unit}")
    try:
        expr = expr_from_formula(cfg.get("formula") or {})
    except Exception as e:  # noqa: BLE001 - an invalid formula cannot identify a strategy
        expr, problems = None, problems + [f"FORMULA_INVALID: {type(e).__name__}: {e}"]
    if expr is not None and any(c.get("expr") != expr for c in cands):
        problems.append("FORMULA_MISMATCH: a candidate's expression is not the hypothesis formula")
    if any(c.get("version") != DEF.DEFINITION_VERSION for c in cands):
        problems.append(f"EXECUTION_DEFINITION_UNSUPPORTED: a candidate is not an {DEF.DEFINITION_VERSION} body")
    chosen = cands[picks[-1]] if picks else (cands[0] if cands else {})
    if unit == "FIXED_CANDIDATE":
        reasons = ["one pre-specified candidate replayed as one continuous book (continuous-replay/1): flat at the first "
                   "decision, the decision, sizing, rebalance timing, order lifetime and corporate-action boundaries of "
                   f"{DEF.DEFINITION_VERSION}, after modeled fees"]
    else:
        reasons = [f"a point-in-time selection among {len(cands)} candidates evaluated as one continuous book; per-fold "
                   f"choices {picks}", "the daily lane runs one static candidate, not this policy"]
    body = {"kind": CONTINUOUS_KIND, "expr": chosen.get("expr"),
            "params": {k: (chosen.get("params") or {}).get(k) for k in PARAM_KEYS},
            "execution": {k: cfg.get(k) for k in EXECUTION_KEYS},
            "definition": chosen if unit == "FIXED_CANDIDATE" else None,
            "policy": None if unit == "FIXED_CANDIDATE" else {
                "candidates": [DEF.definition_id(c) for c in cands], "selection": cfg.get("selection_rule"),
                "schedule_hash": cfg.get("schedule_hash")},
            "rules_in_force": cfg.get("rules_in_force")}
    return {"unit": unit, "reasons": reasons, "picks": picks, "body": body,
            "identity": "sid_" + content_hash(body)[:24], "problems": problems}


def derive(selection: C.TrialRecord) -> dict[str, Any]:
    """Everything a binding states, re-derived from one stored walk-forward selection trial (or, DR-009, one
    ``continuous_policy`` trial)."""
    cfg = selection.config or {}
    if cfg.get("stage") == CONTINUOUS_STAGE:
        return _derive_continuous(selection)
    problems: list[str] = []
    if cfg.get("stage") != "walk_forward_selection":
        problems.append(f"NOT_A_SELECTION_TRIAL: trial {selection.trial_id} is stage {cfg.get('stage')!r}")
    variants = [dict(v) for v in cfg.get("variants") or []]
    picks, invalid = fold_picks(selection)
    problems += invalid
    distinct = {content_hash(v) for v in variants}
    if not variants or not picks or any(not 0 <= g < len(variants) for g in picks):
        if not invalid:
            problems.append("SELECTION_RECORD_INCOMPLETE: variants or per-fold selections are missing or out of range")
        picks = []                                         # no choice is reported that the record does not validly make
        unit, reasons, params = "STITCHED_SELECTION_DIAGNOSTIC", ["the selection record is incomplete"], dict(cfg.get("deployable_params") or {})
    else:
        params = variants[picks[-1]]
        if cfg.get("deployable_params") != params:
            problems.append("DEPLOYABLE_PARAMS_MISMATCH: deployable_params differ from the last fold's selected variant")
        if len(distinct) == 1:
            unit, reasons = "FIXED_CANDIDATE", ["one pre-specified candidate: its out-of-sample series is one continuous "
                                                "replay of that candidate on the test segments"]
        else:
            unit = "STITCHED_SELECTION_DIAGNOSTIC"
            reasons = [f"selection among {len(distinct)} candidate variants; per-fold choices {picks}",
                       "the out-of-sample series concatenates test segments of independently simulated variants: no "
                       "continuous book across switches and no transition costs (DR-006)",
                       f"the last fold's choice (variant {picks[-1]}) was made using earlier test segments, so they are "
                       "not out-of-sample evidence for that static variant",
                       "a per-fold selection policy is not run by the daily lane, and continuous-policy replay is not "
                       "implemented"]
    try:
        expr = expr_from_formula(cfg.get("formula") or {})
    except Exception as e:  # noqa: BLE001 - an invalid formula cannot identify a strategy
        expr, problems = None, problems + [f"FORMULA_INVALID: {type(e).__name__}: {e}"]
    body = {"kind": STRATEGY_KIND, "expr": expr, "params": {k: params.get(k) for k in PARAM_KEYS},
            "execution": {k: cfg.get(k) for k in EXECUTION_KEYS}}
    return {"unit": unit, "reasons": reasons, "picks": picks, "body": body,
            "identity": "sid_" + content_hash(body)[:24], "problems": problems}


def _context_diffs(v: C.TrialRecord, t: C.TrialRecord) -> list[str]:
    """How supporting trial ``v`` differs from evidence trial ``t`` in what both must share (formula, execution
    assumptions, hypothesis/family/origin, data and code, research window, rules, universe, context manifest, order)."""
    vc, cfg, diffs = v.config or {}, t.config or {}, []
    if vc.get("formula") != cfg.get("formula"):
        diffs.append("formula")
    if any(vc.get(k) != cfg.get(k) for k in EXECUTION_KEYS + ("origin", "research_end")):
        diffs.append("execution assumptions")
    if (v.hypothesis_id, v.family, v.origin) != (t.hypothesis_id, t.family, t.origin):
        diffs.append("hypothesis/family/origin")
    if (v.data_hash, v.code_revision) != (t.data_hash, t.code_revision):
        diffs.append("data/code")
    if (v.split_spec or {}).get("research") != (t.split_spec or {}).get("research"):
        diffs.append("research window")
    if sorted(set(v.rule_versions or [])) != sorted(set(t.rule_versions or [])):
        diffs.append("execution rules")
    if v.universe_version != t.universe_version:
        diffs.append("universe")
    if vc.get("context_manifest") != cfg.get("context_manifest"):
        diffs.append("context manifest")
    if v.trial_number >= t.trial_number:
        diffs.append("order")
    return diffs


# ------------------------------------------------------------------ comparison context (audit of 2423501, F2)
COMPARISON_CONTEXT_VERSION = "comparison-context/1"
# invariant evaluation assumptions shared by every comparable trial; candidate parameters and expressions are not part of
# it, so legitimately distinct candidates of the registered family stay comparable
CONTEXT_EXECUTION_KEYS = ("knowledge", "allow_rule_origins", "required_cost_rules", "cost_profile", "broker", "broker_plan",
                          "initial_cash", "research_end", "holdout_sessions")
CONTEXT_EVIDENCE_KEYS = ("availability_sha256", "calendar_sha256", "actions_sha256", "cost_identity")


def comparison_context(*, origin: str, cfg: dict[str, Any], data_hash: str, code_revision: str, rule_versions: Any,
                       universe_version: str, research: Any, evidence: dict[str, Any]) -> dict[str, Any]:
    """``comparison-context/1``: what must be identical for two continuous candidate Sharpes to share one spread.
    - the information clock and data origin, and every execution assumption (cost profile, broker and plan, rule origins,
      required cost rules, initial cash, research end and holdout);
    - the data (bar hash), its availability evidence (when each version was recorded or available), the calendar, the
      corporate actions and the effective cost identity (``evidence``);
    - the code revision, the rule versions and universe (with the context manifest's content hashes);
    - the research window and the replay basis (first decision, end, cadence, initial cash)."""
    ctx = {"version": COMPARISON_CONTEXT_VERSION, "origin": origin, **{k: cfg.get(k) for k in CONTEXT_EXECUTION_KEYS},
           "data_hash": data_hash, "code_revision": code_revision, "rule_versions": sorted(set(rule_versions or [])),
           "universe_version": universe_version, "context_manifest": cfg.get("context_manifest"),
           "research": list(research) if isinstance(research, (list, tuple)) else research,
           "basis_hash": cfg.get("basis_hash"), "evidence": {k: (evidence or {}).get(k) for k in CONTEXT_EVIDENCE_KEYS}}
    return json.loads(canonical_json(ctx))       # the stored (JSON) form, so in-memory and stored contexts compare equal


def comparison_context_problems(t: C.TrialRecord) -> list[str]:
    """Whether trial ``t`` carries a ``comparison-context/1`` that its own record implies (empty: valid). A trial recorded
    before the contract has none and is never comparable: its context cannot be verified and is not upgraded."""
    cfg = t.config or {}
    ctx = cfg.get("comparison_context")
    if not isinstance(ctx, dict) or ctx.get("version") != COMPARISON_CONTEXT_VERSION:
        return [f"COMPARISON_CONTEXT_MISSING: trial {t.trial_id} records no {COMPARISON_CONTEXT_VERSION} (recorded before "
                "it, or incomplete); its evaluation context cannot be verified, so it is never comparable"]
    expect = comparison_context(origin=t.origin.value, cfg=cfg, data_hash=t.data_hash, code_revision=t.code_revision,
                                rule_versions=t.rule_versions, universe_version=t.universe_version,
                                research=(t.split_spec or {}).get("research"), evidence=ctx.get("evidence") or {})
    out = []
    diff = sorted(k for k in set(ctx) | set(expect) if ctx.get(k) != expect.get(k))
    if diff:
        out.append(f"COMPARISON_CONTEXT_INVALID: trial {t.trial_id}'s recorded context differs from its own record in "
                   f"{', '.join(diff)}")
    if any(not (ctx.get("evidence") or {}).get(k) for k in CONTEXT_EVIDENCE_KEYS):
        out.append(f"COMPARISON_CONTEXT_INVALID: trial {t.trial_id}'s context lacks availability, calendar, action or "
                   "cost evidence")
    if content_hash(ctx) != cfg.get("comparison_context_hash"):
        out.append(f"COMPARISON_CONTEXT_INVALID: trial {t.trial_id}'s context does not match its recorded hash")
    if content_hash(cfg) != t.config_hash:
        out.append(f"COMPARISON_CONTEXT_INVALID: trial {t.trial_id}'s configuration does not match its recorded "
                   "config_hash")
    return out


def _comparable(v: C.TrialRecord, family: str, before: int, context: dict[str, Any] | None) -> bool:
    vc = v.config or {}
    return (context is not None and v.family == family and v.trial_number < before and vc.get("stage") == CANDIDATE_STAGE
            and v.status == C.TrialStatus.SUCCEEDED and v.metrics.get("sharpe") is not None
            and not comparison_context_problems(v) and vc.get("comparison_context") == context)


def comparable_candidates(store: Store, family: str, before: int, context: dict[str, Any]) -> dict[str, C.TrialRecord]:
    """The stored candidate trials whose Sharpes may share one spread with an evaluation in ``context`` (trial number
    ``before``): the family's SUCCEEDED ``continuous_candidate`` trials recorded earlier, each with a valid
    ``comparison-context/1`` equal to ``context``; one per distinct definition (its first such trial). The runner and
    approval verification both use this function. Raw search counts are separate and count every trial."""
    from egxlab.research import registry as REG

    first: dict[str, C.TrialRecord] = {}
    for v in sorted(REG.family_trials(store, family), key=lambda x: x.trial_number):
        if _comparable(v, family, before, context):
            first.setdefault(str((v.config or {}).get("definition_id")), v)
    return first


def _continuous_support_problems(store: Store, t: C.TrialRecord) -> list[str]:
    """A ``continuous_policy`` trial's own ``continuous_candidate`` trials (one per candidate, on the same basis) must
    exist and match its candidates and context; a selected candidate's trial must have SUCCEEDED. The comparable trials
    whose Sharpes gave the DSR spread must be stored candidate trials on the same basis. Record consistency only."""
    cfg = t.config or {}
    ids, cands = cfg.get("candidate_trial_ids"), cfg.get("candidates") or []
    if not isinstance(ids, list) or not ids or len(ids) != len(cands):
        return ["SUPPORTING_TRIALS_UNRECORDED: the continuous evaluation does not record its candidate trials"]
    picks = set(_derive_continuous(t)["picks"])
    out: list[str] = []
    for i, tid in enumerate(ids):
        v = store.get(C.TrialRecord, tid)
        if v is None:
            out.append(f"SUPPORTING_TRIAL_MISSING: {tid}")
            continue
        vc, diffs = v.config or {}, []
        if vc.get("stage") != CANDIDATE_STAGE or vc.get("candidate") != i:
            diffs.append("index")
        if vc.get("definition") != cands[i] or vc.get("definition_id") != DEF.definition_id(cands[i]):
            diffs.append("definition")
        if (vc.get("basis"), vc.get("basis_hash")) != (cfg.get("basis"), cfg.get("basis_hash")):
            diffs.append("basis")
        if (vc.get("comparison_context"), vc.get("comparison_context_hash")) != \
                (cfg.get("comparison_context"), cfg.get("comparison_context_hash")):
            diffs.append("comparison context")
        diffs += _context_diffs(v, t)
        if diffs:
            out.append(f"SUPPORTING_TRIAL_MISMATCH: {tid} differs from declared candidate {i} in {', '.join(diffs)}")
        elif i in picks and v.status != C.TrialStatus.SUCCEEDED:
            out.append(f"SUPPORTING_TRIAL_NOT_SUCCEEDED: {tid} (selected candidate {i}) is {v.status.value}")
    own = comparison_context_problems(t)
    out += own
    context = None if own else cfg.get("comparison_context")
    for tid in cfg.get("comparable_trial_ids") or []:
        v = store.get(C.TrialRecord, tid)
        if v is None or not _comparable(v, t.family, t.trial_number, context):
            out.append(f"COMPARABLE_TRIAL_INVALID: {tid} is not a stored, succeeded candidate trial of this family "
                       f"evaluated in the same comparison context ({COMPARISON_CONTEXT_VERSION})")
    # the spread re-derived from the store under the same contract the runner used: one Sharpe per distinct definition
    # (its first stored, succeeded candidate trial in this comparison context before the evaluation), every such trial
    # included, the recorded count and variance matching. An evaluation without a valid context has no comparable spread.
    import numpy as np

    first = {} if context is None else comparable_candidates(store, t.family, t.trial_number, context)
    sr = [float(v.metrics["sharpe"]) for v in first.values()]
    m = t.metrics or {}
    var = float(np.var(sr, ddof=1)) if len(sr) > 1 else None
    if sorted(v.trial_id for v in first.values()) != sorted(cfg.get("comparable_trial_ids") or []) \
            or m.get("n_trial_sharpes") != len(sr) or (var is None) != (m.get("var_trial_sharpes") is None) \
            or (var is not None and abs(var - float(m["var_trial_sharpes"])) > 1e-12 * max(1.0, abs(var))):
        out.append(f"COMPARABLE_SPREAD_MISMATCH: the stored candidate trials on this basis give {len(sr)} comparable "
                   f"Sharpes (variance {var}); the evaluation records {m.get('n_trial_sharpes')} "
                   f"({m.get('var_trial_sharpes')}) from {len(cfg.get('comparable_trial_ids') or [])} trials")
    return out


def supporting_trial_problems(store: Store, t: C.TrialRecord) -> list[str]:
    """The selection's exact supporting variant trials (``config.variant_trial_ids``, written by the runner for this run
    only) must exist and match the declared candidates: index, full parameters, formula, execution assumptions,
    hypothesis/family/origin, research window, data hash and code revision, the market-rule ids (as a set) and the
    universe version, and, where recorded, the content manifest of the rules and of the universe source
    (``context-manifest/1``: the bar hash covers neither); a selected candidate's trial must have SUCCEEDED. A selection
    without that membership (legacy) is withheld; earlier trials are never substituted. This is record consistency, not
    a signature."""
    cfg = t.config or {}
    if cfg.get("stage") == CONTINUOUS_STAGE:
        return _continuous_support_problems(store, t)
    ids, variants = cfg.get("variant_trial_ids"), cfg.get("variants") or []
    if not isinstance(ids, list) or not ids or len(ids) != len(variants):
        return ["SUPPORTING_TRIALS_UNRECORDED: the selection does not record its own variant trials (legacy or incomplete)"]
    from egxlab.research import registry as REG

    picked, invalid = fold_picks(t)
    if invalid:
        return invalid
    picks = set(picked)
    out: list[str] = []
    for i, tid in enumerate(ids):
        v = store.get(C.TrialRecord, tid)
        if v is None:
            out.append(f"SUPPORTING_TRIAL_MISSING: {tid}")
            continue
        vc, diffs = v.config or {}, []
        if vc.get("variant_replay") != REG.VARIANT_REPLAY_VERSION:
            was = vc.get("variant_replay") or "the replay that read later revisions (no version)"
            out.append(f"VARIANT_REPLAY_STALE: {tid} was replayed under {was}; {REG.VARIANT_REPLAY_VERSION} (decision and "
                       "interval clocks) is current, so the variants must be rerun before this evidence supports an approval")
        if vc.get("stage") != "variant" or vc.get("variant") != i:
            diffs.append("index")
        if vc.get("params") != variants[i]:
            diffs.append("parameters")
        diffs += _context_diffs(v, t)
        if diffs:
            out.append(f"SUPPORTING_TRIAL_MISMATCH: {tid} differs from declared variant {i} in {', '.join(diffs)}")
        elif i in picks and v.status != C.TrialStatus.SUCCEEDED:
            out.append(f"SUPPORTING_TRIAL_NOT_SUCCEEDED: {tid} (selected variant {i}) is {v.status.value}")
    return out


def _lane2_support(spec: dict[str, Any]) -> dict[str, Any]:
    """``daily-lane/2``: the daily lane runs an execution-definition/2 FIXED_CANDIDATE with the research replay's own code
    (``pipeline.definition_paper_step`` / ``definition_proposal``); anything else is listed as a difference. The scoped
    deployment check against the rules, costs and identity in force is ``definition.deployment_problems``."""
    body = spec.get("execution_definition") or {}
    diffs = []
    if spec.get("evaluation_unit") != "FIXED_CANDIDATE":
        diffs.append(f"EVALUATION_UNIT: {spec.get('evaluation_unit')}: the daily lane runs one static candidate")
    if body.get("version") != DEF.DEFINITION_VERSION:
        diffs.append(f"EXECUTION_DEFINITION_UNSUPPORTED: {body.get('version')!r}")
    elif (body.get("expr"), body.get("params")) != (spec.get("expr"), spec.get("params")):
        diffs.append("DEFINITION_MISMATCH: the specification's expression or parameters differ from its execution definition")
    if (body.get("execution") or {}).get("knowledge") != "recorded":
        diffs.append(f"KNOWLEDGE: evaluated on the {(body.get('execution') or {}).get('knowledge')} clock; the daily lane "
                     "decides on the recorded clock")
    if not isinstance(spec.get("evaluated_rules"), dict) or not spec.get("evaluated_rules"):
        diffs.append("EVALUATED_RULES_MISSING: the rules in force at evaluation are not recorded")
    return {"version": DAILY_LANE_V2, "supported": not diffs, "differences": diffs,
            "runs": "the decision, eligibility, sizing, rebalance timing, order lifetime and corporate-action boundaries "
                    f"of {DEF.DEFINITION_VERSION} (no risk overlay)"}


def definition_of(spec: dict[str, Any] | None) -> dict[str, Any] | None:
    """The execution definition a supported ``daily-lane/2`` specification runs, else None."""
    spec = spec or {}
    if not spec.get("evidence_binding_id"):      # never for an unbound (e.g. demonstration) specification
        return None
    sup = daily_lane_support(spec)
    return spec["execution_definition"] if sup["version"] == DAILY_LANE_V2 and sup["supported"] else None


def daily_lane_support(spec: dict[str, Any]) -> dict[str, Any]:
    """Whether the daily lane (``pipeline.run_daily``: report proposal and paper lane) runs this specification exactly as
    the runner evaluated it. Every difference is listed; none is papered over with a default."""
    p, ex = spec.get("params") or {}, spec.get("execution") or {}
    if spec.get("spec_version") != SPEC_VERSION:
        return {"version": DAILY_LANE_VERSION, "supported": False,
                "differences": ["SPEC_UNVERSIONED: not a strategy-spec/2 specification with evaluated parameters"]}
    if "execution_definition" in spec:
        return _lane2_support(spec)
    reb = p.get("rebalance")
    diffs = [f"LIQUIDITY_FILTER: evaluated median traded value over {p.get('liq_window')} sessions (close x volume where "
             f"value is missing) >= {p.get('min_adv_egp')} and volume > 0 on the decision session; the daily lane uses "
             "the 20-session mean of value_traded >= min_adv_value and excludes STALE/NO_PRICE/DELISTED/SUSPENDED names",
             f"SIZING: evaluated equal weight of (1 - cash_buffer {p.get('cash_buffer')}) / top_k of equity, trading only "
             f"above min_trade_frac {p.get('min_trade_frac')} of equity; the daily lane sizes with capped_equal_weight "
             "under the owner's risk profile (max positions and weight, cash reserve, first-session ADV cap), no "
             "minimum-trade threshold"]
    if reb != 1:
        diffs.append(f"REBALANCE: evaluated every {reb} sessions; the daily report re-proposes the actual portfolio at "
                     "every run (only the paper lane waits rebalance_sessions)")
    if p.get("price_basis") != "open":
        diffs.append(f"PRICE_BASIS: evaluated fills at the {p.get('price_basis')}; the daily paper lane fills at the open")
    if isinstance(reb, int) and min(5, reb) != 5:
        diffs.append(f"ORDER_WAIT: evaluated orders wait at most {min(5, reb)} sessions; the daily paper lane waits 5")
    if ex.get("knowledge") != "recorded":
        diffs.append(f"KNOWLEDGE: evaluated on the {ex.get('knowledge')} clock; the daily lane decides on the recorded clock")
    return {"version": DAILY_LANE_VERSION, "supported": not diffs, "differences": diffs}


def bind_selection(writer: Store, h: C.Hypothesis, selection: C.TrialRecord) -> EvidenceBinding:
    """Bind the stored selection trial to the strategy it evaluated (idempotent: identical evidence, identical id)."""
    stored = writer.get(C.TrialRecord, selection.trial_id)
    if stored is None or stored.digest() != selection.digest():
        raise ValueError(f"selection trial {selection.trial_id} is not stored as given")
    if stored.hypothesis_id != h.hypothesis_id:
        raise ValueError(f"trial {stored.trial_id} belongs to {stored.hypothesis_id}, not {h.hypothesis_id}")
    d = derive(stored)
    members = (stored.config or {}).get("variant_trial_ids")
    variants = list(members) if isinstance(members, list) else []        # exact membership only, never earlier trials
    blocking = d["problems"] + unit_problems(d["unit"]) + supporting_trial_problems(writer, stored)
    spec_probe = {"spec_version": SPEC_VERSION, "params": d["body"]["params"], "execution": d["body"]["execution"],
                  **_definition_keys(d["body"]), "expr": d["body"]["expr"], "evaluation_unit": d["unit"]}
    body = dict(hypothesis_id=h.hypothesis_id, family=stored.family, origin=stored.origin, selection_trial_id=stored.trial_id,
                selection_trial_hash=stored.digest(), variant_trial_ids=variants, evaluation_unit=d["unit"],
                unit_reasons=d["reasons"], fold_selections=d["picks"], strategy_identity=d["identity"],
                identity_body=d["body"], metrics_hash=content_hash(stored.metrics), data_hash=stored.data_hash,
                config_hash=stored.config_hash, code_revision=stored.code_revision, approvable=not blocking,
                blocking=blocking, daily_lane=daily_lane_support(spec_probe))
    probe = EvidenceBinding(binding_id="evb_", **body)
    b = probe.model_copy(update={"binding_id": "evb_" + content_hash({k: v for k, v in probe.model_dump(mode="json").items()
                                                                      if k != "binding_id"})[:20]})
    with writer.tx():
        writer.put(b, id_field="binding_id")
    return b


def _definition_keys(body: dict[str, Any]) -> dict[str, Any]:
    """The specification keys of continuous evidence (DR-009): the execution definition and the rules it was evaluated
    under. Legacy evidence has none, so its specifications are unchanged."""
    if body.get("kind") != CONTINUOUS_KIND:
        return {}
    return {"execution_definition": body.get("definition"), "evaluated_rules": body.get("rules_in_force")}


def strategy_spec(h: C.Hypothesis, b: EvidenceBinding) -> dict[str, Any]:
    """The lossless daily specification: every evaluated parameter and execution assumption, the identity and the binding.
    The four legacy keys the daily lane reads are derived from the parameters, never set separately."""
    p = b.identity_body["params"]
    return {"spec_version": SPEC_VERSION, "name": h.title, "hypothesis_id": h.hypothesis_id, "expr": b.identity_body["expr"],
            "top_k": int(p["top_k"]), "min_adv_value": float(p["min_adv_egp"]), "rebalance_sessions": int(p["rebalance"]),
            "params": dict(p), "execution": dict(b.identity_body["execution"]), "strategy_identity": b.strategy_identity,
            "evaluation_unit": b.evaluation_unit, "evidence_binding_id": b.binding_id, "approvable": b.approvable,
            "daily_lane": b.daily_lane, **_definition_keys(b.identity_body)}


def relaxed_gates(spec, gov) -> list[str]:
    """Thresholds of ``spec`` laxer than the governance default ``gov``."""
    out = []
    if spec.min_oos_sessions < gov.min_oos_sessions:
        out.append(f"min_oos_sessions {spec.min_oos_sessions} < {gov.min_oos_sessions}")
    if spec.min_dsr < gov.min_dsr:
        out.append(f"min_dsr {spec.min_dsr} < {gov.min_dsr}")
    if spec.max_drawdown > gov.max_drawdown:
        out.append(f"max_drawdown {spec.max_drawdown} > {gov.max_drawdown}")
    if gov.require_positive_net_ci and not spec.require_positive_net_ci:
        out.append("positive net CI not required")
    if gov.require_cost_stress_pass and not spec.require_cost_stress_pass:
        out.append("cost stress not required")
    if spec.max_holdout_accesses > gov.max_holdout_accesses:
        out.append(f"max_holdout_accesses {spec.max_holdout_accesses} > {gov.max_holdout_accesses}")
    return out


SEARCH_FIELDS = ("n_trials_family", "n_trials_search", "n_trial_sharpes", "var_trial_sharpes_unavailable")


def search_accounting_problems(store: Store, t: C.TrialRecord) -> list[str]:
    """The runner records its search accounting on every selection trial; check it against the stored family and re-check
    the D1 guard (no deflated Sharpe without at least two trial Sharpes)."""
    from egxlab.research import registry as REG

    m = t.metrics
    missing = [k for k in SEARCH_FIELDS if m.get(k) is None]
    if missing:
        return [f"SELECTION_METRICS_INCOMPLETE: {', '.join(missing)} missing (the runner records them on every selection)"]
    out = []
    family = sum(1 for x in REG.family_trials(store, t.family) if x.trial_number <= t.trial_number)
    if int(m["n_trials_family"]) != family or m["n_trials_search"] < m["n_trials_family"]:
        out.append(f"SEARCH_COUNT_MISMATCH: recorded {m['n_trials_family']:.0f} family trials (search "
                   f"{m['n_trials_search']:.0f}); the store holds {family} up to the selection")
    if m.get("dsr") is not None and (m["n_trial_sharpes"] < 2 or m["var_trial_sharpes_unavailable"]):
        out.append("DSR_WITHOUT_TRIAL_SPREAD: a deflated Sharpe is reported with fewer than two trial Sharpes (D1)")
    return out


def freshness_problems(store: Store, t: C.TrialRecord) -> list[str]:
    """``search-freshness/1``: trials of the selection's family recorded after it (any hypothesis, any status) make its
    search accounting out of date. One rule for every route (promotion, re-promotion, approval, daily use)."""
    from egxlab.research import registry as REG

    later = sorted(x.trial_number for x in REG.family_trials(store, t.family) if x.trial_number > t.trial_number)
    if not later:
        return []
    return [f"SEARCH_STALE: {len(later)} later trial(s) of family {t.family} (from #{later[0]}) were recorded after this "
            f"selection (#{t.trial_number}); its search accounting is out of date ({SEARCH_FRESHNESS_VERSION}), so the "
            "strategy must be re-evaluated; the packet and any past approval remain as records"]


CONFIRMATION_VERSION = "confirmation/1"
CONFIRMED = ("ESTABLISHED", "NOT_APPLICABLE")


def evaluation_window(t: C.TrialRecord) -> tuple[Any, Any]:
    """The research period the stored selection trial evaluated (``split_spec["research"]``), else (None, None)."""
    from datetime import date

    r = (t.split_spec or {}).get("research")
    try:
        return date.fromisoformat(str(r[0])), date.fromisoformat(str(r[1]))
    except (TypeError, ValueError, IndexError, KeyError):
        return None, None


CONFIRMATION_RANK = {"ESTABLISHED": 0, "NOT_APPLICABLE": 0, "UNKNOWN": 1, "EXPOSED": 2}   # a campaign can only lower it


def confirmation_decision(store: Store, hypothesis_id: str, t: C.TrialRecord, origin: C.Origin) -> dict[str, Any]:
    """Whether the selection of this hypothesis is independent of the outcomes in its evaluation window: its
    selection-provenance assessment over the stored trial's research period and, for each REAL campaign whose loop
    proposed it, that campaign's own selection statement over the same window, its data access and model knowledge, and
    whether the hypothesis statement agrees that a loop proposed it. A deployment approval of REAL evidence needs
    ESTABLISHED (FIXTURE/DEMO data is NOT_APPLICABLE). Prospective confirmation is a separate contract
    (``forward-evidence/1``) whose workflow is not implemented."""
    from egxlab.research import campaign as CP
    from egxlab.research import provenance as PV

    w = evaluation_window(t)
    sel = PV.assess(store, "hypothesis", hypothesis_id, w, origin)
    reasons, campaigns, status = list(sel["reasons"]), [], sel["status"]

    def lower(to: str, why: list[str]) -> None:
        nonlocal status
        reasons.extend(why)
        if why and CONFIRMATION_RANK.get(to, 1) > CONFIRMATION_RANK.get(status, 1):
            status = to

    if origin == C.Origin.REAL:
        heads = [p for p in (store.get(PV.SelectionProvenance, i) for i in sel["provenance_ids"]) if p is not None]
        proposals = store.query(CP.ProposalRecord, where="json_extract(payload,'$.hypothesis_id')=?", params=(hypothesis_id,))
        for cid in sorted({p.campaign_id for p in proposals}):
            camp = store.get(CP.ResearchCampaign, cid)
            if camp is None or camp.origin != origin:
                lower("UNKNOWN", [f"CAMPAIGN_UNRESOLVED: a proposal names campaign {cid}, which is "
                                  f"{'not stored' if camp is None else camp.origin.value + ', not ' + origin.value}"])
                continue
            campaigns.append(cid)
            lower("UNKNOWN", CP.model_knowledge_reasons(store, camp))
            own = PV.assess(store, "campaign", cid, w, origin)
            if own["status"] != "ESTABLISHED":
                lower(own["status"], [f"CAMPAIGN {cid}: {r}" for r in own["reasons"]] or [f"CAMPAIGN {cid}: {own['status']}"])
            final = CP.final_test_status(store, camp)
            lower("EXPOSED" if final["status"] == "PREVIOUSLY_EXPOSED" else "UNKNOWN",
                  [f"CAMPAIGN {cid} DATA_ACCESS: {r}" for r in final["data_access"]])
            if heads and not any(h.idea_source in PV.AI_SOURCES for h in heads):
                lower("UNKNOWN", [f"PROPOSAL_CONTRADICTS_STATEMENT: campaign {cid}'s loop proposed this hypothesis, but its "
                                  f"selection statement gives the idea source as {', '.join(sorted({h.idea_source for h in heads}))}"])
    return {"version": CONFIRMATION_VERSION, "subject": f"hypothesis:{hypothesis_id}",
            "window": [x.isoformat() if x else None for x in w], "status": status, "reasons": reasons,
            "provenance_ids": sel["provenance_ids"], "campaigns": sorted(set(campaigns)),
            "basis": "historical selection provenance; prospective confirmation is not implemented"}


def verify_for_approval(store: Store, packet) -> list[str]:
    """Problems that block approving ``packet`` (empty: the stored evidence supports this exact strategy). Everything is
    re-derived from stored records; nothing the packet's builder supplied is trusted on its own."""
    from egxlab.research import registry as REG

    spec = packet.strategy_spec or {}
    bid = spec.get("evidence_binding_id")
    if spec.get("spec_version") != SPEC_VERSION or not bid:
        return [f"LEGACY_EVIDENCE_UNBOUND: packet {packet.packet_id} carries no evidence binding (created before "
                f"{BINDING_VERSION}); re-evaluate the strategy to obtain a bound packet"]
    b = store.get(EvidenceBinding, bid)
    if b is None:
        return [f"EVIDENCE_BINDING_MISSING: {bid} is not stored"]
    if b.version != BINDING_VERSION:
        return [f"BINDING_VERSION_UNSUPPORTED: {b.version}"]
    t = store.get(C.TrialRecord, b.selection_trial_id)
    if t is None:
        return [f"SELECTION_TRIAL_MISSING: {b.selection_trial_id}"]
    if t.digest() != b.selection_trial_hash:
        return [f"SELECTION_TRIAL_CHANGED: {t.trial_id} no longer matches the hash recorded in {b.binding_id}"]
    d = derive(t)
    out: list[str] = list(d["problems"])
    if (t.hypothesis_id, b.hypothesis_id) != (packet.hypothesis_id, packet.hypothesis_id):
        out.append("HYPOTHESIS_MISMATCH: the evidence is for another hypothesis")
    if t.origin != packet.origin or b.origin != packet.origin:
        out.append(f"ORIGIN_MISMATCH: evidence {t.origin.value}, packet {packet.origin.value}")
    if d["identity"] != b.strategy_identity or spec.get("strategy_identity") != b.strategy_identity:
        out.append("STRATEGY_IDENTITY_MISMATCH: the specification does not name the evaluated strategy")
    want = {"expr": d["body"]["expr"], "params": d["body"]["params"], "execution": d["body"]["execution"],
            "top_k": d["body"]["params"]["top_k"], "min_adv_value": float(d["body"]["params"]["min_adv_egp"] or 0),
            "rebalance_sessions": d["body"]["params"]["rebalance"], "evaluation_unit": d["unit"],
            # always compared: legacy evidence has neither, so a specification that adds an execution definition to it
            # (and would select daily-lane/2) is a mismatch, never a silent upgrade
            "execution_definition": None, "evaluated_rules": None, **_definition_keys(d["body"])}
    diff = sorted(k for k, v in want.items() if spec.get(k) != v)
    if diff:
        out.append(f"STRATEGY_SPEC_MISMATCH: {', '.join(diff)} differ from the evaluated candidate")
    if dict(packet.metrics) != dict(t.metrics) or content_hash(t.metrics) != b.metrics_hash:
        out.append("METRICS_DO_NOT_MATCH_EVIDENCE: the packet's metrics are not the stored selection trial's metrics")
    holdout = int(t.metrics.get("holdout_accesses") or 0)
    if len(packet.holdout_accesses) != holdout:
        out.append(f"HOLDOUT_COUNT_MISMATCH: packet {len(packet.holdout_accesses)}, evidence {holdout}")
    gates = REG.evaluate_gates(packet.gate_spec, dict(t.metrics), holdout)
    if [(g.name, g.passed, g.value) for g in gates] != [(g.name, g.passed, g.value) for g in packet.gates]:
        out.append("GATES_DO_NOT_MATCH_EVIDENCE: gates recomputed from the stored metrics differ from the packet's")
    # the packet's gate spec is the builder's choice: thresholds laxer than the governance default never approve, and the
    # stored metrics must pass both the governance default and the packet's own (stricter) spec
    gov = REG.GateSpec(gate_spec_id="governance-default", origin=packet.origin)
    lax = relaxed_gates(packet.gate_spec, gov)
    if lax:
        out.append("GATE_SPEC_RELAXED: " + "; ".join(lax))
    failed = sorted({g.name for g in gates + REG.evaluate_gates(gov, dict(t.metrics), holdout) if not g.passed})
    if failed:
        out.append("GATES_FAILED_ON_EVIDENCE: " + ", ".join(failed))
    out += search_accounting_problems(store, t)
    out += freshness_problems(store, t)
    out += supporting_trial_problems(store, t)
    if not (packet.family == b.family == t.family):
        out.append(f"FAMILY_MISMATCH: packet {packet.family}, binding {b.family}, evidence {t.family}")
    registered = store.get(C.Hypothesis, packet.hypothesis_id)
    if registered is None or registered.family != t.family:
        out.append("FAMILY_MISMATCH: the registered hypothesis is not in the evidence's family")
    family = {x.trial_id for x in REG.family_trials(store, t.family) if x.trial_number <= t.trial_number}
    if not family <= {x.get("trial_id") for x in packet.trials}:
        out.append("FAMILY_TRIALS_MISSING: the packet does not carry every family trial up to the selection")
    req, mult, cfg_mult = REG.COST_STRESS_REQUIRED, t.metrics.get("cost_stress_multiplier"), (t.config or {}).get("cost_stress")
    s2 = t.metrics.get("net_mean_2x_cost")
    if mult != req or cfg_mult != req or not isinstance(s2, (int, float)) or s2 != s2 or s2 in (float("inf"), float("-inf")):
        out.append(f"COST_STRESS_POLICY_MISMATCH: the cost-stress gate needs {req}x modeled costs; the stored configuration "
                   f"says {cfg_mult}, the measured multiplier is {mult}, net_mean_2x_cost is {s2}")
    conf, cur = spec.get("confirmation"), confirmation_decision(store, packet.hypothesis_id, t, packet.origin)
    if not isinstance(conf, dict) or conf.get("version") != CONFIRMATION_VERSION:
        out.append("CONFIRMATION_UNBOUND: the packet records no confirmation decision for its evaluation window")
    elif (conf.get("subject"), conf.get("window")) != (cur["subject"], cur["window"]):
        out.append(f"CONFIRMATION_MISMATCH: the packet's decision is for {conf.get('subject')} {conf.get('window')}, the "
                   f"evidence for {cur['subject']} {cur['window']}")
    if cur["status"] not in CONFIRMED:
        out.append(f"CONFIRMATION_NOT_ESTABLISHED: selection provenance is {cur['status']} for {cur['window']} "
                   f"({(cur['reasons'] or ['no reason'])[0]}); deployment needs established selection provenance or "
                   "prospective confirmation (not implemented); the result stays research-only")
    status = REG.hypothesis_status(store, packet.hypothesis_id)
    if status != C.HypothesisStatus.PROMOTION_CANDIDATE:
        out.append(f"HYPOTHESIS_NOT_PROMOTION_CANDIDATE: the hypothesis is {status.value if status else 'unregistered'}")
    if t.status != C.TrialStatus.SUCCEEDED:
        out.append(f"SELECTION_TRIAL_NOT_SUCCEEDED: {t.status.value}")
    hashes = packet.input_hashes or {}
    if (hashes.get("data"), hashes.get("config"), hashes.get("code")) != (t.data_hash, t.config_hash, t.code_revision):
        out.append("INPUT_HASHES_MISMATCH: the packet's data/config/code hashes are not the trial's")
    return unit_problems(d["unit"]) + out              # the evaluation unit is the most basic reason, so it comes first


def daily_use_problems(store: Store, approval, *, mode: str, cost_profile: str,
                       deployment: dict[str, Any] | None = None) -> list[str]:
    """Why the daily lane must not run ``approval`` (empty: it may). A DEMO approval without bound evidence is the labelled
    interface demonstration and runs only in demo mode; any other unbound approval is refused. A ``daily-lane/2``
    approval is also checked against the scoped deployment context the lane supplies in ``deployment`` (origin, cost
    profile, broker, plan, rulebook, on_date: ``definition.deployment_problems``); without it, it is refused."""
    from egxlab.research import registry as REG

    spec = approval.strategy_spec or {}
    if spec.get("spec_version") != SPEC_VERSION or not spec.get("evidence_binding_id"):
        if approval.origin == C.Origin.DEMO and mode == "demo" and approval.packet_id == DEMO_DEMONSTRATION_PACKET:
            return []
        return [f"LEGACY_EVIDENCE_UNBOUND: approval {approval.approval_id} carries no evidence binding"]
    packet = store.get(REG.PromotionPacket, approval.packet_id)
    if packet is None:
        return [f"PACKET_MISSING: {approval.packet_id}"]
    out = verify_for_approval(store, packet)
    if approval.strategy_spec != packet.strategy_spec or approval.packet_hash != packet.digest():
        out.append("APPROVAL_DOES_NOT_MATCH_PACKET: the approved specification or packet hash differs from the packet")
    sup = daily_lane_support(spec)
    out += [f"DAILY_LANE_UNSUPPORTED: {d}" for d in sup["differences"]]
    if sup["version"] == DAILY_LANE_V2 and sup["supported"]:
        if deployment is None:
            out.append("DEPLOYMENT_UNCHECKED: the daily lane supplied no rules, cost and identity context to compare with "
                       "the evaluated execution definition")
        else:
            out += DEF.deployment_problems(spec["execution_definition"], spec["evaluated_rules"], **deployment)
    if (spec.get("execution") or {}).get("cost_profile") != cost_profile:
        out.append(f"COST_PROFILE_DIFFERS: evaluated with {(spec.get('execution') or {}).get('cost_profile')}, the daily "
                   f"lane uses {cost_profile}")
    return out


__all__ = ["BINDING_VERSION", "SPEC_VERSION", "DAILY_LANE_VERSION", "DAILY_LANE_V2", "SEARCH_FRESHNESS_VERSION",
           "EvidenceBinding", "derive", "fold_picks", "unit_problems", "daily_lane_support", "definition_of",
           "COMPARISON_CONTEXT_VERSION", "comparison_context", "comparison_context_problems", "comparable_candidates",
           "bind_selection", "strategy_spec", "freshness_problems", "verify_for_approval", "daily_use_problems"]
