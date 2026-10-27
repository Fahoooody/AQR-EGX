# T-004 — Independent technical review of the EPO engine (`src/egxlab/quant/epo.py`)

Status: IN_PROGRESS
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

## Acceptance
- [ ] Claimed variant, sources, conventions, expected answers and tolerances recorded before tests:
      `outputs\tasks\T-004\PREREGISTRATION.md`, `research\EPO_SOURCES.md` (observation).
- [ ] Independent tests run through verify.ps1 on this worktree; each confirmed defect pinned by a strict xfail
      against the correct behaviour. Proved by:
      `powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\verify.ps1 -Task T-004 -CommandLine "python -m pytest tests/unit/test_quant_epo_independent.py -rxX"`
- [ ] Existing EPO tests and the covariance/frontier/study/API selection pass on the unchanged engine. Proved by:
      `... -CommandLine "python -m pytest tests/unit/test_quant_epo.py tests/unit/test_quant_epo_independent.py tests/unit/test_quant_covariance.py tests/unit/test_quant_frontier.py tests/unit/test_quant_study.py tests/unit/test_api_quant.py"`
- [ ] A separate read-only review of the tested commit by a different model, recorded under Review.
- [ ] Assessment, findings, verdict and next action saved under `outputs\tasks\T-004\`.

## Owner decisions
- 2026-10-28 (Claude Code session, pasted brief): "Carry out an independent technical review of AQR Lab's Enhanced
  Portfolio Optimization (EPO) engine, including its mathematical correctness and application integration." "Keep
  production engine code read-only." "If repairs are needed, prepare a narrowly scoped repair task as a file only; do
  not begin it." "Do not push, change collection schedules or admission policies, touch production data, run trades or
  expand into the full lab audit."

## Bookkeeping-only paths
This file. Every other change needs a new stamp.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-10-27 22:30 UTC | Interpreter 3.12.14; numpy 2.5.3, scipy 1.18.1, pandas 2.3.3, cvxpy 1.9.3, PyPortfolioOpt 1.6.0, scikit-learn 1.9.1; no riskfolio/skfolio installed; nothing installed for T-004 | lead | this file |
| 2026-10-28 | Primary sources: paper PDF not machine-readable to the tools; formulas taken from the CRAN `epo` R source (read by the lead) and the CFA abstract | Haiku researcher + lead | `outputs\tasks\T-004\research\EPO_SOURCES.md` |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |

## Log (newest first)
- 2026-10-28 00:35 lead: pre-registration written; worktree created from `a699c53`.

## Next action
Sonnet verifier writes `tests/unit/test_quant_epo_independent.py` from `PREREGISTRATION.md` §4 and runs it through
verify.ps1.
