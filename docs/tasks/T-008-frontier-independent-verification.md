# T-008 — Independent verification of the frontier engine and the shared out-of-sample accounting

Status: ACTIVE (verification; started 2026-10-28 on the owner's confirmation of the engine queue).
Writer: Claude Code / Opus 5.5 lead (this file and the evidence folder). Verification tests: a Sonnet verifier
subagent (sole writer of the test file while it works). Reviewer: a separate Sonnet subagent (`egx-code-reviewer`),
read only, author of nothing it reviews. Lead and verifier never write at the same time.
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-008   Branch: task/T-008   Base: `758c878` (code identical to `7b372d0`)
Base check (2026-10-28): the main checkout is on `claude/egx-quant-lab-build-xrej1s` at `758c878`, clean, not pushed.
The locked, empty `AQR-EGX-wt\T-002` directory is left alone.
Resources: test-home
Frontend checks: not needed (verification tests only)

## Goal
Verify `src/egxlab/quant/frontier.py` (`efficient-frontier/2`) independently, with synthetic data, hand calculations
and external references, together with the shared helpers it uses for out-of-sample accounting
(`montecarlo.wealth_paths`, `momentum.perf`). In scope: `estimate`, `optimise` (all five objectives and the
constraints), `attainable_return_range`, `frontier`, `hrp_weights`, `baselines`, `sleeve_report`, `oos`, and the `run`
wiring (train/test split, summary keys).

Why first (from the proposal): T-004 left `frontier.oos`, the costs and the comparators unverified, and every EPO
`oos_*` figure depends on them. Frontier has no independent review or test file; it is QRP order 2.

## Scope
Editable:
- `tests/unit/test_quant_frontier_independent.py` (new; independent verification tests).
- This file.
Read only: `src/**`, existing tests, earlier task files and evidence.
Out of scope: any engine repair (a repair task is prepared as a file only, not started); other engines (queue items
2–5 get their own tasks); EGX data, collection, admission policy, production data; pushes; integration.

## Owner decisions
- 2026-10-28 (owner, chat): "Confirmed: run the proposed engine queue, starting T-008 frontier verification from
  758c878 under the same workflow." Queue: T-008 frontier, then covariance, factors, pairs, kalman/regression.
- Standing: "Do not push, change collection schedules or admission policies, touch production data, run trades or
  expand into the full lab audit." "Never interpret my absence as approval for an action outside this authorisation."
  The local-integration authorisation of 2026-10-28 named T-004..T-006; it is not assumed to extend to this task.

## Acceptance
- [x] Pre-registration of claims, references, hypotheses, expected answers and tolerances before tests:
      `outputs\tasks\T-008\PREREGISTRATION.md`.
- [ ] External-reference notes: `outputs\tasks\T-008\research\FRONTIER_SOURCES.md`.
- [ ] Independent tests run through verify.ps1; each confirmed defect pinned by a strict xfail
      (`raises=AssertionError`) against the correct behaviour, plus a pin of current output.
- [ ] Existing frontier/EPO/covariance/study/API selection passes on the unchanged engine:
      `powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\verify.ps1 -Task T-008 -CommandLine "python -m pytest tests/unit/test_quant_frontier_independent.py tests/unit/test_quant_frontier.py tests/unit/test_quant_epo.py tests/unit/test_quant_epo_independent.py tests/unit/test_quant_epo_t005.py tests/unit/test_quant_covariance.py tests/unit/test_quant_study.py tests/unit/test_quant_study_t006.py tests/unit/test_api_quant.py -rxX"`
- [ ] A separate read-only review of the tested commit, recorded under Review; blocking/high findings resolved.
- [ ] Assessment, findings, verdict and next action under `outputs\tasks\T-008\`; repair task (if any) as a file only.

## Bookkeeping-only paths
This file. Every other change needs a new stamp.

## Checks (stamps only, newest first; under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-008\runs\`)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |

## Later queue (owner-confirmed order; each gets its own task when T-008 closes)
1. covariance (MP cleaning, LW); 2. factors; 3. pairs; 4. kalman and regression.

## Log (newest first)
- 2026-10-28 lead: worktree created from `758c878`; pre-registration written (claims C1–C10, hypotheses H1–H8).

## Next action
Gather external-reference notes (Haiku), then the Sonnet verifier writes the independent test file.
