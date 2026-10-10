"""Reversal (mutation) checks for the repairs of the independent audit of 2423501 (F1-F3): undo one guard at a time in
an isolated copy of the working tree and confirm that the named regression fails; the unmutated copy must pass. Never
writes to the repository.

Usage: python reversal_checks.py <empty work dir> <out.json>"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(r"C:\Users\mofah\Desktop\AQR-EGX")
WORK, OUT = Path(sys.argv[1]), Path(sys.argv[2])
PY = r"C:\Users\mofah\AppData\Local\egx-py312\Scripts\python.exe"
T = "tests/invariants/test_dr009_audit_repairs.py::"
PIPE, BIND, HELP = "src/egxlab/pipeline.py", "src/egxlab/research/strategy_binding.py", "src/egxlab/ui/helpers.py"
RUNNER = "src/egxlab/research/runner.py"
MUTATIONS = [
    ("A1 F1 only the last interval's withholding is kept", PIPE,
     "        withheld += [w for w in res.withheld if w not in withheld]", "        withheld = list(res.withheld)",
     T + "test_f1_uncertainty_in_an_earlier_interval_stops_the_whole_account_and_a_retry"),
    ("A2 F1 withholding checked after new events are written", PIPE,
     "        if withheld:              # checked before", "        if False:              # checked before",
     T + "test_f1_uncertainty_in_the_current_interval_writes_nothing_new"),
    ("A3 F2 comparable trials need not share the comparison context", BIND,
     "            and not comparison_context_problems(v) and vc.get(\"comparison_context\") == context)",
     "            and not comparison_context_problems(v))", T + "test_f2_a_spread_never_mixes_information_clocks"),
    ("A4 F2 a context inconsistent with its own record is accepted", BIND, "    if diff:\n        out.append(f\"COMPARISON_CONTEXT_INVALID",
     "    if False:\n        out.append(f\"COMPARISON_CONTEXT_INVALID", T + "test_f2_tampered_or_inconsistent_references_are_refused"),
    ("A5 F2 the verifier trusts the recorded comparable ids", BIND,
     "        if v is None or not _comparable(v, t.family, t.trial_number, context):", "        if v is None:",
     T + "test_f2_tampered_or_inconsistent_references_are_refused"),
    ("A6 F2 a changed code revision stays comparable", BIND,
     "           \"data_hash\": data_hash, \"code_revision\": code_revision,", "           \"data_hash\": data_hash,",
     T + "test_f2_a_changed_code_rule_or_cost_context_is_not_comparable[code]"),
    ("A7 F3 buys are not limited by settled cash", PIPE, "        funded = fit(min(o.target_value, budget), px, lot, cx)",
     "        funded = desired", T + "test_f3_zero_settled_cash_makes_every_target_conditional"),
    ("A8 F3 the reserve is subtracted a second time (review F3-1)", PIPE,
     "    budget = max(Decimal(0), book.available_cash)", "    budget = max(Decimal(0), book.available_cash - reserve)",
     T + "test_f3_the_reserve_is_left_once_by_the_targets_as_in_the_evaluated_replay"),
    ("A9 F3 unsettled proceeds fund buys", PIPE, "    budget = max(Decimal(0), book.available_cash)",
     "    budget = max(Decimal(0), eq)", T + "test_f3_zero_settled_cash_makes_every_target_conditional"),
    ("A10 F3 buys do not share one budget", PIPE, "        budget -= funded * px + cost", "        pass",
     T + "test_f3_several_buys_share_one_partial_budget"),
    ("A11 F3 conditional rows are dropped from the suggestions", HELP,
     "        if not same or p.get(\"funding\") in (\"PARTLY_FUNDED\", \"UNFUNDED\"):", "        if not same:",
     T + "test_f3_conditional_rows_are_shown_as_suggestions"),
    ("A12 F2 every action of the origin enters the context (review F2-1)", RUNNER,
     "            return any(d is not None and d <= end for d in days)", "            return True",
     T + "test_f2_only_corporate_actions_dated_in_the_window_change_the_context[after-2]"),
    ("A13 F2 a comparable trial's config_hash is not re-checked (review F2-2)", BIND,
     "    if content_hash(cfg) != t.config_hash:", "    if False:",
     T + "test_f2_tampered_or_inconsistent_references_are_refused"),
]


def fresh(name: str) -> Path:
    root = WORK / name
    if root.exists():
        shutil.rmtree(root)
    for part in ("src", "tests", "config", "third_party"):
        shutil.copytree(REPO / part, root / part, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", ".vitest"))
    shutil.copy2(REPO / "pyproject.toml", root / "pyproject.toml")
    return root


def pytest(root: Path, target: str) -> tuple[bool, str]:
    env = {**os.environ, "PYTHONPATH": str(root / "src"), "PYTHONDONTWRITEBYTECODE": "1"}
    r = subprocess.run([PY, "-m", "pytest", "-o", "addopts=", "-q", "-p", "no:cacheprovider", target], cwd=root, env=env,
                       capture_output=True, text=True)
    lines = [x for x in r.stdout.splitlines() if x.strip()]
    return r.returncode == 0, lines[-1] if lines else r.stderr[-300:]


results = []
base = fresh("unmutated")
ok, last = pytest(base, T.rstrip(":"))
results.append({"check": "unmutated test_dr009_audit_repairs.py", "passed": ok, "summary": last})
for i, (label, rel, old, new, target) in enumerate(MUTATIONS):
    root = fresh(f"a{i + 1}")
    f = root / rel
    text = f.read_text(encoding="utf-8")
    if text.count(old) != 1:
        results.append({"check": label, "caught": None, "summary": f"mutation text found {text.count(old)} times"})
        continue
    f.write_text(text.replace(old, new, 1), encoding="utf-8")
    ok, last = pytest(root, target)
    results.append({"check": label, "caught": not ok, "test": target, "summary": last})
    shutil.rmtree(root)
caught = sum(1 for r in results if r.get("caught"))
summary = {"unmutated_pass": all(r["passed"] for r in results if "passed" in r), "caught": caught,
           "mutations": len(MUTATIONS), "results": results}
OUT.write_text(json.dumps(summary, indent=1), encoding="utf-8")
print(json.dumps({k: summary[k] for k in ("unmutated_pass", "caught", "mutations")}))
