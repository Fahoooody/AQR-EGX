# T-008 — Independent verification of the frontier engine and the shared out-of-sample accounting

Status: DONE (2026-10-28): verification complete and independently reviewed (final check of `0d1544d`: ACCEPT).
Verdict per submethod: `outputs\tasks\T-008\conformance\CONFORMANCE_RECORDS.md`. Findings: F-H1 Medium (OOS figures
exclude the entry cost), F-H7 Medium labelling (HRP UNRESOLVED; P018 not in the library), F-M5 Low (OAS is
scikit-learn's simplified form, not P015 eq. 23), F-X1/vol slack, F-H6, F-X2, H2, H3/M11 Low. No High finding.
Repair task prepared as a file only: `docs/tasks/T-011-frontier-accounting-and-disclosure-repair.md` (PROPOSED).
Not pushed, not integrated.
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

- 2026-10-28 (owner, chat): "Read C:\Users\mofah\Documents\ChatGPT\AQR\outputs\paper_based_engine_verification_20261028\WORKER_HANDOFF.md
  and incorporate its paper-conformance requirements into the existing verification tasks. Preserve completed
  evidence, current task ownership and any stopping instruction. Do not change mathematics merely to pass tests;
  distinguish published methods from custom variants." The handoff's T-008 item: P018 (HRP) is link-only; close the
  gap or leave HRP conformance UNRESOLVED; never call the simplified hierarchical construction an exact reproduction
  without proof. No pause instruction is in force; none is assumed lifted.

## Paper-conformance requirements (amendment, 2026-10-28)
- [x] Source pins with title/authors/version/hash/page and equation references:
      `outputs\tasks\T-008\conformance\SOURCE_PINS.md` (shared with T-009). P018 and P011 are GAPS (link-only;
      downloading needs the owner's approval).
- [x] Frozen specification per submethod, implementation choices separate: `outputs\tasks\T-008\conformance\METHOD_SPEC.md`
      (M1–M11), frozen before the paper-layer tests.
- [x] Method conformance records with bounded verdicts (CONFORMS_WITHIN_TESTED_SCOPE / DECLARED_VARIANT / DEFECT /
      UNRESOLVED): `outputs\tasks\T-008\conformance\CONFORMANCE_RECORDS.md`, after the re-review.
- [x] The reviewer checks the specification → test → result chain.

## Acceptance
- [x] Pre-registration of claims, references, hypotheses, expected answers and tolerances before tests:
      `outputs\tasks\T-008\PREREGISTRATION.md`.
- [x] External-reference notes: `outputs\tasks\T-008\research\FRONTIER_SOURCES.md`.
- [x] Independent tests run through verify.ps1; each confirmed defect pinned by a strict xfail
      (`raises=AssertionError`) against the correct behaviour, plus a pin of current output.
- [x] Existing frontier/EPO/covariance/study/API selection passes on the unchanged engine:
      `powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\verify.ps1 -Task T-008 -CommandLine "python -m pytest tests/unit/test_quant_frontier_independent.py tests/unit/test_quant_frontier.py tests/unit/test_quant_epo.py tests/unit/test_quant_epo_independent.py tests/unit/test_quant_epo_t005.py tests/unit/test_quant_covariance.py tests/unit/test_quant_study.py tests/unit/test_quant_study_t006.py tests/unit/test_api_quant.py -rxX"`
- [x] A separate read-only review of the tested commit, recorded under Review; blocking/high findings resolved.
- [x] Assessment, findings, verdict and next action under `outputs\tasks\T-008\`; repair task (if any) as a file only.

## Bookkeeping-only paths
This file. Every other change needs a new stamp.

## Checks (stamps only, newest first; under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-008\runs\`)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-10-28 07:57 | **PASS, 225 passed, 10 xfailed (8 T-008 + A1/A2), 3 warnings; final, clean** | HEAD `0d1544d`, 0 changed paths | nine-file Acceptance selection, `-rxX` | `runs61028T075728809Z_a7b71c_0d1544de` |
| 2026-10-28 07:52–07:53 | rev 3: PASS file 65 passed/8 xfailed (`870744`), Acceptance 225/10 (`1bc94b`) | a15f637 + dirty test file | | |
| 2026-10-28 07:43 | **PASS, 221 passed, 10 xfailed; clean** | HEAD `a15f637` | Acceptance | `runs61028T074321990Z_7f632f_a15f6370` |
| 2026-10-28 07:31–07:40 | revs 1–2: FAIL `ec12b2` (verifier's own H1 pin, fixed), PASS `00075c`, `29f5df`, `3dd890`, `6ce255` | 0ef3d7f + dirty | file / Acceptance | VERIFIER_LOG.md |
| 2026-10-28 07:05 | **PASS, 206 passed, 6 xfailed (4 T-008 + A1/A2), 3 warnings; clean** | HEAD `5152120`, 0 changed paths | nine-file Acceptance selection, `-rxX` | `runs\20261028T070540409Z_b744cb_51521203` |
| 2026-10-28 07:04 | PASS, 46 passed, 4 xfailed | 451a1cc + untracked test file (= `5152120` content after a docstring edit) | test file alone | `runs\20261028T070401771Z_ec4a3f_451a1cc5` |
| 2026-10-28 07:01 | PASS, 206 passed, 6 xfailed | same, dirty | Acceptance selection | `runs\20261028T070103009Z_67add6_451a1cc5` |
| 2026-10-28 06:4x–06:59 | FAIL ×4 (verifier's own reference errors, corrected), 1 command-quoting error (proves nothing) | dirty | test file alone | stamps `f39a02`, `fcf907`, `fa28b8`, `90cf69`, `5ba289`; listed in `verification\VERIFIER_LOG.md` |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| 5152120 | Claude Code / separate Sonnet subagent (`egx-code-reviewer`), read only; `outputs\tasks\T-008\verification\REVIEW_1.md`, probes `review_probes\` | **ACCEPT WITH CHANGES**, no Blocking/High. Independence: no circularity. Agrees with H1–H6, H8, F-X2 and severities. M1: F-X1 is disclosure, and its xfail would reject a disclosed repair; symmetric vol-target slack untested. M2: H7 weights differ (≤ 0.0876) so by the pre-registration it is a finding, and the SPEC is silent. Tolerance comment cause wrong (not a flat face). 50 mutants: 36 killed, 2 equivalent, 12 survived (9 genuine gaps: HRP linkage method, zero-weight fee path ×2, range with turnover, summary rebalance cost, selected-weights wiring, estimate vol, plus HRP guard/20-session guard probably covered elsewhere) | Lead rulings: F-X1 → Low disclosure, xfail restated to accept refusal/exact/disclosure, vol slack added; H7 → F-H7 Medium conformance/labelling, pin only (paper unverified), owner decides relabel vs d̃; survivor tests and comment fix requested from the verifier (revision 1) |
| a15f637 | same reviewer, targeted re-review + paper chain (rendered P013, P015, P016, P062 itself) | **ACCEPT WITH CHANGES**, all Low: m44/m49 survive; record two 1e-5 tolerances; tighten the F-X1 disclosure rule. Confirms M4 = P013 eq. (14), F-M5 attribution (sklearn's docstring says it differs from eq. 23; reviewer rates Low), M6 E-V rule, M11 η(q) | All fixed in revision 3 (`0d1544d`); F-M5 rated Low |
| 0d1544d | same reviewer, final check | **ACCEPT.** Test-file-only diff, nothing loosened, m44/m49 killed, tolerances back to 1e-6 (measured 2.4e-9) | Closed. Escalations to the owner: D-a (OAS label/adopt), D-b (HRP label / obtain P018), SPEC IID note |

## Later queue (owner-confirmed order; each gets its own task when T-008 closes)
1. covariance (MP cleaning, LW); 2. factors; 3. pairs; 4. kalman and regression.

## Log (newest first)
- 2026-10-28 08:05 UTC lead: final check ACCEPT; T-008 DONE. Conformance records written; T-011 repair proposed as a
  file only. Models: Haiku scout (sources, extraction), Sonnet verifier (general-purpose subagent), Sonnet reviewer
  (`egx-code-reviewer`), Opus 5.5 lead at medium.
- 2026-10-28 07:45 UTC lead: verifier revisions 1 (review changes) and 2 (paper layer) received; stamps
  `ec12b2` (FAIL, verifier's own H1 pin, fixed), `00075c`/`29f5df` (PASS, rev 1), `3dd890` (PASS, file: 61 passed,
  8 xfailed), `6ce255` (PASS, Acceptance: 221 passed, 10 xfailed), all on 0ef3d7f + dirty test file. Paper layer
  (renders checked by the verifier; hashes equal the pins): M4 Ledoit-Wolf = P013 eq. (14) on de-meaned rows to
  7e-16; **M5 OAS differs from P015 eq. (23)** by 1.5–2.2 % per entry (intensity 0.0963 vs 0.1102 …), the engine
  equals the simplified form without the 2/p terms (scikit-learn's) — new finding F-M5, strict xfail + pin; M6 the
  F-X1 behaviour is Markowitz's E-V rule ("for given E or more"), disclosure gap only; M11 √252 Sharpe is P062's IID
  rule (AR(1) ρ = 0.2 overstates by ≈ 22 %), disclosure pin. HRP stays UNRESOLVED (P018 unread).
- 2026-10-28 07:10 UTC lead: verifier tests committed as `5152120` (Sonnet verifier, general-purpose subagent,
  model sonnet); clean Acceptance PASS. Verifier's conclusions (to be reviewed): H1 CONFIRMED (OOS figures exclude the
  entry cost), H2 disclosed limitation with understated disclosure, H3 Low convention (OOS Sharpe has no rf), H4
  REFUTED, H5 approximation (8.7e-6 of wealth in the case measured), H6 CONFIRMED (volatility-target floor quoted
  without bounds), H7 conformance limitation (condensed linkage, not the d̃ reproduction; paper text not read), H8
  REFUTED; extra F-X1 (target below min-variance return answered with min variance, OPTIMAL) and F-X2 (max Sharpe
  with rf just below the best μ reported INFEASIBLE). LW/OAS = sklearn × 252 to 4.4e-16. Independent review requested
  (`egx-code-reviewer`, Sonnet). Lead note for the review: F-X1 may be a disclosure issue rather than a defect.
- 2026-10-28 lead: reference notes transcribed from the Haiku scout (`research\FRONTIER_SOURCES.md`).
- 2026-10-28 lead: worktree created from `758c878`; pre-registration written (claims C1–C10, hypotheses H1–H8).

## Next action
Owner: decide D-a (F-M5) and D-b (F-H7) and whether to start T-011 (`docs/tasks/T-011-frontier-accounting-and-disclosure-repair.md`).
