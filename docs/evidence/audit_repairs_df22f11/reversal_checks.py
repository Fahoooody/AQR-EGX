"""Reversal (mutation) checks for the repairs of the independent audit of df22f11: undo one repaired guard at a time in an
isolated copy of the working tree and confirm that the named regression fails; restore and confirm it passes. A mutation may
need several edits (a guard enforced in two places). Never writes to the repository."""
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

COL = "src/egxlab/staging/collection.py"
CORE = "src/egxlab/staging/core.py"
PRO = "src/egxlab/research/prospective.py"
PRV = "src/egxlab/research/provenance.py"
BIND = "src/egxlab/research/strategy_binding.py"
WF = "src/egxlab/research/workflow.py"
REGF = "src/egxlab/research/registry.py"
RUN = "src/egxlab/research/runner.py"
UA = "tests/unit/test_collection_adapter.py::"
FW = "tests/invariants/test_forward_evidence_contract.py::"
PV = "tests/invariants/test_selection_provenance.py::"
SB = "tests/invariants/test_strategy_evidence_binding.py::"
MUTATIONS = [
    ("A1 F1 quote identity without the quote derivation", [(COL, 'derivation={"quote_derivation": QUOTE_DERIVATION_VERSION,',
                                                            'derivation=None and {"quote_derivation": QUOTE_DERIVATION_VERSION,')],
     UA + "test_identical_raw_pages_in_two_captures_are_both_retained_and_the_later_is_marked_a_repeat"),
    ("A2 F1 repeated raw page not noted", [(COL, "earlier = (page_first_seen or {}).get(sha) if sha else None", "earlier = None")],
     UA + "test_identical_raw_pages_in_two_captures_are_both_retained_and_the_later_is_marked_a_repeat"),
    ("A3 F1 selection keyed without the capture", [(CORE, 'return "|".join(parts + [f"capture={capture}"] if capture else parts)',
                                                    'return "|".join(parts)')],
     UA + "test_reimporting_repeated_pages_adds_no_selection_rows_and_supersedes_no_observation"),
    ("A4 F2 issuance before the freeze accepted", [(PRO, "if frozen and issued and issued <= frozen:", "if False:")],
     FW + "test_a_prediction_issued_before_the_final_freeze_cannot_qualify_by_being_stored_later"),
    ("A5 F2 issuance at the freeze accepted", [(PRO, "if frozen and issued and issued <= frozen:",
                                                "if frozen and issued and issued < frozen:")],
     FW + "test_equality_boundaries_are_explicit"),
    ("A6 F2 storage before issuance accepted", [(PRO, "if issued and stored and stored < issued:", "if False:")],
     FW + "test_storage_cannot_precede_issuance"),
    ("A7 F2 malformed times not withheld", [(PRO, "if not isinstance(v, datetime):", "if False:")],
     FW + "test_malformed_required_times_are_withheld_never_prospective"),
    ("A8 F2 malformed flags not withheld", [(PRO, 'if not (isinstance(v, bool) or (v is None and f.name == "outcome_session_verified")):',
                                             "if False:")],
     FW + "test_malformed_flags_are_withheld"),
    ("A9 F3 a same-model correction erases the declared boundary",
     [(PRV, 'covered = sorted({m.training_boundary for m in entries if m.boundary_status == "DOCUMENTED"',
       'covered = [] and sorted({m.training_boundary for m in entries if m.boundary_status == "DOCUMENTED"')],
     PV + "test_a_correction_of_the_same_model_cannot_erase_a_declared_exposure"),
    ("A10 F4 inverted interval recorded", [(PRV, '    if bad:\n        raise ValueError(f"exposure interval inverted',
                                            '    if False:\n        raise ValueError(f"exposure interval inverted')],
     PV + "test_inverted_intervals_are_rejected_and_legacy_malformed_records_assess_unknown"),
    ("A11 F4 legacy inverted interval ignored", [(PRV, '            if e.start > e.end:\n                unknown.append(f"EXPOSURE_INTERVAL_INVALID',
                                                  '            if False:\n                unknown.append(f"EXPOSURE_INTERVAL_INVALID')],
     PV + "test_inverted_intervals_are_rejected_and_legacy_malformed_records_assess_unknown"),
    ("A12 F4 draft context not checked", [(PRV, "if draft is not None and ((draft.subject_kind",
                                           "if False and draft is not None and ((draft.subject_kind")],
     PV + "test_a_draft_must_match_the_assessed_subject_origin_and_version"),
    ("A13 F4 inverted evaluation window accepted", [(PRV, '    elif start > end:\n        unknown.append(f"INVALID_EVALUATION_WINDOW',
                                                     '    elif False:\n        unknown.append(f"INVALID_EVALUATION_WINDOW')],
     PV + "test_an_inverted_window_or_an_unsupported_version_assesses_unknown"),
    ("A14 F4 unsupported stored version assessed", [(PRV, "if any(r.version != PROVENANCE_VERSION for r in history):", "if False:")],
     PV + "test_an_inverted_window_or_an_unsupported_version_assesses_unknown"),
    ("A15 F5 promotion without confirmation", [(WF, 'if packet.all_passed and binding.approvable and conf.get("status") in SB.CONFIRMED:',
                                                "if packet.all_passed and binding.approvable:")],
     SB + "test_a_real_candidate_without_selection_provenance_stays_research_only"),
    ("A16 F5 approval ignores an unestablished confirmation", [(BIND, 'if cur["status"] not in CONFIRMED:', "if False:")],
     SB + "test_an_exposed_selection_cannot_be_approved"),
    ("A17 F5 confirmation subject/window not compared",
     [(BIND, 'elif (conf.get("subject"), conf.get("window")) != (cur["subject"], cur["window"]):', "elif False:")],
     SB + "test_a_mismatched_confirmation_subject_or_window_is_refused"),
    ("A18 F5 re-promotion without re-checking",
     [(WF, 'problems = [p for p in SB.verify_for_approval(writer, packet) if not p.startswith("HYPOTHESIS_NOT_PROMOTION_CANDIDATE")]',
       "problems = []")],
     SB + "test_provenance_recorded_after_packaging_is_rechecked_and_can_repromote"),
    ("A19 F5 campaign model knowledge ignored",
     [(BIND, 'lower("UNKNOWN", CP.model_knowledge_reasons(store, camp))', 'lower("UNKNOWN", [])')],
     PV + "test_a_model_consulted_by_the_proposing_campaign_keeps_the_confirmation_unknown"),
    ("A20 F6 gate passes any stress multiplier", [(REGF, "s is not None and s > 0 and mult in (None, COST_STRESS_REQUIRED),",
                                                   "s is not None and s > 0,")],
     SB + "test_the_2x_cost_gate_fails_for_a_metric_measured_at_another_multiplier"),
    ("A21 F6 runner labels any stress as 2x", [(RUN, "if mult == REG.COST_STRESS_REQUIRED:", "if True:")],
     SB + "test_the_runner_labels_only_a_true_2x_stress_as_the_2x_cost_metric"),
    ("A22 F6 approval ignores the stored stress policy",
     [(BIND, "if mult != req or cfg_mult != req or not isinstance(s2, (int, float))", "if False and not isinstance(s2, (int, float))")],
     SB + "test_approval_checks_the_stored_stress_configuration_and_measured_multiplier"),
    ("A23 F7 approval skips the supporting trials", [(BIND, "out += supporting_trial_problems(store, t)", "out += []")],
     SB + "test_a_selection_naming_a_candidate_absent_from_its_variant_trials_is_refused"),
    ("A24 F7 binding skips the supporting trials",
     [(BIND, 'blocking = d["problems"] + unit_problems(d["unit"]) + supporting_trial_problems(writer, stored)',
       'blocking = d["problems"] + unit_problems(d["unit"])')],
     SB + "test_a_selection_naming_a_candidate_absent_from_its_variant_trials_is_refused"),
    ("A25 F7 both supporting-trial checks removed",
     [(BIND, "out += supporting_trial_problems(store, t)", "out += []"),
      (BIND, 'blocking = d["problems"] + unit_problems(d["unit"]) + supporting_trial_problems(writer, stored)',
       'blocking = d["problems"] + unit_problems(d["unit"])')],
     SB + "test_a_selection_naming_a_candidate_absent_from_its_variant_trials_is_refused"),
    ("A26 F7 variant parameters not compared", [(BIND, 'if vc.get("params") != variants[i]:', "if False:")],
     SB + "test_a_selection_naming_a_candidate_absent_from_its_variant_trials_is_refused"),
    ("A27 F7 errored selected variant accepted", [(BIND, "elif i in picks and v.status != C.TrialStatus.SUCCEEDED:", "elif False:")],
     SB + "test_an_errored_or_unrecorded_supporting_trial_cannot_authorize_a_fixed_candidate"),
    ("A28 F7 runner does not record its variant trials", [(RUN, '"variant_trial_ids": [variant_ids[g] for g in sorted(variant_cfg)]}',
                                                           '"variant_trial_ids": []}')],
     SB + "test_the_runner_records_this_runs_exact_variant_trials"),
    # repairs after the independent review of these repairs (H1, M1, INFO)
    ("A29 R-H1 repromote ignores the current status", [(WF, "if status != C.HypothesisStatus.RESEARCH_CANDIDATE:", "if False:")],
     SB + "test_repromotion_needs_a_research_candidate_and_the_latest_family_evidence"),
    ("A30 R-H1 repromote ignores later family trials",
     [(WF, '        if later:\n            raise ValueError(f"cannot promote: {len(later)}',
       '        if False:\n            raise ValueError(f"cannot promote: {len(later)}')],
     SB + "test_repromotion_needs_a_research_candidate_and_the_latest_family_evidence"),
    ("A31 R-M1 proposing campaign's own statement ignored", [(BIND, 'if own["status"] != "ESTABLISHED":', "if False:")],
     PV + "test_a_campaign_proposed_hypothesis_needs_a_consistent_statement_and_a_clean_campaign"),
    ("A32 R-M1 statement contradicting the proposal accepted",
     [(BIND, "if heads and not any(h.idea_source in PV.AI_SOURCES for h in heads):", "if False:")],
     PV + "test_a_campaign_proposed_hypothesis_needs_a_consistent_statement_and_a_clean_campaign"),
    ("A33 R-M1 proposing campaign's data access ignored",
     [(BIND, '[f"CAMPAIGN {cid} DATA_ACCESS: {r}" for r in final["data_access"]])', "[])")],
     PV + "test_a_campaign_proposed_hypothesis_needs_a_consistent_statement_and_a_clean_campaign"),
    ("A34 R-M1 unresolved proposing campaign skipped",
     [(BIND, "            if camp is None or camp.origin != origin:\n", "            if camp is None:\n                continue\n"
                                                                      "            if camp.origin != origin:\n")],
     PV + "test_a_campaign_proposed_hypothesis_needs_a_consistent_statement_and_a_clean_campaign"),
    ("A35 R-INFO unestablished target session treated as verified",
     [(PRO, "elif ch.outcome_session_verified is None:", "elif False:")],
     FW + "test_an_unestablished_target_session_withholds"),
]


def run(node: str) -> int:
    r = subprocess.run([PY, "-m", "pytest", "-o", "addopts=", "-q", "-p", "no:cacheprovider", node], cwd=WORK,
                       env={**os.environ, "PYTHONPATH": str(WORK / "src"), "PYTHONDONTWRITEBYTECODE": "1"},
                       capture_output=True, text=True)
    return r.returncode


results = []
for name, edits, node in MUTATIONS:
    originals = {}
    for rel, old, new in edits:
        f = WORK / rel
        originals.setdefault(rel, f.read_bytes())
        text = f.read_bytes().decode("utf-8").replace("\r\n", "\n")
        assert text.count(old) == 1, (name, rel, text.count(old))
        f.write_bytes(text.replace(old, new).encode("utf-8"))
    mutated = run(node)
    for rel, raw in originals.items():
        (WORK / rel).write_bytes(raw)
    restored = run(node)
    results.append({"mutation": name, "files": sorted(originals), "test": node.split("::")[1], "mutated_exit": mutated,
                    "restored_exit": restored, "caught": mutated != 0 and restored == 0})
    print(json.dumps(results[-1]), flush=True)
print(json.dumps({"caught": sum(r["caught"] for r in results), "of": len(results)}))
