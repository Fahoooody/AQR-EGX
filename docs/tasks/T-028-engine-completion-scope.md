# T-028 — Research and ML engine completion: scope, dependency order and acceptance

Status: IN_PROGRESS
Writer: Claude Code / Opus 5.5 (director: scope, dependency order, integration, adjudication), since 2026-11-03 01:20 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-028   Branch: task/T-028   Base: 9ce59643 (integration head after the T-027 and T-012 merges)
Resources: test-home
Frontend checks: needed only for the final acceptance run (item F), `npm ci` in the check worktree's `web\` first

## Goal

Finish the existing quantitative research and ML engine as a dependable component: integrate reviewed work, repair
reproduced defects, add the missing independent (paper-pinned) verification for the in-scope engines, check that the
engines are reachable and honestly labelled through the registry/API, and close with a full-suite acceptance run.
This file is the coordination record only; every unit of work has its own task file and worktree.

## Scope (finite; derived from the records, not from a wish list)

Sources used to fix the scope: the owner's 2026-11-03 assignment (engine areas named in it), the owner-approved
paper-verification direction of 2026-10-28 (vault `Paper-Based Method Verification`; `outputs\paper_based_engine_
verification_20261028\COVERAGE_AND_SOURCE_PINS.csv` routing), and T-025's `FINDINGS_REGISTER.md` / `ROADMAP.md`.

| # | Unit | Task | Depends on | State at 2026-11-03 01:20 Cairo |
| --- | --- | --- | --- | --- |
| A1 | Integrate T-026 (A–S paper verification) + T-027 (reservation repair, `avellaneda-stoikov/2`) | T-027 | — | **Integrated** `0a1f799`; post-integration PASS (68 passed), stamp `outputs\tasks\T-027\runs\20261102T231858453Z_ef9c5f_0a1f7990` |
| A2 | Integrate T-012 (reviewed pairs independent tests; T-025 C-1) | T-012 | — | **Integrated** `9ce5964`; pairs files pass, the one failure is E-10 (B1): stamp `outputs\tasks\T-012\runs\20261102T232123031Z_8835d8_9ce59643` |
| B1 | E-10: default suite red — external P010 path outside a `LIVE_*` constant in `test_quant_factors_independent.py:62` | T-029 | — | **Integrated** `ee42998` (+ record fix `44d3514`); Sonnet review ACCEPT; post-integration PASS stamp `outputs\tasks\T-029\runs\20261102T233620278Z_66d448_ee42998b` |
| B2 | Pairs disclosures (T-012 Low findings), computation unchanged; D-c stays the owner's | T-015 | A2 | **Integrated** `e111403` (`pairs-backtester/3`); Opus review ACCEPT; post-integration PASS (74) stamp `outputs\tasks\T-015\runs\20261102T234757521Z_88085b_e1114035` |
| C1 | Hill/EVT tail risk (`quant/tails.py`, `tail-risk/1`, `evt-gof/1`): paper-pinned independent verification | T-030 | — | review 1 ACCEPT_WITH_CHANGES at `014d9ea` (Opus); amendment in progress. Director ruling: at exactly p = 1 − n_u/n eq. (10) reduces to the threshold u, reported as a declared convention; only p strictly below is not estimable. DEFECT-1 (HIGH per review: VaR below the threshold printed), DEFECT-2 (Low, non-finite inputs, wider), DEFECT-3 (Medium, unconditional EVT undisclosed) → repair T-037 |
| C2 | Monte Carlo / stochastic simulation (`quant/montecarlo.py`, `montecarlo-risk/1`) | T-031 | — | review 1 ACCEPT_WITH_CHANGES; amended at `e6dadf7` (58 passed, 4 strict xfails: DEFECT-1 Low ES tie ×2, DEFECT-2 Medium run-end bootstrap non-uniformity undisclosed, DEFECT-3 Low t-mean infinite undisclosed); Opus re-review running → repair T-038 |
| C3 | ML workbench (`research/ml/*`): leakage, preprocessing, alignment, tuning/evaluation separation, baselines, seeds, artifact identity | T-032 | — | review 1 ACCEPT_WITH_CHANGES; amended at `3ced9ed` (37 passed, 5 strict xfails: DEFECT-1 non-finite close/volume, DEFECT-2 calibration wording, DEFECT-3 Medium holdout looks not overlap-aware); Opus re-review running → repair T-039. Dependency recorded, not done: `validate_bar` accepts ±Infinity and raises on NaN (market-data code, outside engine scope) |
| C4 | Almgren–Chriss execution (`quant/execution.py`, `almgren-chriss/1`) | T-033 | — | **Integrated** `d2d3bcc`; Opus review ACCEPT_WITHIN_STATED_SCOPE; post-integration PASS (75 passed, 1 xfailed) `outputs\tasks\T-033\runs\20261103T000416536Z_3ee634_d2d3bcc8` |
| C5 | Order-book simulation (`quant/orderbook.py`, `lob-sim/1`) | T-034 | — | verifier interrupted by the usage limit 2026-11-03 ~02:15 Cairo, resumed |
| R1 | Repairs: T-036 Almgren–Chriss (refuse η̃ ≤ 0, `panel_kinds=(none,)`, `almgren-chriss/2`); T-037 tails, T-038 Monte Carlo, T-039 ML (opened after each C-review closes) | T-036…T-039 | the C-review | T-036 at REVIEW `af8664d` (all 5 stamps PASS), Opus review running |
| C6 | Experiments, presets, study composition, joint analysis, registry reachability, saved-experiment reopen, engine refusals and labels (`quant/workbench.py`, `study.py`, `experiments.py`, quant API routes) | T-035 | C1–C5 code changes, if any | open |
| F | Final acceptance: full backend suite + frontend checks on the integrated head, compared test-by-test with the T-025 baseline (`runs\20261101T143015805Z_430a4d_1bf39845`: 1 failed E-10, 3220 passed, 4 skipped, 29 deselected, 6 xfailed) | T-028 | all above | open |

Each C-unit follows the 2026-10-28 method: pin the primary source (title/version/hash/equation and page) or record
the gap; freeze a short specification separating paper, library adaptation and AQR convention; independent oracles
(hand calculation, analytic limits, invariants, independent implementation, declared-criteria simulation); show at
least one check fails against a meaningful wrong implementation; verdict per sub-method CONFORMS_WITHIN_TESTED_SCOPE /
DECLARED_VARIANT / DEFECT / UNRESOLVED; separate software, statistical-calibration, real-data and investment claims.
A DEFECT gets a reproduction in the C-task and a repair in its own task. Tests are never edited to accept output.

Already verified at HEAD and **not** reopened: frontier (T-008→T-011), EPO (T-004→T-005), covariance/MP (T-009→T-016),
factors (T-010→T-017), Kalman (T-013→T-018), regression (T-014→T-019), Hawkes (T-002→T-003), pairs (T-012),
Avellaneda–Stoikov (T-026→T-027). Their disclosures, declared variants (OAS, EPO's AQR anchored construction, frontier
M5) and strict xfails keep their recorded labels.

Out of scope, recorded rather than done: options, fixed income, valuation, derivatives lab, momentum (not named in
the assignment; `FOLLOW_ON_NOT_DISPATCHED`); `verify.ps1` hardening (T-025 E-1…E-11, P1-3: governance, not engine);
`uv.lock` regeneration (D-4: needs owner authorisation); collector, news, OCR, product redesign; historical EGX data.

## Owner decisions

- 2026-11-03 "Local integration of accepted engine work is authorised by this assignment, subject to existing
  repository gates. Pushing is not authorised." — owner assignment (chat), Phase 2.
- 2026-11-03 "Historical EGX data acquisition is deferred … Verify mathematics and software using suitable synthetic
  data, independent examples and permitted reference datasets." — owner assignment (chat).
- 2026-11-01 "Missing historical EGX data must not block software or mathematical verification. Keep real-market and
  investment validation explicitly pending." — owner brief §2 (quoted in T-025).
- 2026-10-28 "yes do that" — approving paper-based independent verification of existing engines (vault
  `Paper-Based Method Verification`).

Open, not decided here (each remains disclosed in code and records): B-1 HAC calibration, B-2 headline selection,
B-3 embargo default, D-c pairs ticker-order symmetry (T-015), G-1 AI-analysis claim, the T-025 review-independence
judgement, and whether to fetch the three link-only primary sources (P019 Hill 1975, P024 Almgren–Chriss 2000, P025
Cont–Stoikov–Talreja 2010). Until fetched, paper conformance for those sub-methods is UNRESOLVED and verification
uses independent analytic oracles.

## Bookkeeping-only paths

This file. Every other change needs a stamp in its own task.

## Checks (stamps only, newest first)

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-02 23:21 | FAIL (1 failed = E-10, 60 passed) | `9ce5964` detached (T-012-check) | `python -m pytest tests/unit/test_quant_pairs_independent.py tests/unit/test_quant_pairs.py tests/unit/test_default_suite_isolation.py -p no:randomly -rfEsxX` | `outputs\tasks\T-012\runs\20261102T232123031Z_8835d8_9ce59643` |
| 2026-11-02 23:18 | PASS (68 passed) | `0a1f799` detached (T-027-check) | `python -m pytest tests/unit/test_quant_marketmaking_paper.py tests/unit/test_quant_marketmaking.py tests/unit/test_quant_study.py tests/unit/test_quant_study_t006.py -p no:randomly -rfEsxX` | `outputs\tasks\T-027\runs\20261102T231858453Z_ef9c5f_0a1f7990` |

## Observations

| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-11-03 01:05 Cairo | Branch census: T-009, T-010, T-013, T-014 tips are not ancestors of HEAD but their test files reached HEAD through T-016…T-019; T-012 was the only stranded engine verification; T-020 and T-025 carry records only. All ~50 registered worktrees clean. | Haiku scout (read only) | scratchpad `branch_inventory.md` (session-local) |

## Review

| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |

## Log (newest first)

- 2026-11-03 06:15 Cairo Claude Code (Opus): checkpoint after the usage-limit interruption. Integrated: T-033 (`d2d3bcc`). Running: T-030 amendment, T-031/T-032 Opus re-reviews, T-036 Opus review, T-034 verifier (resumed). Rule applied to every C-task: no passing test may pin output a strict xfail declares defective.

- 2026-11-03 01:55 Claude Code (Opus): T-029 and T-015 integrated with post-integration PASS; T-031/T-032 at REVIEW
  (Opus `egx-reviewer` for each, the verifiers were Sonnet); T-033, T-034 dispatched; LOW deferred from the T-029
  review: `pyproject.toml:53` `live_data` marker description should also name read-only files in the output store.
  Verifiers T-030…T-032 quoted owner decisions from the brief because this record was not yet integrated; it is
  readable on `task/T-028` and is integrated at the next bookkeeping merge.

- 2026-11-03 01:20 Claude Code (Opus): integrated T-027 (`0a1f799`, includes T-026) and T-012 (`9ce5964`) after
  checking each gate (main clean; reviewed commit = last code commit with a PASS stamp; no `/1` pins left); scope and
  order recorded above; worktrees T-028, T-029, T-015 created from `9ce5964`.

## Next action

Take each C-task review as it lands: integrate ACCEPTed verification work, open one repair task per engine family for its reproduced defects, then T-035 and the final acceptance run (F).
