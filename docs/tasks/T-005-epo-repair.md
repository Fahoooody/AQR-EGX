# T-005 — EPO repair: sign and leverage of the budget normalisation, anchored-form labelling (T-004 findings)

Status: PROPOSED (prepared by T-004 as a file only; not started; needs the owner's go-ahead and the decisions below)
Writer: none
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-005   Branch: task/T-005   Base: the integration commit current when it starts
Resources: test-home
Frontend checks: not needed (summary values reach the UI as data only)

## Goal
Repair `src/egxlab/quant/epo.py` so it never reports OPTIMAL weights that imply non-positive or unbounded risk aversion,
and make the anchored form's label match what it computes. Keep every behaviour T-004 verified unchanged.

## Findings to repair (T-004: `docs/tasks/T-004-epo-independent-review.md`, `outputs\tasks\T-004\ASSESSMENT.md`)
- **F-1 (High)** simple form, `w = tilt / s` with `s = 1'Sigma_s^-1 mu_s < 0` (`epo.py` L340): the normalised tangency is the
  budget-constrained mean-variance solution with risk aversion `g = s`, so `s < 0` is a utility minimum that tilts
  against the signal. Reproduction: `mu=[.05,-.10], Sigma=.04 I` -> `[-1, 2]`, long-only `[0, 1]`, OPTIMAL.
- **F-2 (High)** anchored form, `gamma = s / budget < 0` (L336-338). Reproduction: same inputs, EW anchor,
  `anchor_cash=.5` -> gamma -2.5, `[-0.25, 1.25]`, long-only `[0, 1]`.
- **F-6 (Medium)** near-zero positive `s`: `[1e9, -1e9]` at `s = 1.25e-9`, OPTIMAL (long_only=False).
- **F-3 (Medium, labelling)** the anchored form does not have the reference endpoints (w=0 -> MVO; w=1 -> anchor), yet the
  SPEC and docstring call it the paper's anchored form.
- **F-5, F-7, F-8 (Low)** wording ("RAW" in `_in_sample`, phi attribution); `anchor_portfolio` evaluated for the simple
  form (inverse-vol + zero variance -> REFUSED instead of UNDEFINED, L270); `DEGENERATE_TOL` absolute below 1 (L322).

## Proposed repair (minimal; each item needs its regression test)
1. F-1/F-2/F-6: after the tilt is formed, if `s <= SIGN_TOL * tilt_l1` (relative, positive threshold) return no weights,
   status DEGENERATE, reason: "1'Sigma_s^-1 mu_s = … <= 0 (relative …): normalising the mean-variance tilt to a budget
   implies non-positive risk aversion, so it would tilt against the signal; the shrunk GMV portfolio's expected return
   is not positive in the training window". Choose SIGN_TOL so the implied gross exposure `tilt_l1 / s` is bounded;
   owner decision D-1 sets the bound (proposal: gross exposure `sum|w| <= 10` in the unconstrained form, refuse above).
   Same rule in the anchored branch (gamma must be > 0). No column `epo`, no `oos_*`, comparison set still produced.
2. F-3: owner decision D-2 — (a) relabel: title/summary/docstring L26 say "anchor plus budget-normalised tilt (an AQR-lab
   construction, not the PBL anchored EPO)"; or (b) implement the reference anchored form after the paper text is read
   (`x = Sigma_w^-1[(1-w) gamma s + w V a]`, endogenous gamma > 0), which changes results and the engine VERSION.
   T-004 recommends (a) now and (b) only after the paper is obtained.
3. F-7: compute `w_anchor` only when `anchored`; F-8: `abs(s) <= DEGENERATE_TOL * tilt_l1`; F-5: wording.
4. Bump `VERSION` to `epo/3` (results change for s <= 0 inputs).

Out of scope: F-4 (the upstream window leak is in `study.py`; separate task, owner decision D-3), phi's inertness
(documented), any other engine.

## Acceptance
- [ ] T-004's strict xfails for S1, S2 (direct and default `run`), S3, S4 and F-6 now XPASS; flip them to plain tests
      in `tests/unit/test_quant_epo_independent.py` (the only allowed edit there), and delete the matching
      `*_engine_pins_*` tests. Every other independent test passes unchanged.
- [ ] A1/A2 xfails: unchanged under D-2(a) (they remain xfail, reason updated to "relabelled, not the reference");
      flipped under D-2(b).
- [ ] `powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\verify.ps1 -Task T-005 -CommandLine "python -m pytest tests/unit/test_quant_epo.py tests/unit/test_quant_epo_independent.py tests/unit/test_quant_covariance.py tests/unit/test_quant_frontier.py tests/unit/test_quant_study.py tests/unit/test_api_quant.py -rxX"` PASS on the final commit.
- [ ] Separate read-only review of the final code-changing commit by a different model.

## Owner decisions needed
- D-1: the leverage/sign bound (proposal above).
- D-2: relabel (a) or reimplement (b) the anchored form.
- D-3: whether to open the F-4 study-window task.

## Next action
Owner: answer D-1 and D-2, then assign a writer and create the worktree from the current integration commit.
