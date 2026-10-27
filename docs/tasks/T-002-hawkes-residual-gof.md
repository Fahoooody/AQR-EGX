# T-002 — Independent verification of the delivered Hawkes residual-calibration repair

Status: ACCEPTED by the owner as verified within the stated bounds (2026-10-27 23:32 Cairo). Status: DONE. Four Low engine findings (F-1..F-4) were repaired in T-003. Integrated with T-003 into `claude/egx-quant-lab-build-xrej1s` at `e5e6d68` (2026-10-28); the post-integration check is in T-003's Checks. Not pushed. Delivery: `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-002\DELIVERY.md`.
Writer: Claude Code (desktop app, Code tab). Lead: Opus 5.5 (`claude-opus-5-5`), writes this file. Test author: Sonnet subagent, writes only `tests/unit/test_quant_hawkes_independent.py`. Never both at once. Engine code is read only.
Verifier: Claude Code (Opus 5.5 lead + Sonnet 5.5 verifier subagent); separate Sonnet 5.5 reviewer subagent, read only. None of them is the Qoder continuation. Qoder's own tests and its subagent review are not independent acceptance.
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-002   Branch: task/T-002   Base: the T-001 setup commit S built from capture 2 (full SHA recorded in T-001's Log)
Resources: test-home
Frontend checks: not needed (no frontend change in scope; any needed change becomes a separate repair task)

## What is under review (delivered, captured 2026-10-27 13:22–13:25 UTC)
| Path | Git blob (in B and S) | SHA-256 of the captured working file (CRLF) | Last write (UTC) | Source |
| --- | --- | --- | --- | --- |
| `src/egxlab/quant/hawkes.py` | `88aa3d9e57df713bc311f3e31f231769232b90d2` | `bc06ffd871cd091a03b9d49c620a49def58ade196e8fe853e9ba7181a33e82a9` | 2026-10-26 23:06 | Qoder `evidence/hashes_p4_close.txt` and capture 2 (identical) |
| `tests/unit/test_quant_hawkes.py` | `d74153eb79b40790bd4bb7c0a5cd9cee3b11b682` | `69ad6071c5d1b28db7bfe0c5f4deb9957dd0e2d910f0e2e2346ac89d2b4d00b4` | 2026-10-26 23:10 | capture 2 |
| `src/egxlab/quant/tails.py` (read only, P1-A conventions) | `24f6fcfdd39e078e01fe4212b863652b2a2ceecf` | `f6f0ec6dfda44220d55c5178f08b34522c073cf904a618a44e1eaec34f3b4d66` | — | capture 2 |
| pre-repair `hawkes.py` (for the regression check) | — | `57c9c6e99e80f9d850dc67cbc6ac6ae9810c008defc32e3791df4430461a73aa` | 2026-10-26 12:27 | Phase 0 tar `workflow_setup_t001_rev3_20261027/preservation/` |

Blob IDs were computed on 2026-10-27 with `git hash-object` (autocrlf=true) from the main checkout's captured files, which
CheckBaseline proves equal to their blobs in B. Re-verify at the start in the task worktree: `git rev-parse S:<path>`
must equal the blob column, and `git hash-object <path>` of the checked-out file too. If any differs, stop.

What Qoder reports it delivered (attributed, not accepted), from `FINDINGS_AND_FIXES.md` §Priority 2 and
`evidence/p2/hawkes_review.md`:
- `ks_pvalue` is null by default, with `ks_pvalue_kind` and a note, and the descriptive statistic always reported;
- calibration by parametric bootstrap with refit (`calibrate_residual_ks`, `resid_n_mc`, `RESID_GOF_VERSION =
  "hawkes-resid-gof/1"`), with withholding when too few draws are usable (`WITHHELD_INSUFFICIENT_DRAWS`);
- negative or non-finite event times are refused.

## Goal
Establish, independently of the implementer's tests and review, whether those three behaviours are correct and honestly
labelled. Do not change engine code.

## Scope
Editable:
- `tests/unit/test_quant_hawkes_independent.py` (new), written from the method, not from the implementer's tests or
  helpers;
- this task file.

Read only: `hawkes.py`, `test_quant_hawkes.py`, `tails.py` (the P1-A conventions), Qoder's delivery folder.

Out of scope: editing engine code (a defect becomes a separate repair task), other engines, choosing an implementation
pilot.

## Acceptance
All checks use the AGENTS.md form:
`powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\verify.ps1 -Task T-002 -CommandLine "python -m pytest tests/unit/test_quant_hawkes_independent.py"`

- [x] **Default output.** (`test_c1_*`) With `resid_n_mc = 0`, no p-value is presented as inferential: `ks_pvalue` is None, its
      kind names the reason, and the statistic is present.
- [x] **Null calibration.** (S0/S1/S2; within the bounds under Review: one parameter point, power stated) Simulate from known parameters, recording the seed, replications and Monte Carlo
      standard error. The calibrated p-value is approximately uniform under the null, by a stated test and
      tolerance. The naive same-data p-value is not, which confirms the original defect.
- [x] **Withheld path.** (`test_c2_withholding_threshold_edges`, `test_c3_*`) With too few usable draws: p-value None, kind `WITHHELD_INSUFFICIENT_DRAWS`, a reason given.
- [x] **Input refusal.** (`test_c4_*`; through the workbench only by injection: no route supplies raw times) Negative or non-finite event times are refused as a domain refusal (REFUSED, not FAILED)
      through the workbench path.
- [x] **Reproducibility.** The same seed gives the same result; different seeds stay within the stated Monte Carlo error.
- [x] **Existing tests.** `tests/unit/test_quant_hawkes.py` still passes.
- [x] **Old behaviour detected.** The independent test fails against the pre-repair `hawkes.py` (hash above), run in
      a scratch checkout through verify.ps1.
- [x] Findings recorded under Review against the hashes above. Nothing is fixed inside this task.

## Verification plan (recorded 2026-10-27 by the Opus lead, before any test was written)
Authority: the Acceptance list above. Source under test: S `c2a4087f` (blobs re-verified 2026-10-27, all three equal).

Repair claims, read from `hawkes.py` at blob `88aa3d9e`:
- C1 default (`run`, L428-437): `resid_n_mc = 0` gives `pvalue None`, `kind "DESCRIPTIVE_ONLY"`, a `why`, and `ks_statistic`.
- C2 calibration (`calibrate_residual_ks`, L191-243): plug-in parametric bootstrap. Each draw is simulated from the fitted
  `(mu, alpha, beta)` on the same `[0, T)` with origin 0, refit with the same `fit` and `n_starts`, and the KS statistic
  is recomputed. `p = (1 + #{T*_b >= T_obs}) / (1 + B_valid)`. Draws that are too short or refused are counted and
  excluded from `B_valid`.
- C3 withheld (L231-240): `B_valid < max(10, ceil(0.5 n_mc))` gives `pvalue None` and `kind "WITHHELD_INSUFFICIENT_DRAWS"`.
- C4 refusal (`fit`, L252-257): a non-finite or negative time raises `MethodRefused`, which `run_experiment` stores as
  REFUSED (workbench L353).

Conventions: univariate exponential kernel, `lambda(t) = mu + alpha sum_{t_i<t} e^{-beta(t-t_i)}`; empty history at 0;
`Lambda(t_i) = mu t_i + (alpha/beta) sum_{j<i} (1 - e^{-beta(t_i-t_j)})`; residual `u_i = 1 - exp(-(Lambda(t_i) - Lambda(t_{i-1})))`,
`Lambda(t_0) = 0` (time-rescaling theorem, Ogata 1988; Brown et al. 2002).

Independent references (none of them taken from `hawkes.py` or `test_quant_hawkes.py`):
- R1, compensator: a hand computation on 3 events, plus `scipy.integrate.quad` of the piecewise intensity.
- R2, KS distance: the order-statistic formula `D = max_i max(i/n - u_(i), u_(i) - (i-1)/n)`.
- R3, null streams: a test-local simulator built on the cluster (immigrant/offspring) representation (Hawkes & Oakes
  1974). This is a different algorithm from the engine's Ogata thinning, and with no immigrants before 0 it is exact
  for the empty-history convention.
- R4, p-value bookkeeping: inject known draw outcomes (monkeypatched simulator/fit inside the module) and compare with
  `(1 + #)/(1 + B_valid)`, the counters and the withholding threshold edges, computed by hand.

Deterministic checks (exact or 1e-9 relative): R1, R2, R4; C1 and C3 values; C4 through `fit`, and REFUSED (not
FAILED) through `run_experiment` with the panel event extractor patched to return bad times. No workbench input
route supplies raw event times, so this injection is labelled as such. The saved record is reloaded from `QuantHome`
and its `ks_pvalue`, kind, note and `fit.residual_gof` are compared with what `run` returned.

Statistical checks (seeded; the seeds, R and B are fixed in the test file and in this file before the first run):
- S0 control: KS p-values at the TRUE parameters over R streams from R3 are U(0,1). This validates R3 and the
  transform.
- S1 original defect: the naive same-data `kstest` p-value over the same streams is not U(0,1). It is too large: the
  rejection fraction at 0.10 is below the binomial lower limit.
- S2 repair: calibrated p-values (B draws each) are compared with the discrete uniform on `{1/(B+1), ..., 1}`. Test:
  a chi-square on equiprobable lattice bins, plus binomial checks of `P(p <= 0.1)` and `P(p <= 0.5)`.
- S3 reproducibility: the same seed gives an identical dict. Two seeds differ by at most 4 sigma of the Monte Carlo
  error `sqrt(2 p(1-p)/B)`.

Tolerances: each statistical assertion uses level 0.001. A false alarm is then rare with fixed seeds, and the naive
defect (Qoder measured 0/60 rejections at 5%, median p 0.80) is still detected with large margin. Primary result
p-value in [0.001, 0.01): run one pre-declared confirmatory seed set and report the result as such. Runtime bound:
the whole file under about 10 minutes on this host. R and B are chosen from a measured fit time, and the reduced
power is stated.

Verdict rules. Defect: a deterministic mismatch, S2 rejected at 0.001, a p-value presented when withheld or
uncalibrated, or REFUSED recorded as FAILED. Inconclusive: S0 fails (the reference is broken) or the confirmatory set
disagrees. Limitation, not a defect: plug-in bootstrap approximation, lattice p-values, power at the chosen R. The
regression check passes only if specific assertions fail against the pre-repair file in an isolated clone. A
collection error alone does not count.

## Outstanding programme work (recorded here so it is not lost; not part of T-002)
- **`epo` has no independent review.** Qoder's P2 review of `epo.py` is a self-review by the agent that repaired it
  (`evidence/p2/epo_review.md`; REMAINING_WORK §B2). The current `epo.py` hash is
  `14c6d1d5e7fc8485c214940f5f07db7279244a78e94d60e69f678f9ea4552659`.
- **The full repository suite has never been run** on this tree. Qoder ran only the quant selection: 556 passed,
  reported, not reproduced here (REMAINING_WORK §B1).

## Owner decisions
- 2026-10-27 13:30 Cairo: "Provisionally change T-002 to independent verification of Qoder's Hawkes calibration
  repair, subject to its final delivery." "Do not select a replacement implementation pilot yet."
- 2026-10-27 16:21 Cairo: "Update provisional T-002 to independent verification of the delivered Hawkes calibration
  repair." "Do not … treat Qoder's completion report as independent acceptance."
- 2026-10-27 23:32 Cairo: "I accept T-002 as verified within the stated bounds. Record my acceptance in the task file."
  Accepted state: commit `e7f2a17` (independent tests e4056589, hawkes bc06ffd8 unchanged), the bounds and findings in
  Review and `DELIVERY.md`. The acceptance does not open the F-1..F-4 repair task or authorise integration or a push.
- 2026-10-27 23:40 Cairo: "Open a Hawkes-only engine repair task for F-1 to F-4 (task file only, not started)."
  Opened as `docs/tasks/T-003-hawkes-gof-input-and-labels.md` (PROPOSED, no worktree).
- 2026-10-28 00:47 Cairo: "I name Claude Code (this session) as integrator for T-002 and T-003. Integrate task/T-003
  locally into claude/egx-quant-lab-build-xrej1s, run the post-integration check in a detached worktree, do not push."
  `task/T-003` contains every T-002 commit, so T-002 is integrated with it. The record of the integration is in the T-003
  task file.

## Bookkeeping-only paths
This file, and `docs/tasks/T-003-hawkes-gof-input-and-labels.md`: its creation only, per the 23:40 owner decision.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-10-27 20:22 | **PASS, 151 passed**, 1 warning (456 s); final regression selection | HEAD `e992061a`, 0 changed paths; hawkes bc06ffd8; independent tests e4056589; egxlab and ROOT from T-002 | both Hawkes files + test_quant_core, test_api_quant, test_quant_study, test_quant_verification | `runs\20261027T202226639Z_7d11a7_e992061a\stamp.json` |
| 2026-10-27 20:14 | INVALID_STATE_CHANGED (proves nothing; 151 passed) | HEAD e7e3ce8 | same selection | `runs\20261027T201419390Z_520f6e_e7e3ce83\stamp.json`. Cause: the lead edited this tracked file during the run. Correction: commit the bookkeeping (e992061), then rerun the selection on a clean tree (row above). |
| 2026-10-27 20:12 | FAIL (expected): 34 failed, 6 passed | pre-repair `hawkes.py` 57c9c6e9 in clone `outputs\tasks\T-002\prerepair_clone\repo` at S, detached; independent file e4056589 | `-ExpectBranch DETACHED -CommandLine "python -m pytest tests/unit/test_quant_hawkes_independent.py"` | `runs\20261027T201249064Z_0fb756_c2a4087f\stamp.json` |
| 2026-10-27 20:09 | PASS, 40 passed (208.7 s) | e933f90 + independent file e4056589 (= e7e3ce8 content); hawkes bc06ffd8; egxlab from T-002 `src` | `python -m pytest tests/unit/test_quant_hawkes_independent.py` | `runs\20261027T200902249Z_a376f3_e933f906\stamp.json` |
| 2026-10-27 20:08 | PASS, 4 passed | same; subset `-k` (wiring, calibrated, bookkeeping, s3) with `-s` | (subset) | `runs\20261027T200813198Z_aae598_e933f906\stamp.json` |
| 2026-10-27 19:58 | FAIL (expected): 33 failed, 6 passed | pre-repair clone as above; independent file 97003947 | as above | `runs\20261027T195808338Z_cc1ad2_c2a4087f\stamp.json` |
| 2026-10-27 19:49 | PASS, 150 passed, 1 warning | S + independent file 97003947 | selection: both Hawkes files + test_quant_core, test_api_quant, test_quant_study, test_quant_verification | `runs\20261027T194937754Z_895a45_c2a4087f\stamp.json` |
| 2026-10-27 19:48 | PASS, 29 passed | S | `python -m pytest tests/unit/test_quant_hawkes.py` | `runs\20261027T194844651Z_fb4352_c2a4087f\stamp.json` |
| 2026-10-27 19:44 | PASS, 39 passed (221.8 s) | S + independent file 97003947 | `python -m pytest tests/unit/test_quant_hawkes_independent.py` | `runs\20261027T194447092Z_10eca2_c2a4087f\stamp.json` |
| 2026-10-27 19:35-19:44 | PASS (probes, subset) | S | timing, statistics and misc probes; deterministic subset | `runs\…193557037Z_5667e9`, `…193921417Z_1968a2`, `…193952117Z_f61439`, `…194431038Z_bd9360` |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-10-27 13:22 UTC | Tree equals Qoder's `hashes_p4_close.txt` for all 77 listed files; `hawkes.py` = `bc06ffd8…` | Claude (read-only) | `outputs\workflow_setup_t001_capture2_20261027\evidence\qoder_p4_close_vs_current.tsv` |

## Review
| Reviewed hashes / commit | Verifier (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| e933f90 (hawkes bc06ffd8, independent tests 97003947) | Claude Code / separate Sonnet reviewer subagent (`egx-code-reviewer`), read only; `verification\REVIEW_1.md` | #1 unsorted input to `residual_ks`/`calibrate_residual_ks` (Low, engine); #2 n_mc 1-9 always withheld with a false "only k of k" reason (Low, engine); #3 docstring L210-212 contradicts the `1+valid` denominator (Low, engine); #4 the calibrated kind lacks the plug-in caveat (Low, engine); #5 the calibrated `run` test accepts either kind and does not reload the artifact (test); #6 refit input and `run` wiring unchecked (test); #7 R/B/seeds not in this file before the first run (report); #8-#10 and doubts (a)-(d) are limitations | #1-#4 become F-1..F-4, repair handoff, not fixed here. #5 and #6 fixed in e7e3ce8 and rerun. #7 is a pre-registration deviation: R=500 (S0/S1), R=240, B=19, n_starts=2 and the seeds `default_rng([20261027, i])` and `777000+i` were fixed in the test-file docstring before the first full run (stamp 10eca2), not here. #8-#10 and (a)-(d) are limitations; the verdict is narrowed to "no gross miscalibration at one parameter point". |
| e7e3ce8 (independent tests e4056589) | same reviewer, targeted re-review; `verification\REVIEW_2.md` | #5 and #6 closed; no new defect. Low notes: alpha not checked in the wiring test; seed design and RNG stream pinned; no new value-level pre-repair evidence; weak S3 power | accepted as notes, not changed |

## Log (newest first)
- 2026-10-27 23:40 Cairo, Claude Code (Opus 5.5 lead): opened T-003 for F-1..F-4 as a task file only. Bookkeeping only.
- 2026-10-27 23:32 Cairo, Claude Code (Opus 5.5 lead): recorded the owner's acceptance (Owner decisions). Bookkeeping only.
- 2026-10-27 Claude Code (Opus 5.5 lead): verified within stated bounds.
  - Haiku subagents: evidence inventory and references (`verification\T002_scout_inventory.md`, `T002_references.md`).
  - Sonnet verifier: tests e933f90 -> e7e3ce8; notes `verification\VERIFIER_NOTES.md`.
  - Separate Sonnet reviewer: REVIEW_1 and REVIEW_2.
  - Engine untouched (bc06ffd8 throughout); main checkout `git status` empty before and after. Delivery: `DELIVERY.md`.
  - Not run: the full repository suite.
- 2026-10-27 Claude Code: started.
  - Worktree clean on `task/T-002` at S c2a4087f; blobs and SHA-256 of all three paths equal the table; no other writer.
  - Pre-repair source located (rev3 preservation tar member, SHA-256 verified).

## Next action
Owner: decide when to integrate `task/T-002` (the independent tests, this file and the T-003 task file) into the main
checkout's branch. F-1..F-4 are tracked in T-003. Separate and outstanding: the full repository
suite run and the independent `epo` review.
