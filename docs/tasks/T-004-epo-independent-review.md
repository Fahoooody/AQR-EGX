# T-004 — Independent technical review of the EPO engine (`src/egxlab/quant/epo.py`)

Status: DONE (2026-10-28): verification accepted by independent review; findings F-1/F-2/F-3/F-5..F-8 repaired or relabelled
in T-005 (ACCEPTED); F-4 is T-006. Status at closing was: REVIEW. Verification is complete and independently reviewed (re-review of `4aa9324`: ACCEPT). Engine verdict:
**REPAIR REQUIRED**. Simple-form EPO is verified only where `1'Sigma_s^-1 mu_s` is clearly positive; F-1/F-2 are High.
Repair task prepared as a file only: `docs/tasks/T-005-epo-repair.md` (PROPOSED, not started). Not pushed, not integrated.
Assessment: `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-004\ASSESSMENT.md`; acceptance map: `...\ACCEPTANCE.md`.
Writer: Claude Code / Opus 5.5 lead (this file only), since 2026-10-28 00:30 Cairo. Verification tests: a Sonnet
verifier subagent (sole writer of the test file while it works). Reviewer: a separate Sonnet subagent
(`egx-code-reviewer`), read only, author of nothing it reviews. Lead and verifier never write at the same time.
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-004   Branch: task/T-004   Base: `a699c534128bddc954580f4966405b8c982f7050`
Base check (2026-10-28 00:25 Cairo): the main checkout is on `claude/egx-quant-lab-build-xrej1s` at `a699c53`, clean
(`git status --porcelain` empty), unpushed checkpoint as reported. No `task/T-004` branch, worktree or task file
existed. No other task file assigns an EPO review (T-001/T-002 record it only as outstanding programme work).
`epo.py` at the base: git blob SHA-256 (LF) `14c6d1d5…52659`, equal to the hash recorded in T-002; the CRLF working
copy hashes `b97911a3…`. The locked, empty former `AQR-EGX-wt\T-002` directory is left alone.
Resources: test-home
Frontend checks: not needed (no frontend change)

## Goal
Independently verify the mathematical correctness and application integration of the EPO engine delivered and
self-reviewed by Qoder (`evidence/p2/epo_review.md`, a self-review). Synthetic data, hand calculations and an external
reference only; no EGX dataset; no investment claim.

## Scope
Editable:
- `tests/unit/test_quant_epo_independent.py` (new; independent verification tests).
- This file.
Read only: `src/**` (all engine code, including `epo.py`, `covariance.py`, `frontier.py`, `study.py`, `workbench.py`),
existing tests, Qoder's delivery, T-001..T-003 files and evidence.
Out of scope: any engine repair; other engine reviews; the full repository suite; data collection, admission policy,
production data, pushes.

## Acceptance (full map: `outputs\tasks\T-004\ACCEPTANCE.md`)
- [x] Claimed variant, sources, conventions, expected answers and tolerances recorded before tests:
      `outputs\tasks\T-004\PREREGISTRATION.md`, `research\EPO_SOURCES.md` (observation; the paper text itself was not read).
- [x] Independent tests run through verify.ps1 on this worktree; each confirmed defect pinned by a strict xfail
      (`raises=AssertionError`) against the correct behaviour, plus a pin of the current output. Proved by the
      clean-commit selection stamp below (`-rxX`: 9 xfailed, each named).
- [x] Existing EPO tests and the covariance/frontier/study/API selection pass on the unchanged engine. Proved by:
      `powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\verify.ps1 -Task T-004 -CommandLine "python -m pytest tests/unit/test_quant_epo.py tests/unit/test_quant_epo_independent.py tests/unit/test_quant_covariance.py tests/unit/test_quant_frontier.py tests/unit/test_quant_study.py tests/unit/test_api_quant.py -rxX"`
      Not the full repository suite.
- [x] A separate read-only review of the tested commit by a different model, recorded under Review.
- [x] Assessment, findings, verdict and next action saved under `outputs\tasks\T-004\`.

## Owner decisions
- 2026-10-28 (Claude Code session, pasted brief): "Carry out an independent technical review of AQR Lab's Enhanced
  Portfolio Optimization (EPO) engine, including its mathematical correctness and application integration." "Keep
  production engine code read-only." "If repairs are needed, prepare a narrowly scoped repair task as a file only; do
  not begin it." "Do not push, change collection schedules or admission policies, touch production data, run trades or
  expand into the full lab audit."

## Bookkeeping-only paths
This file, plus `docs/tasks/T-005-epo-repair.md` (a proposed task record; no test or code reads it). Every other change
needs a new stamp.

## Checks (stamps only, newest first; paths under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-004\`)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-10-27 22:51 | **PASS, 115 passed, 9 xfailed, 1 warning; final, clean** | HEAD `4aa9324`, 0 changed paths; egxlab from T-004 | six-file selection with `-rxX` (Acceptance) | `runs\20261027T225151093Z_075321_4aa93243\stamp.json` |
| 2026-10-27 22:50 | PASS, 30 passed, 9 xfailed | d66f8f9 + dirty = 4aa9324 content | `python -m pytest tests/unit/test_quant_epo_independent.py -rxX` | `runs\20261027T225054607Z_76b64b_d66f8f9a` |
| 2026-10-27 22:50 | FAIL, 1 failed, 29 passed, 9 xfailed | round-2 draft | same | `runs\20261027T225015819Z_7d2aea_d66f8f9a`: test bug in I1 (cash factor applied twice); test fixed, engine unchanged |
| 2026-10-27 22:40 | PASS, 109 passed, 7 xfailed, 1 warning | HEAD `d66f8f9`, clean (round 1) | six-file selection (no `-rxX`) | `runs\20261027T224022789Z_568c5a_d66f8f9a` |
| 2026-10-27 22:40 | no stamp (PowerShell parameter error) | — | lead's command lost the backslash of `scripts\verify.ps1` under bash quoting; rerun | none |
| 2026-10-27 22:38 | PASS, 24 passed, 7 xfailed | 527ebfd + dirty (round-1 test file) | `python -m pytest tests/unit/test_quant_epo_independent.py -rxX` | `runs\20261027T223841448Z_75d5ec_527ebfd3` |
| 2026-10-27 22:37 | PASS (run with `-s` to capture observed values) | same | same with `-s` | `runs\20261027T223742846Z_4a7a88_527ebfd3` |
| 2026-10-27 22:36 | FAIL, 1 failed | same | same | `runs\20261027T223645070Z_9b0e4e_527ebfd3`: S4 placeholder pin 90, observed 91 |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-10-27 22:30 UTC | Interpreter 3.12.14; numpy 2.5.3, scipy 1.18.1, pandas 2.3.3, cvxpy 1.9.3, PyPortfolioOpt 1.6.0, scikit-learn 1.9.1; no riskfolio/skfolio installed; nothing installed for T-004 | lead | this file |
| 2026-10-28 | Primary sources: paper PDF not machine-readable to the tools; formulas taken from the CRAN `epo` R source (read by the lead) and the CFA abstract | Haiku researcher + lead | `outputs\tasks\T-004\research\EPO_SOURCES.md` |

## Findings (detail, reproduction and repair in `ASSESSMENT.md` §4; engine `epo.py` blob `14c6d1d5…`, unchanged)
- F-1 High: simple form with `s = 1'Sigma_s^-1 mu_s < 0` normalises to a negative-risk-aversion portfolio, labelled
  OPTIMAL. Default run, long-only: 100% in the negative-mean asset. 91 of 200 seeded cases are affected.
- F-2 High: the anchored form has gamma = s/budget < 0 (same root).
- F-6 Medium: near-zero positive s gives leverage 1e5 to 1e9, labelled OPTIMAL (`long_only=False`).
- F-3 Medium, labelling: the "anchored" form lacks the reference endpoints, yet SPEC calls it the paper's.
- F-4 Medium: the study accepts an upstream covariance fitted on a later window and still publishes `oos_*`; the
  repair belongs in `study.py`.
- F-5, F-7, F-8 Low: wording; an unused anchor changes the refusal class; `DEGENERATE_TOL` absolute below 1.

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| d66f8f9 | Claude Code / separate Sonnet subagent (`egx-code-reviewer`), read only; `verification\REVIEW_1.md`, probes `verification\review_probes\` | (1) F-1 invariant re-derived: correct. (2) Sources inadequate to assert F-3 as "not the paper's" (Medium, ESCALATE). (3) Pins are not evidence. (4) Sensitivity gaps: +1-row leak, cap integration, in-sample annualisation and path keys undetected (Medium). (5) S4 criterion not implied by the invariant; no `raises=`; trivially true L3; data-dependent P1 (Low). (6) The `-rxX` proof ran on a dirty tree. (7) Missed: near-zero s leverage, unused-anchor classification, `DEGENERATE_TOL` absolute (Low to Medium). Proposed engine verdict endorsed | (2) F-3/F-5 reworded in ASSESSMENT; paper text needed before any F-3 reimplementation (T-005 D-2). (3) Pins listed separately. (4)-(6) fixed by the verifier in `4aa9324` and rerun clean. (7) Added as F-6/F-7/F-8, with F-6/F-7 pinned |
| 4aa9324 | same reviewer, targeted re-review (appended to REVIEW_1.md) | **ACCEPT.** 11 mutants all killed (`mutate2.py`), including M3 (+1-row leak), M7, M10 and M11. All xfails fail on AssertionError. Residual Low: MP mode not in L1; the S4 pin depends on the NumPy stream | Residuals recorded in ACCEPTANCE.md; not blocking |

## Log (newest first)
- 2026-10-28 lead: owner decided T-005 D-1 (refusal for `s <= 0` or gross exposure > 10) and D-2 (relabel, option a);
  T-005 set READY, not started. D-3 open.
- 2026-10-28 01:00 lead: re-review ACCEPT; assessment, acceptance map and T-005 (PROPOSED) written; status REVIEW.
- 2026-10-28 00:51 lead: committed verifier round 2 as `4aa9324`; clean selection PASS (115 passed, 9 xfailed).
- 2026-10-28 00:45 lead: REVIEW_1 received (ACCEPT WITH CHANGES); verifier round 2 requested.
- 2026-10-28 00:40 lead: committed verifier round 1 as `d66f8f9`; clean selection PASS (109 passed, 7 xfailed).
- 2026-10-28 00:35 lead: pre-registration written; worktree created from `a699c53`.

## Next action
T-005 is READY (D-1 and D-2 decided 2026-10-28) and waits for the owner's word to start. D-3 (a separate study-window
task for F-4) is still open.

Independently, the owner may approve integrating `task/T-004` (test file and task records only, engine unchanged)
into `claude/egx-quant-lab-build-xrej1s`. That integration is not acceptance of EPO.
