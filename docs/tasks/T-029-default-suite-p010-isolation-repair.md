# T-029 — Repair E-10: the default suite names the P010 paper path outside a `LIVE_*` constant

Status: DONE (reviewed ACCEPT by Claude Code / Sonnet 5.5 at `9e81365`; integration by the T-028 director)
Writer: Claude Code / Opus 5.5, since 2026-11-03 01:24 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-029   Branch: task/T-029   Base: 9ce59643 (integration head)
Resources: test-home
Frontend checks: not needed (test-only change)

## Goal

Make the default suite green again on T-025 finding E-10 without changing what the T-021 isolation rule means:
`tests/unit/test_quant_factors_independent.py:62` holds a literal path into the owner's output store
(`…\outputs\quant_paper_library_20261028\pdfs\P010.pdf`) in a constant not named `LIVE_*`, read by a default test.

## Scope

Editable: `tests/unit/test_quant_factors_independent.py` (the constant name and the one test that reads it); this file.
Read only: `tests/unit/test_default_suite_isolation.py`, `tests/conftest.py`, every `src/` path.
Out of scope: the isolation rule itself, `KNOWN_UNMIGRATED`, any factors oracle, bound, xfail or expected value.

## Decision taken by the director (recorded for review, not an owner decision)

T-025 left the choice between a `LIVE_*` constant and a `KNOWN_UNMIGRATED` exemption to "the rule owner". The rule's
own text (`test_default_suite_isolation.py` docstring, lines 4-8) says a literal pointing into the owner's output
store is allowed only as a module-level `LIVE_*` constant used only by a `live_data`/`frozen_candidate` test, and
`KNOWN_UNMIGRATED` is for a module that "reads nothing" (its one entry). This test *reads* the PDF, so the exemption
does not fit; the `LIVE_*` + `@pytest.mark.live_data` form is compliance with the rule as written, not a change to it.
Consequence, disclosed: the P010 hash check leaves the default suite and runs only with `--live-data` (the `live_data`
marker description says "live market data or collector files"; a paper-library PDF is a read-only file in the same
output store, the case the rule's docstring covers). No other test in the file reads the PDF.

## Acceptance

- [x] Reproduced: the isolation test fails at base on this file only — stamp `85033b` below.
- [x] Default selection: `tests/unit/test_default_suite_isolation.py` + `tests/unit/test_quant_factors_independent.py`
      pass at the committed tree, with the same xfail (J9) and exactly one more deselection (the hash test) —
      `verify.ps1 -Task T-029 -CommandLine "python -m pytest tests/unit/test_default_suite_isolation.py tests/unit/test_quant_factors_independent.py -p no:randomly -rfEsxX"`.
- [x] Live selection still verifies the source hash — `verify.ps1 -Task T-029 -CommandLine "python -m pytest tests/unit/test_quant_factors_independent.py --live-data -p no:randomly -rfEsxX -k P010_source_hash"`.
- [x] Independent review by a different model (Sonnet; the writer is Opus): ACCEPT, see Review.

## Owner decisions

- 2026-11-03 "Local integration of accepted engine work is authorised by this assignment, subject to existing
  repository gates. Pushing is not authorised." — owner assignment (chat); see T-028.
- 2026-11-01 "Do not restart the project, create unnecessary infrastructure or change mathematics merely to make
  tests pass." — owner brief §2 (quoted in T-025). No mathematics, bound or expected value is changed here.

## Bookkeeping-only paths

This file. Every other change needs a new stamp.

## Checks (stamps only, newest first)

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-02 23:33 | PASS (1 passed, 54 deselected) | `9e81365`, clean | `python -m pytest tests/unit/test_quant_factors_independent.py --live-data -p no:randomly -rfEsxX -k P010_source_hash` | `outputs\tasks\T-029\runs\20261102T233317920Z_cb0e2b_9e813659` |
| 2026-11-02 23:31 | PASS (75 passed, 1 deselected, 1 xfailed J9) | `9e81365`, clean | `python -m pytest tests/unit/test_default_suite_isolation.py tests/unit/test_quant_factors_independent.py -p no:randomly -rfEsxX` | `outputs\tasks\T-029\runs\20261102T233122013Z_322187_9e813659` |
| 2026-11-02 23:30 | PASS (1 passed, 54 deselected) — superseded by the clean-commit stamp | `9ce5964` + dirty (the test file; this file untracked) | `python -m pytest tests/unit/test_quant_factors_independent.py --live-data -p no:randomly -rfEsxX -k P010_source_hash` | `outputs\tasks\T-029\runs\20261102T233011466Z_d94444_9ce59643` |
| 2026-11-02 23:26 | PASS (75 passed, 1 deselected, 1 xfailed J9) — superseded by the clean-commit stamp | `9ce5964` + dirty (same) | `python -m pytest tests/unit/test_default_suite_isolation.py tests/unit/test_quant_factors_independent.py -p no:randomly -rfEsxX` | `outputs\tasks\T-029\runs\20261102T232656151Z_f68409_9ce59643` |
| 2026-11-02 23:25 | **FAIL (reproduced E-10, kept)** 1 failed / 21 passed | `9ce5964`, clean | `python -m pytest tests/unit/test_default_suite_isolation.py -p no:randomly -rfEsxX` | `outputs\tasks\T-029\runs\20261102T232554063Z_85033b_9ce59643` |

## Observations

| When | What was observed | By | Artifact |
| --- | --- | --- | --- |

## Review

| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| `9e81365` | Claude Code / Sonnet 5.5 (read only; writer was Opus 5.5) — `outputs\tasks\T-029\review\REVIEW_1.md` | **ACCEPT.** All four claims confirmed (test-only; `LIVE_P010` read only under `live_data`; complies with the rule, `KNOWN_UNMIGRATED` would have been less correct; exactly one extra deselection). LOW: `pyproject.toml:53` describes `live_data` as live market data or collector files, so a paper-library PDF uses it slightly past its literal text. INFO: the hash check leaves the default suite (disclosed). | LOW **deferred**, wording only, no behaviour: recorded in T-028 for a later governance/docs change (pyproject.toml is outside this task's scope). |

## Log (newest first)

- 2026-11-03 01:40 Claude Code (Opus): clean-commit stamps PASS; Sonnet review ACCEPT recorded; LOW wording finding deferred to T-028.

- 2026-11-03 01:30 Claude Code (Opus): reproduced E-10, renamed `P010` → `LIVE_P010`, marked its one reader
  `live_data`; dirty-tree stamps PASS; committing for clean stamps and review.

## Next action

None in this task. The T-028 director integrates `task/T-029` and runs the post-integration check.
