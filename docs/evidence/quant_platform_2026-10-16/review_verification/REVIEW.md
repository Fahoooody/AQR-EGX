# egx-reviewer: uncommitted `tests/unit/test_quant_verification.py` (41 cases), reviewed at HEAD 0d05878

Reviewer: egx-reviewer (Opus), read-only. `git archive HEAD` (src, tests, third_party, config, fixtures,
pyproject.toml) was extracted into `review_verification/tree` (probes) and `review_verification/tree_mut` (mutation),
and the untracked test file was copied into both. Every run used `PYTHONPATH=<copy>/src` and printed `egxlab.__file__`
(the copy). There were no repo, git, data, home, collector or network writes. The full suite was not run.

- Baseline: 41 passed on `tree` (70.3 s, `probes/out_baseline.txt`) and on `tree_mut` (83.1 s, `probes/out_mutation.txt`).
- Probes: `probes/probe_mc.py` (`out_mc.txt`), `probes/probe_corr.py` (`out_corr.txt`), `probes/probe_frontier.py`
  (`out_frontier.txt`), `probes/mutate.py` (`out_mutation.txt`, `out_mutation_w4_gap_only.txt`, `mutation_results*.json`).
  `tree_mut/src` was confirmed byte-identical to `tree/src` after the mutation runs.
- No engine file is changed: `git status` shows only the new untracked test under `src`/`tests`.

## Findings

### V-1 LOW, CONFIRMED: the tamper tests do not show that the other experiment was checked
`tests/unit/test_quant_verification.py:623-625`. The comment on line 625 says "the other one was checked, and OK".
- `artifacts_checked` is `sum(len(r.artifacts) for r in recs)` (`src/egxlab/cli.py:551`), a count taken from the
  records, not from the checks that ran. The report has no per-experiment OK.
- Mutant R5 makes `quant verify` stop at the first damaged experiment (`if bad: break` in `cli.py:545`). All 8 verify
  tests still pass. A verify that skips every experiment after the first damaged one would therefore go unnoticed.
- Smallest fix (test only): add one case that damages one artifact in EACH experiment, and assert that both
  `(experiment_id, artifact)` pairs are reported. Then fix the line 625 comment.

### V-2 LOW, CONFIRMED: the cross-correlation tolerance (0.05) is 15-40x the observed error
`test_quant_verification.py:499` and `:524`.
- The observed max |sim - sample| is 0.0012 (block), 0.0013 (normal) and 0.0034 (t) (`out_corr.txt`).
- A generator that shrank the correlation 7% toward the identity (off-diagonal 0.70 -> 0.65) would still pass.
- Smallest fix: `abs <= 0.01`. That is still at least 3x the worst observed error, and the 0.05 is the spec's number.

### V-3 LOW, CONFIRMED: the liquidity test separates median from mean but not from min, and not the window's end
`test_quant_verification.py:141-152, 165-187`.
- Mutant R2 (`median` -> `min` in `src/egxlab/execution/definition.py:143`) survives. In every 5-session window the
  minimum is also exactly EGP 3,000,000.
- Worker note 3 says the window INCLUDES the decision session. No assertion pins this: X's median is 3,000,000 in
  every window, so a window shifted by one session gives the same answer.
- Smallest fix (test only): use the volume pattern with period 4 `[10x, 1x, 1x, 0.5x]` instead of `[10x, 1x, 1x, 1x]`.
  Every `X_CENTS` price divides 1.5e8, so 0.5x stays exact. Any 5 consecutive sessions still have median exactly
  3,000,000, while the min is 1,500,000, so a min filter would exclude X at the equal threshold. To pin the window's
  end, make the decision session itself the only low-value day of one window.

### V-4 LOW, CONFIRMED (engine reporting, outside this milestone): frontier summary return/vol figures are the risky sleeve's
`src/egxlab/quant/frontier.py:283-287`. The test codifies this convention at `test_quant_verification.py:109-115`.
- With `cash_weight` 0.3 and rf 0.05, the summary reports `expected_return_ann` 0.3533, `volatility_ann` 0.2087 and
  `max_weight_used` 0.50. The held portfolio (35% max weight, 30% cash at rf) has 0.2623 and 0.1461
  (`out_frontier.txt`).
- `sharpe_ann` is invariant (1.4531 both ways), so the Sharpe check is right. A reader of the summary still sees a
  return and a volatility the portfolio does not have, and nothing labels them as sleeve figures. The bounds are
  documented as risky-sleeve (`:51-52`). The summary figures are not.
- Smallest fix (a later engine change, version bump): rename the keys `risky_sleeve_*` or add whole-portfolio figures.
  This is not part of a test-only milestone.

### V-5 LOW (wording), CONFIRMED: pairs `max_hold` holds max_hold + 1 sessions between fills
`src/egxlab/quant/pairs.py:247` (`i - since >= max_hold`, `since` = the entry fill session), docstring `:14`, ParamSpec
`:58` ("maximum holding sessions"). Test name `test_pairs_max_hold_closes_after_exactly_max_hold_sessions` (`:403`).
- The signal is raised once max_hold sessions have passed since the fill. Like every other signal, it fills at the
  next close. That rule is consistent, so this is a wording defect, not a logic defect.
- The stated "maximum" is still exceeded by one session, plus up to `max_wait` failed-fill retries. The test name
  repeats the inaccuracy, although its body asserts H + 1.
- Smallest fix: wording only. Say "the exit signal is raised once max_hold sessions have passed since the entry fill
  and fills at the next session", and rename the test. Do not change the condition: that would change recorded
  results.

### V-6 LOW (wording), CONFIRMED: the pairs exit is a one-sided crossing; the docstring and ParamSpec say |z| <= exit_z
`pairs.py:245` against `:13` ("comes back inside exit_z") and `:56` ("exit when |z| <= exit_z").
- Mutant R7 replaces the code with the documented two-sided rule. `test_pairs_exit_when_z_crosses_to_the_other_side_of_the_band`
  fails, so the test pins the code rule.
- The code rule is the sound one. Under the documented rule, a short-spread position whose z jumps from +2.5 to -3
  would stay open with its gain unrealised, and a later |z| >= stop_z would "stop" a winning trade.
- Smallest fix: change the wording at `:13` and `:56`, for example "exit when z crosses back to exit_z (z <= exit_z
  after a rich entry, z >= -exit_z after a cheap one)". A related detail: a single jump from +2.5 to beyond -stop_z is
  labelled "stop" (the stop is checked first, at `:243`), although the trade won. This affects only the label.

### V-7 LOW, a documented limitation (not this milestone): `quant verify` never checks `payload_hash`
`cli.py:543-555`, `quant/experiments.py:141-149`, `db/store.py:177`.
- The worker's reading is correct: the stored sha256 is trusted, so editing an artifact AND its stored sha256 is not
  reported. That edit requires dropping the `docs_no_update` trigger.
- Checking `payload_hash` against the payload, as `research/memory.verify` does (`research/memory.py:391-397`), would
  catch that specific edit while `payload_hash` stays stale. It is cheap and consistent with the memory register.
- It is still not tamper-evidence. Someone able to drop the trigger can rewrite `payload_hash` too. Only a chain plus
  an external anchor (as in `ledger/writer.py`) closes that. The register holds hypothetical research results that
  never reach the ledger.
- Severity: LOW. Record it as a limitation in the verify help or `docs/READINESS.md`. Optionally add the payload_hash
  comparison in a later engine change. The test milestone should not assert the gap.

### V-8 INFO: the end-to-end Sharpe check is a consistency check, not an independent estimate
`test_quant_verification.py:110-115`. The formula is recomputed independently, but mu and cov come from the engine's
own artifacts. The test cannot detect a wrong `estimate`. This meets the spec (1c). It falls short of "recomputed
independently" if that is read as covering the estimates too.

### V-9 INFO: the Monte Carlo lag-1 expectation and its tolerance hold
`test_quant_verification.py:500-514`.
- Derivation: each step continues the block with probability 1 - 1/L, giving consecutive source rows whose
  covariance is the sample's lag-1 autocovariance, and joins with probability 1/L, giving an independent uniform draw
  with conditional covariance 0. The pooled variance equals the sample's, so E[acf1] = phi_hat (1 - 1/L). Forced
  joins at a run end are O(1/n), which is negligible.
- Measured over 20 seeds (`out_mc.txt`): mean deviation -0.0003 (L=10), -0.0003 (L=1), -0.0010 (L=3) and +0.00005
  (L=30). The sd is 0.0013-0.0020 against the test tolerance of 0.0143 (about 7-11 sd). The assumed se
  `1.5/sqrt(n)` is conservative by about 1.6x.
- The acf check alone cannot tell fixed blocks (0.909 phi) from geometric ones (0.9 phi). The joins check
  (`1 + 99/L`, 2%) does: R4 was killed by it.
- Parametric acf: sd 0.0014-0.0015, max |acf| 0.0031, against a tolerance of 0.0095.

## Worker's docstring observations
1. The max_hold fill comes max_hold + 1 sessions after the entry fill: a wording defect (V-5), not a logic defect.
2. The one-sided exit against "|z| <= exit_z": a wording defect (V-6). The code is the better rule and the test pins it.

## Claims

| Claim | Verdict | Basis |
|---|---|---|
| V1 independence, no circular or unfailable test | PARTLY | No test is circular: pairs, grid, closed form, liquidity, MC and gap all use hand or constructed expectations. 1c is consistency against the engine's own estimates (V-8). The 0.05 correlation tolerance is very loose (V-2) but still fails on a broken generator. Every other tolerance was shown discriminating by a kill. |
| V2 max Sharpe references and constraints | CONFIRMED | Closed form `inv(cov)(mu-rf)/sum` is correct, and the interior check is asserted. The 0.002 grid with bounds is correct. The engine uses PyPortfolioOpt, not the closed form, so it is independent. Bounds, sum and cash are checked. The e2e Sharpe has the V-8 caveat, and its sleeve-figure convention is V-4. |
| V3 momentum boundary, causality, dominance | PARTLY | `>=` at the median is real (W2 killed) and median vs mean is real (W3 killed). Median vs min is not separated (R2 survives, V-3). The perturbation is not vacuous: whole-sample scoring (W5) and a ONE-session leak of the purged cutoff observation (R1) are both killed by the train_sharpe / selection equality, and the last assertion proves fold k+1 sees the change. Dominance is tested in both orientations (base or grid best). |
| V4 pairs thresholds, fills, costs, borrow | CONFIRMED | Entry ==/just below, stop ==/just below/beyond, exit ==/just outside (both directions) and crossing; next-session fill prices; hedge quantities. Costs are EGP 2 + 15 bps per order by hand. Borrow uses calendar days on the previous close (R6 per-session borrow killed). W1 killed. |
| V5 MC expectation, tolerances, i.i.d., gap | CONFIRMED | Derivation and tolerance in V-9. W4 (block past its run end) is killed by the gap test alone (`out_mutation_w4_gap_only.txt`). R3 (scenarios ignore `valid_blocks`) is killed by the gap test. |
| V6 quant verify reporting; coordinated-edit note | PARTLY | Exit 0 clean and 2 on flip, append, delete and edited stored hash, with the right (experiment, artifact). "The other is reported OK" is not established (V-1, R5 survives). The coordinated-edit judgement is V-7: LOW, a documented limitation, not this milestone. |
| V7 baseline-first mutation | CONFIRMED | Baseline 41/41 on both copies. 5 worker mutants re-run: 5 killed. 7 own: 5 killed, 2 survived (R2 -> V-3, R5 -> V-1). |

## Mutation table (baseline 41 passed on `tree_mut` first; each mutant patched one file, targeted `-k`, then restored)

| Mutant | File | Result | Killing test |
|---|---|---|---|
| W1 pairs entry `>=` -> `>` | quant/pairs.py:241 | KILLED | test_pairs_entry_at_exactly_entry_z... |
| W2 liquidity `>=` -> `>` | execution/definition.py:166 | KILLED | test_liquidity_screen... |
| W3 liquidity median -> mean | execution/definition.py:143 | KILLED | test_liquidity_screen... |
| W4 MC block past its run end | quant/montecarlo.py:93 | KILLED | historical_block[10.0]; gap test alone also kills it |
| W5 walk-forward scored on the whole sample | research/runner.py:619 | KILLED | test_walk_forward_folds... |
| R1 one-session leak (purged cutoff obs scored) | research/runner.py:619 | KILLED | test_walk_forward_folds... (perturbation part; fold specs unchanged) |
| R2 liquidity median -> min | execution/definition.py:143 | SURVIVED | (V-3) |
| R3 scenarios ignore `valid_blocks` | quant/montecarlo.py:109 | KILLED | test_historical_blocks_never_straddle... |
| R4 fixed-length blocks | quant/montecarlo.py:93 | KILLED | historical_block[10.0] (joins_per_path) |
| R5 verify stops at the first damaged experiment | cli.py:545 | SURVIVED | (V-1) |
| R6 borrow per session, not calendar days | quant/pairs.py:192 | KILLED | test_pairs_costs_borrow...[1] |
| R7 exit two-sided `abs(z) <= exit_z` | quant/pairs.py:245 | KILLED | test_pairs_exit_when_z_crosses... |

Tool calls by this reviewer: 30.

## Lead disposition (2026-10-17, the session that ran the review; not part of the independent report)

Tests written by `egx-implementer` (requested model sonnet) from the lead's spec (notes folder
`verification_milestone_spec.md`); review by `egx-reviewer` (requested model opus). No engine code changed.

| ID | Disposition |
|---|---|
| V-1 LOW | FIXED (test only): `test_verify_reports_damage_in_every_experiment_not_only_the_first` damages one artifact in each experiment and requires both reported; the count comment corrected. |
| V-2 LOW | FIXED (test only): cross-correlation tolerance 0.05 -> 0.01 (observed error 0.0012-0.0034). |
| V-3 LOW | FIXED (test only): volume pattern 10x, 1x, 1x, 0.5x keeps the window median exactly at the threshold while the min is half of it; `test_liquidity_window_ends_on_the_decision_session` asserts the window includes the decision session. |
| V-4 LOW | REPORTED (engine, later change): frontier summary `expected_return_ann`, `volatility_ann`, `max_weight_used` describe the risky sleeve, not the whole portfolio with cash; Sharpe unaffected. Renaming the keys changes the engine hash and experiment ids, so it waits for an engine change with a version bump. |
| V-5 LOW | Test renamed (`..._signal_after_max_hold_sessions_fills_one_session_later`); the pairs docstring/help wording ("after max_hold sessions") is REPORTED for the same engine-hash reason. Behaviour is the usual signal-at-close, fill-next-session rule. |
| V-6 LOW | REPORTED (wording): the exit is a one-sided crossing in code, which is the sound rule; the docstring/help say `|z| <= exit_z`. |
| V-7 LOW | REPORTED (limitation): `quant verify` checks artifact files against their stored sha256 but not the record's `payload_hash`; a consistent rewrite of artifact and record by someone with write access to the register is not detected. It detects damage, not deliberate tampering. |
| V-8, V-9 INFO | Noted: the end-to-end Sharpe check is a consistency check; the phi(1 - 1/L) derivation is confirmed. |

Lead verification on a scratch copy: baseline `test_quant_verification.py` 43 passed; mutant R2 (liquidity median -> min)
killed (1 failed); mutant R5 (verify stops at the first damaged experiment) killed (1 failed). Focused check on the
final file: 43 passed. The full suite was not repeated: no source file changed (tests only).
