"""Before/after reproduction of the three validation gaps on isolated synthetic stores. Uses only APIs present at 9fc87f3,
so the same script runs against the archived HEAD tree and the working tree (selected with PYTHONPATH). Prints outcomes."""
import json
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from egxlab import contracts as C
from egxlab import pipeline
from egxlab.config import load_settings
from egxlab.contracts import content_hash
from egxlab.db.store import Store
from egxlab.ingest.demo import build_demo
from egxlab.research import campaign as CP
from egxlab.research import registry as REG
from egxlab.research import runner as RN
from egxlab.research import workflow

AT = datetime(2026, 10, 8, 12, tzinfo=timezone.utc)
GOOD = {"oos_sessions": 300.0, "dsr": 0.97, "max_drawdown": 0.1, "net_mean_ci_low": 0.0002, "net_mean_2x_cost": 0.0003,
        "holdout_accesses": 0.0}
out = {"tree": str(Path(workflow.__file__).parents[3])}


def hyp(hid, family):
    return C.Hypothesis(hypothesis_id=hid, family=family, title=hid, sources=["s"], rationale="r", universe="u", inputs=["close"],
                        formula={"expr": {"op": "ts_log_return", "args": [{"field": "close"}], "window": 20}},
                        horizon_sessions=20, rebalance="20", entry_exit="e", costs="c", constraints="c", benchmark="b",
                        failure_conditions="f", trial_budget=3, created_at=AT, created_by="owner", origin=C.Origin.FIXTURE)


def selection(s, h, variants, picks, metrics):
    REG.register_hypothesis(s, h)
    run_cfg = {k: v for k, v in {**RN.DEFAULT_CONFIG, "origin": "FIXTURE", "allow_rule_origins": ["FIXTURE", "DEMO"]}.items()
               if k not in ("grid", "params")}
    full = [{**RN.DEFAULT_PARAMS, **v} for v in variants]
    cfg = {"stage": "walk_forward_selection", "variants": full, **run_cfg, "formula": h.formula, "deployable_params": full[picks[-1]]}
    n = REG.next_trial_number(s, h.family)
    gates = REG.evaluate_gates(REG.GateSpec(gate_spec_id="default", origin=h.origin), metrics, 0)
    t = C.TrialRecord(trial_id=f"tr_{content_hash([h.family, n, h.hypothesis_id])[:24]}", hypothesis_id=h.hypothesis_id,
                      family=h.family, trial_number=n, config=cfg, config_hash=content_hash(cfg), code_revision="t",
                      data_hash="d", universe_version="u", rule_versions=[], seed=1,
                      split_spec={"kind": "purged_walk_forward", "folds": [{"fold": i, "selected_variant": g} for i, g in enumerate(picks)]},
                      status=C.TrialStatus.SUCCEEDED if all(g.passed for g in gates) else C.TrialStatus.FAILED,
                      metrics=metrics, started_at=AT, finished_at=AT, origin=h.origin)
    REG.record_trial(s, t)
    return t


def legacy_packet(s, h, t, metrics):
    return REG.build_packet(s, hypothesis=h, strategy_version=f"{h.family}/{h.hypothesis_id}/t{t.trial_number}",
                            strategy_spec=workflow.strategy_spec_from(h, dict(t.config["deployable_params"])),
                            gate_spec=REG.GateSpec(gate_spec_id="default", origin=h.origin), metrics=metrics,
                            holdout_accesses=[], input_hashes={"data": t.data_hash, "config": t.config_hash, "code": t.code_revision},
                            origin=h.origin)


def try_approve(s, pid):
    try:
        REG.approve(s, pid, approved_by="Owner", statement="I approve this version for paper use")
        return "APPROVED"
    except REG.ApprovalRefused as e:
        return "REFUSED: " + str(e)[:160]


with tempfile.TemporaryDirectory() as tmp:
    s = Store.open(Path(tmp) / "a.sqlite")
    h = hyp("h_stitch", "fam_stitch")
    t = selection(s, h, [{"top_k": 3}, {"top_k": 5}], [0, 1, 1], GOOD)
    p = legacy_packet(s, h, t, dict(t.metrics))
    out["S1_stitched_last_variant_packet"] = {"all_passed": p.all_passed, "spec_top_k": p.strategy_spec["top_k"],
                                              "fold_picks": [0, 1, 1], "approve": try_approve(s, p.packet_id)}
    h2 = hyp("h_forged", "fam_forged")
    t2 = selection(s, h2, [{}], [0, 0, 0], {**GOOD, "dsr": 0.5})
    p2 = legacy_packet(s, h2, t2, dict(GOOD))
    out["S2_caller_metrics"] = {"trial_status": t2.status.value, "packet_all_passed": p2.all_passed, "approve": try_approve(s, p2.packet_id)}
    spec = workflow.strategy_spec_from(h, dict(t.config["deployable_params"]))
    out["S3_daily_conversion_keys"] = {"keys": sorted(spec), "dropped": [k for k in ("liq_window", "cash_buffer", "min_trade_frac", "price_basis")
                                                                          if k not in spec and k not in (spec.get("params") or {})]}
    s.close()

    d = Store.open(Path(tmp) / "c.sqlite")
    build_demo(d, sessions=220)
    camp = CP.create_campaign(d, title="t", objective="o", origin=C.Origin.DEMO, final_sessions=30,
                              base_config={"n_folds": 3, "min_train": 60, "n_boot": 50})
    real = camp.model_copy(update={"campaign_id": "cmp_real_repro", "origin": C.Origin.REAL})
    with d.tx():
        d.put(real, id_field="campaign_id")
    st = CP.final_test_status(d, real)
    out["S4_real_campaign_without_selection_provenance"] = {"status": st["status"], "reasons": [r[:90] for r in st["reasons"]]}
    fwd = real.model_copy(update={"campaign_id": "cmp_fwd", "policy": real.policy.model_copy(update={"final_kind": "FORWARD_ONLY"})})
    out["S5_forward_confirmation_text"] = CP.final_test_status(d, fwd)["confirmation"][:200]
    d.close()

    st_demo = load_settings(home=Path(tmp) / "demo", mode="demo")
    with Store.open(st_demo.db_path) as e:
        build_demo(e, sessions=200)
        h3 = hyp("h_daily", "fam_daily")
        t3 = selection(e, h3, [{"price_basis": "close"}], [0, 0, 0], GOOD)
        p3 = legacy_packet(e, h3, t3, dict(t3.metrics))
        appr = try_approve(e, p3.packet_id)
        r = pipeline.run_daily(e, st_demo)
        out["S6_daily_lane_runs_evaluated_close_basis_strategy_as"] = {
            "approve": appr, "strategy": r.report.body["strategy"],
            "refused_flags": [f[:120] for f in r.report.body["coverage"]["flags"] if f.startswith("STRATEGY_REFUSED")],
            "proposal_made": r.report.body["proposal"] is not None, "paper_ran": r.report.body["paper"] is not None}

json.dump(out, sys.stdout, indent=1)
