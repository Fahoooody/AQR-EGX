"""Reversal (mutation) checks for the repairs of the independent audit of d31b812 (R1-R5): undo one repaired guard at a
time in an isolated copy of the working tree and confirm that the named regression fails; restore and confirm it passes.
Never writes to the repository."""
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

BIND = "src/egxlab/research/strategy_binding.py"
WF = "src/egxlab/research/workflow.py"
RUN = "src/egxlab/research/runner.py"
PRV = "src/egxlab/research/provenance.py"
SB = "tests/invariants/test_strategy_evidence_binding.py::"
PV = "tests/invariants/test_selection_provenance.py::"
R1 = SB + "test_a_later_family_trial_stales_an_old_packet_on_every_route_and_a_fresh_one_qualifies"
R2 = SB + "test_an_old_packet_cannot_revive_a_decided_hypothesis"
R2Q = SB + "test_a_fresh_evaluation_of_a_decided_hypothesis_needs_an_explicit_requeue"
R3 = SB + "test_supporting_trials_must_share_the_selections_rules_and_universe"
R3R = SB + "test_the_runner_records_this_runs_exact_variant_trials"
R4 = SB + "test_a_fractional_or_non_integral_candidate_index_is_refused_not_truncated"
R5 = PV + "test_a_correction_preview_is_assessed_with_the_stored_chain"
MUTATIONS = [
    ("B1 R1 approval verification skips search freshness", [(BIND, "    out += freshness_problems(store, t)\n", "")], R1),
    ("B2 R1 freshness check disabled everywhere", [(BIND, "    if not later:\n        return []", "    if True:\n        return []")], R1),
    ("B3 R2 any status may record a result", [(WF, "if current not in EVALUATION_OPEN:", "if False:")], R2),
    ("B4 R2 another hypothesis's packet accepted",
     [(WF, "if packet.hypothesis_id != h.hypothesis_id or binding.hypothesis_id != h.hypothesis_id:", "if False:")], R2),
    ("B5 R2 packet/binding mismatch accepted",
     [(WF, 'if (packet.strategy_spec or {}).get("evidence_binding_id") != binding.binding_id:', "if False:")], R2),
    ("B6 R2 a stale result recorded during an evaluation",
     [(WF, '    if stale:\n        raise ValueError("cannot record a result: "', '    if False:\n        raise ValueError("cannot record a result: "')], R2),
    ("B7 R2 a decided hypothesis re-evaluated without a requeue", [(WF, "    if current in DECIDED:\n", "    if False:\n")], R2Q),
    ("B8 R3 supporting rule ids not compared",
     [(BIND, "if sorted(set(v.rule_versions or [])) != sorted(set(t.rule_versions or [])):", "if False:")], R3 + "[rule_versions]"),
    ("B9 R3 supporting universe not compared", [(BIND, "if v.universe_version != t.universe_version:", "if False:")],
     R3 + "[universe_version]"),
    ("B10 R3 supporting context manifest not compared",
     [(BIND, 'if vc.get("context_manifest") != cfg.get("context_manifest"):', "if False:")], R3 + "[context_manifest]"),
    ("B11 R3 rule ids compared in order, not as a set",
     [(BIND, "if sorted(set(v.rule_versions or [])) != sorted(set(t.rule_versions or [])):",
       "if (v.rule_versions or []) != (t.rule_versions or []):")], R3 + "[rule_versions]"),
    ("B12 R3 runner records no context manifest",
     [(RUN, '        run_cfg["context_manifest"] = ctx.context_manifest(research_end)', "        pass")], R3R),
    ("B13 R4 candidate indices not validated",
     [(BIND, "    bad = [g for g in entries if isinstance(g, bool) or not isinstance(g, int)]", "    bad = []")], R4),
    ("B14 R4 supporting check skips index validation",
     [(BIND, "    if invalid:\n        return invalid\n    picks = set(picked)", "    picks = set(picked)")], R4),
    ("B15 R5 a preview replaces the stored chain", [(PRV, "        history = stored + [draft]", "        history = [draft]")], R5),
    ("B16 R5 a preview need not correct the current head",
     [(PRV, "        if stored and (len(heads_now) != 1 or draft.supersedes != heads_now[0]):", "        if False:")], R5),
    ("B17 R5 an orphan correction previewed as a first statement",
     [(PRV, "        elif not stored and draft.supersedes:", "        elif False:")], R5),
    # repairs after the independent review of this repair (F1, F2, F4)
    ("B18 review-F1 an earlier evaluation's packet closes the open one",
     [(WF, '    if (_stored_order(writer, "TrialRecord", selection.trial_id) or 0) <= (',
       '    if False and (_stored_order(writer, "TrialRecord", selection.trial_id) or 0) <= (')],
     SB + "test_a_failed_requeued_evaluation_cannot_be_closed_by_the_old_packet"),
    ("B19 review-F2 an approval does not decide the hypothesis",
     [(WF, "    approvals = [a for a in store.query(registry.ApprovalRecord) if a.packet_id in packets]", "    approvals = []")],
     SB + "test_an_approval_decides_a_hypothesis_for_requeue"),
    ("B20 review-F4 folds without an index are skipped again",
     [(BIND, '    entries = [f.get("selected_variant", "<missing>") if isinstance(f, dict) else f"<{type(f).__name__} fold>" for f in folds]',
       '    entries = [f["selected_variant"] for f in folds if isinstance(f, dict) and "selected_variant" in f]')], R4),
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
