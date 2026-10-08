"""Reversal (mutation) checks: undo one new guard at a time in an isolated copy of the working tree and confirm that the
named regression fails; restore and confirm it passes. Never writes to the repository."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(r"C:\Users\mofah\Desktop\AQR-EGX")
WORK = Path(sys.argv[1])
PY = r"C:\Users\mofah\AppData\Local\egx-py312\Scripts\python.exe"
if WORK.exists():
    shutil.rmtree(WORK)
for part in ("src", "tests", "config", "third_party"):
    shutil.copytree(REPO / part, WORK / part, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
shutil.copy2(REPO / "pyproject.toml", WORK / "pyproject.toml")

FW = "tests/invariants/test_forward_evidence_contract.py::"
PV = "tests/invariants/test_selection_provenance.py::"
SB = "tests/invariants/test_strategy_evidence_binding.py::"
MUTATIONS = [
    ("M1 outcome before freeze not refused", "src/egxlab/research/prospective.py",
     'if has("process_frozen_at", "outcome_at") and ok["outcome_at"] <= frozen:', "if False:",
     FW + "test_a_late_backfill_of_an_old_session_is_not_forward_evidence"),
    ("M2 storage after outcome not refused", "src/egxlab/research/prospective.py",
     'elif has("prediction_stored_at", "outcome_at") and stored >= ok["outcome_at"]:', "elif False:",
     FW + "test_a_backdated_prediction_stored_after_its_outcome_does_not_count"),
    ("M3 input possession not checked", "src/egxlab/research/prospective.py",
     'if has("inputs_recorded_by", "prediction_issued_at") and ok["inputs_recorded_by"] > issued:', "if False:",
     FW + "test_inputs_must_have_been_held_when_the_prediction_was_issued"),
    ("M4 self-declared cutoff accepted", "src/egxlab/research/provenance.py",
     'if m.boundary_status != "DOCUMENTED" or m.training_boundary is None:',
     'if m.boundary_status == "UNKNOWN" or m.training_boundary is None:',
     PV + "test_a_self_declared_cutoff_does_not_establish_independence"),
    ("M5 selection provenance ignored by final status", "src/egxlab/research/campaign.py",
     'reasons = data_access + knowledge + selection["reasons"]', "reasons = data_access + knowledge",
     PV + "test_missing_legacy_provenance_stays_unknown_and_nothing_is_rewritten"),
    ("M6 approval skips the binding", "src/egxlab/research/registry.py",
     "problems = SB.verify_for_approval(store, packet)", "problems = []",
     SB + "test_a_stitched_selection_cannot_approve_the_last_selected_static_variant"),
    ("M7 metrics not compared with the stored trial", "src/egxlab/research/strategy_binding.py",
     "if dict(packet.metrics) != dict(t.metrics) or content_hash(t.metrics) != b.metrics_hash:", "if False:",
     SB + "test_caller_supplied_metrics_cannot_pass_approval"),
    ("M8 identical per-fold picks treated as a fixed candidate", "src/egxlab/research/strategy_binding.py",
     "if len(distinct) == 1:", "if len(set(picks)) == 1:",
     SB + "test_several_candidates_selected_identically_are_still_a_selection_not_a_fixed_candidate"),
    ("M9 specification not compared", "src/egxlab/research/strategy_binding.py",
     "    if diff:\n", "    if False:\n",
     SB + "test_a_spec_that_differs_from_the_evaluated_candidate_is_refused"),
    ("M10 daily lane ignores the refusal", "src/egxlab/pipeline.py",
     'targets = guarded("strategy", select, None) if approval and not strategy_problems else None',
     'targets = guarded("strategy", select, None) if approval else None',
     SB + "test_the_daily_lane_refuses_an_approved_strategy_it_cannot_run_as_evaluated_and_real_never_sees_fixture"),
    ("M11 daily specification drops parameters", "src/egxlab/research/strategy_binding.py",
     '"params": dict(p), "execution"', '"params": {k: p[k] for k in ("top_k", "rebalance", "min_adv_egp")}, "execution"',
     SB + "test_the_daily_conversion_is_lossless_and_differing_daily_behaviour_is_listed"),
    ("R1 H1 relaxed gate spec accepted", "src/egxlab/research/strategy_binding.py",
     "lax = relaxed_gates(packet.gate_spec, gov)", "lax = []",
     SB + "test_a_relaxed_gate_spec_cannot_approve_failing_stored_metrics"),
    ("R2 H2 AI idea source without involvement accepted", "src/egxlab/research/provenance.py",
     "if sources & set(AI_SOURCES) and all(", "if False and all(",
     PV + "test_an_ai_or_mixed_idea_source_without_recorded_involvement_is_not_independent"),
    ("R3 H3 wall-clock comparison", "src/egxlab/research/prospective.py",
     "ok[f.name] = v.astimezone(timezone.utc)", "ok[f.name] = v",
     FW + "test_times_are_compared_as_instants_across_the_cairo_dst_fold"),
    ("R4 M1 any version counts as held", "src/egxlab/research/prospective.py",
     "if cur is not None and cur[1] == price:", "if cur is not None:",
     FW + "test_the_input_version_actually_used_must_have_been_held_at_issue"),
    ("R5 M3 backfilled forecasts counted", "src/egxlab/pipeline.py",
     "and issued_before_target(f.issued_at, f.anchor_session, f.horizon_sessions, calendar)]", "]",
     FW + "test_the_daily_forward_record_excludes_forecasts_issued_after_their_target"),
    ("R6 M4 exposures from the head only", "src/egxlab/research/provenance.py",
     "exposures = list({(e.who, e.start, e.end, e.description): e for r in history for e in r.known_exposures}.values())",
     "exposures = list(p.known_exposures)",
     PV + "test_a_correction_cannot_remove_a_declared_exposure_model_or_involvement"),
    ("R7 M5 offline provider accepted", "src/egxlab/research/provenance.py",
     "if m.provider.strip().lower() in OFFLINE_PROVIDERS:", "if False:",
     PV + "test_an_offline_provider_is_never_training_boundary_evidence"),
    ("R8 M6 D1 not re-checked", "src/egxlab/research/strategy_binding.py",
     'if m.get("dsr") is not None and (m["n_trial_sharpes"] < 2 or m["var_trial_sharpes_unavailable"]):', "if False:",
     SB + "test_a_dsr_without_a_trial_spread_or_without_the_runners_search_accounting_is_refused"),
    ("R9 M7 hypothesis status ignored", "src/egxlab/research/strategy_binding.py",
     "if status != C.HypothesisStatus.PROMOTION_CANDIDATE:", "if False:",
     SB + "test_approval_needs_the_hypothesis_to_be_a_promotion_candidate"),
    ("R10 M8 family not compared", "src/egxlab/research/strategy_binding.py",
     "if not (packet.family == b.family == t.family):", "if False:",
     SB + "test_a_relabelled_family_cannot_hide_failed_trials"),
    ("R11 L5 any DEMO approval exempt", "src/egxlab/research/strategy_binding.py",
     ' and approval.packet_id == DEMO_DEMONSTRATION_PACKET:', ":",
     SB + "test_only_the_labelled_demo_demonstration_runs_without_bound_evidence"),
    ("R12 M9 API offers unbound packets", "src/egxlab/api/status.py",
     "problems = SB.verify_for_approval(s, p)", "problems = []",
     SB + "test_owner_facing_status_does_not_offer_or_name_a_refused_strategy"),
    ("R13 L4 other-origin statements count", "src/egxlab/research/provenance.py",
     "if r.origin == origin]", "]",
     PV + "test_a_record_of_another_origin_does_not_count"),
]


def run(node: str) -> int:
    r = subprocess.run([PY, "-m", "pytest", "-o", "addopts=", "-q", "-p", "no:cacheprovider", node], cwd=WORK,
                       env={**os.environ, "PYTHONPATH": str(WORK / "src")}, capture_output=True, text=True)
    return r.returncode


results = []
for name, rel, old, new, node in MUTATIONS:
    f = WORK / rel
    orig = f.read_bytes().decode("utf-8")
    norm = orig.replace("\r\n", "\n")
    assert norm.count(old) == 1, (name, norm.count(old))
    f.write_bytes(norm.replace(old, new).encode("utf-8"))
    mutated = run(node)
    f.write_bytes(orig.encode("utf-8"))
    restored = run(node)
    results.append({"mutation": name, "test": node.split("::")[1], "mutated_exit": mutated, "restored_exit": restored,
                    "caught": mutated != 0 and restored == 0})
    print(json.dumps(results[-1]), flush=True)
print(json.dumps({"caught": sum(r["caught"] for r in results), "of": len(results)}))
