"""Reversal (mutation) checks for DR-009: undo one guard at a time in an isolated copy of the working tree and confirm
that a named test fails; the unmutated copy must pass. Never writes to the repository.

Not listed (equivalent mutants since the paper account re-derives itself every run): rejecting remainders inside an
interval and sizing order lifetimes from the sessions seen so far change only a run's in-memory state; the stored ledger,
the decisions and the reported rejections are the same.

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
CR, LANE, RUNNER, RESUME = ("tests/invariants/test_continuous_replay.py", "tests/invariants/test_continuous_daily_lane.py",
                            "tests/invariants/test_continuous_runner.py", "tests/unit/test_replay_resume.py")
REG = "tests/invariants/test_continuous_review_regressions.py"
DEFN, CONT, BIND, PIPE, REPLAY = ("src/egxlab/execution/definition.py", "src/egxlab/research/continuous.py",
                                  "src/egxlab/research/strategy_binding.py", "src/egxlab/pipeline.py",
                                  "src/egxlab/execution/replay.py")
MUTATIONS = [
    ("M1 fee-exclusive sizing in the shared definition", DEFN, "fee_inclusive_targets=True", "fee_inclusive_targets=False", CR),
    ("M2 no dividend entitlement at the ex-date", DEFN,
     "                book_action(a)                     # entitlement", "                pass                     # entitlement", CR),
    ("M3 decisions read the latest data, not the cutoff", DEFN,
     "    cut = decision_cutoff(s) if cutoff is None else min(cutoff, decision_cutoff(s))", "    cut = None", CR),
    ("M4 no corporate-action boundary splits", DEFN, "    cuts = set(on) | set(pays)", "    cuts = set()", CR),
    ("M5 order clocks restart at a technical split", DEFN, "carried=live)",
     "carried=[OpenOrder(s.order, s.remaining) for s in live])", CR),
    ("M6 equity re-initialised at each decision", DEFN,
     "    eq = book.equity(held_prices(book.shares, x.close, x.session, x.close_session, events))",
     "    eq = Decimal(1000000)", CR),
    ("M7 a confirmed dividend cancels and replaces like a split", DEFN, "        if divs:\n", "        if divs and False:\n", CR),
    ("M8 the replacement ignores fees already charged", DEFN,
     "(e.fees for e in events if e.reference_id == o.order_id and e.event_type in FILLS), Decimal(0))",
     "(e.fees for e in events if False), Decimal(0))", CR),
    ("M11 no scoped deployment check", BIND,
     "            out += DEF.deployment_problems(spec[\"execution_definition\"], spec[\"evaluated_rules\"], **deployment)",
     "            pass", LANE),
    ("M12 legacy specifications may add an execution definition", BIND,
     "\"execution_definition\": None, \"evaluated_rules\": None, **_definition_keys(d[\"body\"])}",
     "**_definition_keys(d[\"body\"])}", LANE),
    ("M13 the deployment check ignores the lot rule", DEFN,
     "REPLAY_RULE_TYPES = (C.RuleType.LOT_SIZE, C.RuleType.MAX_PARTICIPATION,", "REPLAY_RULE_TYPES = (C.RuleType.MAX_PARTICIPATION,", LANE),
    ("M14 an adaptive policy is approvable", BIND, "    if unit == \"FIXED_CANDIDATE\":\n        return []",
     "    if unit in (\"FIXED_CANDIDATE\", \"ADAPTIVE_POLICY\"):\n        return []", LANE),
    ("M15 an erroring candidate stays selectable", CONT, "        ok = [ci for ci in range(len(cands)) if ci not in errored]",
     "        ok = list(range(len(cands)))", RUNNER),
    ("M16 selection scores read the latest data", CONT,
     "ctxs[key] = RN._Context(store_ro, body[\"expr\"], cfg, cutoff=RN._cutoff(d))",
     "ctxs[key] = RN._Context(store_ro, body[\"expr\"], cfg)", RUNNER),
    ("M17 withheld candidates' Sharpes enter the comparable spread", "src/egxlab/research/runner.py",
     "and t.status == C.TrialStatus.SUCCEEDED and t.metrics.get(\"sharpe\") is not None):",
     "and t.metrics.get(\"sharpe\") is not None):", RUNNER),
    ("M18 the replay re-initialises a carried order's carry clock", REPLAY,
     "            if first:\n                st.carry_left = st.carry_sessions if st.carry_sessions is not None else params.carry_sessions",
     "            if True:\n                st.carry_left = st.carry_sessions if st.carry_sessions is not None else params.carry_sessions", RESUME),
    # repairs of the independent review (findings H1, M1-M4, L1-L4, L6-L8, I2, I3)
    ("R1 H1 paper fills keep the calendar-dependent settlement date", PIPE,
     "        return e.model_copy(update={\"settlement_date\": None}) if e.event_type in DEF.FILLS else e",
     "        return e", LANE),
    ("R2 M1 no history check of the paper account", PIPE,
     "                                  for eid, e in mine.items() if got.get(eid) != e]",
     "                                  for eid, e in mine.items() if False]", REG + "::test_m1_a_corporate_action_recorded_after_its_session_stops_the_paper_account"),
    ("R3 M2 fractional shares from a bonus kept", DEFN, "        elif changing and (held_open * changing[0].share_factor) % 1:",
     "        elif False:", REG + "::test_m2_a_fractional_bonus_is_withheld_not_kept"),
    ("R4 M4 marks not adjusted for a split without a bar", DEFN, "    return close / f", "    return close",
     REG + "::test_m4_a_split_while_the_security_has_no_bar_is_marked_in_post_split_terms"),
    ("R5 L1 undated actions ignored", DEFN, "            if a.security_id in at_risk:\n                out.withheld.append(",
     "            if False:\n                out.withheld.append(", REG + "::test_l1_an_undated_delisting_or_rights_issue_of_a_held_security_withholds"),
    ("R6 L2 a chained replacement subtracts the elapsed wait twice", DEFN,
     "params.max_wait_sessions) - st.waited", "params.max_wait_sessions) - before_n",
     REG + "::test_l2_a_replacement_of_a_replacement_keeps_its_own_remaining_wait"),
    ("R7 L3 a boundary split loses the interval's context", DEFN,
     "        seg_bars = bars[(bars[\"session\"] >= d) & (bars[\"session\"] <= seg[-1])]",
     "        seg_bars = bars[(bars[\"session\"] >= cal[cal.index(b) - 1]) & (bars[\"session\"] <= seg[-1])]",
     REG + "::test_l3_a_boundary_split_keeps_the_limit_lock_context_of_the_unsplit_replay"),
    ("R8 L4 fills read the latest bar versions", CONT, "        cut = RN._cutoff(nxt)\n", "        cut = None\n",
     REG + "::test_l4_a_fill_bar_revised_after_the_next_decision_leaves_that_decision"),
    ("R9 L6 the cost profile is compared by name only", DEFN,
     "        out[\"COST_PROFILE\"] = cost_identity(cost_profile)\n", "", LANE),
    ("R10 L7 approval trusts the recorded Sharpe spread", BIND,
     "    m = t.metrics or {}\n    var = ", "    m = t.metrics or {}\n    return out\n    var = ",
     REG + "::test_l7_approval_recomputes_the_comparable_spread_from_stored_trials"),
    ("R11 L8 rejected actions act as boundaries", DEFN,
     "IGNORED_ACTIONS = (C.Verification.REJECTED, C.Verification.SUPERSEDED)", "IGNORED_ACTIONS = ()",
     REG + "::test_l8_a_rejected_or_superseded_action_is_not_a_boundary"),
    ("R12 I2 an unbound specification may select daily-lane/2", BIND,
     "    if not spec.get(\"evidence_binding_id\"):      # never", "    if False:      # never",
     REG + "::test_i2_an_unbound_specification_never_selects_daily_lane_2"),
    ("R13 I3 catch-up decisions skip the deployment check", PIPE, "        if s != as_of:      # a catch-up decision",
     "        if False:      # a catch-up decision", REG + "::test_i3_a_catch_up_decision_is_checked_against_the_rules_in_force_on_its_own_session"),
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
for target in sorted({m[4] for m in MUTATIONS}):
    ok, last = pytest(base, target)
    results.append({"check": f"unmutated {target}", "passed": ok, "summary": last})
for i, (label, rel, old, new, target) in enumerate(MUTATIONS):
    root = fresh(f"m{i + 1}")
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
