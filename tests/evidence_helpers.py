"""Synthetic, runner-shaped evaluation records for approval tests (FIXTURE/DEMO only).

``selection_trial`` writes variant trials and one walk-forward selection trial with exactly the fields
``research.runner.run_hypothesis`` writes (``stage``, ``variants``, ``deployable_params``, ``formula``, per-fold
``selected_variant``), so evidence-binding checks run against the same shape as real runner output. ``bound_packet``
packages a single fixed candidate through ``workflow.package_selection`` (the path ``evaluate_and_package`` uses)."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from egxlab import contracts as C
from egxlab.contracts import content_hash
from egxlab.db.store import Store
from egxlab.research import registry as REG
from egxlab.research import runner as RN

AT = datetime(2026, 10, 8, 12, tzinfo=timezone.utc)
GOOD = {"oos_sessions": 300.0, "dsr": 0.97, "max_drawdown": 0.1, "net_mean_ci_low": 0.0002, "net_mean_2x_cost": 0.0003,
        "net_mean_cost_stress": 0.0003, "cost_stress_multiplier": 2.0, "holdout_accesses": 0.0}
FORMULA = {"expr": {"op": "ts_log_return", "args": [{"field": "close"}], "window": 20}}


def hypothesis(hid: str = "h1", *, origin: C.Origin = C.Origin.FIXTURE, family: str = "fam_x") -> C.Hypothesis:
    return C.Hypothesis(hypothesis_id=hid, family=family, title=f"t-{hid}", sources=["s"], rationale="r", universe="u",
                        inputs=["close"], formula=FORMULA, horizon_sessions=20, rebalance="20", entry_exit="e", costs="c",
                        constraints="c", benchmark="b", failure_conditions="f", trial_budget=3,
                        created_at=datetime(2026, 1, 1, tzinfo=timezone.utc), created_by="owner", origin=origin)


def selection_trial(s: Store, h: C.Hypothesis, *, variants: list[dict[str, Any]], selected: list[int],
                    metrics: dict[str, Any] | None = None, run: dict[str, Any] | None = None, prior_variants: int = 1,
                    drop_metrics: tuple[str, ...] = (), status: C.TrialStatus | None = None,
                    variant_status: C.TrialStatus = C.TrialStatus.SUCCEEDED, record_members: bool = True) -> C.TrialRecord:
    """``prior_variants`` earlier variant trials of the family (as from earlier runs) come first, so the selection's
    search accounting has the trial-Sharpe spread the D1 guard needs. Metrics carry the runner's search fields."""
    REG.register_hypothesis(s, h)
    run_cfg = {k: v for k, v in {**RN.DEFAULT_CONFIG, "origin": h.origin.value,
                                 "allow_rule_origins": ["FIXTURE", "DEMO"], **(run or {})}.items()
               if k not in ("grid", "params")}
    full = [{**RN.DEFAULT_PARAMS, **v} for v in variants]

    def put(cfg: dict[str, Any], split: dict[str, Any], status: C.TrialStatus, met: dict[str, Any]) -> C.TrialRecord:
        n = REG.next_trial_number(s, h.family)
        t = C.TrialRecord(trial_id=f"tr_{content_hash([h.family, n, h.hypothesis_id])[:24]}", hypothesis_id=h.hypothesis_id,
                          family=h.family, trial_number=n, config=cfg, config_hash=content_hash(cfg), code_revision="test",
                          data_hash="data-hash-test", universe_version="u", rule_versions=[], seed=1, split_spec=split,
                          status=status, metrics=met, started_at=AT, finished_at=AT, origin=h.origin)
        REG.record_trial(s, t)
        return t

    for gi in range(prior_variants):
        put({"stage": "variant", "variant": gi, "params": {**RN.DEFAULT_PARAMS, "top_k": 9 + gi},
             "variant_replay": RN.VARIANT_REPLAY_VERSION, **run_cfg, "formula": h.formula, "earlier_run": True}, {"kind": "full_research_period"}, C.TrialStatus.SUCCEEDED,
            {"sharpe": 0.05 - 0.01 * gi})
    members = []
    for gi, p in enumerate(full):
        members.append(put({"stage": "variant", "variant": gi, "params": p, "variant_replay": RN.VARIANT_REPLAY_VERSION,
                            **run_cfg, "formula": h.formula},
                           {"kind": "full_research_period", "research": ["2020-01-02", "2020-12-30", 250]}, variant_status,
                           {"sharpe": 0.1 + 0.01 * gi} if variant_status == C.TrialStatus.SUCCEEDED else {}).trial_id)
    n_sel = REG.next_trial_number(s, h.family)
    n_sr = sum(1 for t in REG.family_trials(s, h.family) if (t.config or {}).get("stage") == "variant"
               and t.metrics.get("sharpe") is not None)
    m = {**GOOD, "n_trials_family": float(n_sel), "n_trials_search": float(n_sel), "n_trial_sharpes": float(n_sr),
         "var_trial_sharpes_unavailable": float(n_sr < 2), **(metrics or {})}
    m = {k: v for k, v in m.items() if k not in drop_metrics}
    gates = REG.evaluate_gates(REG.GateSpec(gate_spec_id="default", origin=h.origin), m, int(m.get("holdout_accesses") or 0))
    sel_cfg = {"stage": "walk_forward_selection", "variants": full,
               "selection_rule": "max training Sharpe per fold (ties: lowest variant index)", **run_cfg,
               "formula": h.formula, "gate_spec": REG.GateSpec(gate_spec_id="default", origin=h.origin).model_dump(mode="json"),
               "variant_replay": RN.VARIANT_REPLAY_VERSION, "deployable_params": full[selected[-1]], **({"variant_trial_ids": members} if record_members else {})}
    split = {"kind": "purged_walk_forward", "oos_concat": "test segments of the per-fold selected variant",
             "research": ["2020-01-02", "2020-12-30", 250],
             "folds": [{"fold": i, "selected_variant": g, "train_sharpe": 1.0} for i, g in enumerate(selected)]}
    ok = all(g.passed for g in gates)
    return put(sel_cfg, split, status or (C.TrialStatus.SUCCEEDED if ok else C.TrialStatus.FAILED), m)


def bound_packet(s: Store, h: C.Hypothesis | None = None, *, metrics: dict[str, Any] | None = None,
                 params: dict[str, Any] | None = None) -> REG.PromotionPacket:
    """A packet for a single fixed candidate, bound to its stored evaluation evidence."""
    from egxlab.research import workflow

    h = h or hypothesis()
    sel = selection_trial(s, h, variants=[params or {}], selected=[0, 0, 0], metrics=metrics)
    packet, binding = workflow.package_selection(s, h, sel, holdout_accesses=[])
    workflow.record_selection_status(s, h, packet, binding)     # as evaluate_and_package does
    return packet
