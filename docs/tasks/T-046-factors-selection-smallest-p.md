# T-046 — Select the strongest factor and horizon by smallest training p (S-1)

Status: PRE-REGISTERED (no result of this rule on the acceptance designs or seeds exists yet)
Writer: Claude Code / Opus 5.5 (director) for this pre-registration; then Claude Code / Sonnet 5.5 (implementer, sole
writer of this worktree) from the hand-over recorded in the Log
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-046   Branch: task/T-046   Base: 2fa0cfc (integration head, T-045 DONE)
Resources: test-home
Frontend checks: not needed (no file under `web/` is touched; grep finds no reader of `strongest_*` or `selected_on_training` in
`web/src`, `docs/API.md` or `docs/READINESS.md`, and none in `src` outside `factors.py`)

## Goal
`run` chooses the "strongest" row as the largest `|train_ic_mean|`, tested or not. Longer horizons have noisier means, so noise
wins: T-045's review (stamp `078812`, development data here) measured h = 120 selected on 76.9 % of pure-noise runs at T = 400 with
no test, and 52.1 % at T = 600 with nu = 1 and a planted effect at shorter horizons. The chosen row also spends the one-shot
holdout. Replace the ranking so selection has no built-in preference for noisy rows. Nothing here is investment validation; no
EGX data is used.

## Why this rule (director's reasoning, before any test of the rule)
Under a true zero mean IC each test's p is about uniform whatever its horizon or nu, so ranking by p gives no row a built-in
advantage for being noisy. It is the number Holm already adjusts, so the selected row is the row with the smallest Holm p. Excluding
untested rows alone fails (nu = 1 rows still won 52.1 %). Ranking by |t| fails because t is not comparable across nu.
**Equal shares are not expected:** rows are correlated (the same factor at nearby horizons), so a correlated group wins less than its
row count suggests, and calibration is about 5.4 %, not exactly 5 %. The bounds below allow for that.
**What it changes in meaning:** "strongest" becomes most statistically significant, not largest effect. A small, steady effect can
beat a larger, noisier one. The mean stays reported beside it.

## Scope
Editable: `src/egxlab/quant/factors.py`; `tests/unit/test_quant_factors_independent.py`; `tests/unit/test_quant_factors_overlap.py`;
`tests/unit/test_quant_research_inference.py`; a new `tests/unit/test_quant_factors_selection.py`; this file.
Read only: everything else. Not touched: T-037 (another worker), `web/`, every other engine.
Out of scope: the EWC rule and cap, Holm itself, factor definitions, forward returns, the train/holdout split, B-2, B-3, real data,
installs, push, integration.

## Specification (director rulings, fixed before any test of the rule)
- R1 `best` is the row with the smallest `train_ic_p_hac` among rows with a training p (`ic.loc[tested, "train_ic_p_hac"].idxmin()`, the
  `tested` mask `run` already builds). Ties take the first row in table order. Nothing outside the training window enters selection.
- R2 If no row has a training p, nothing is selected: `best = None`, no row has `selected_on_training`, every `strongest_*` figure is
  null and `strongest_inference_note` states that no row has a training test. A row's mean alone can no longer be selected.
- R3 `strongest_inference_note` otherwise keeps its meaning: null with both tests, else the selected row's note. A selected row always
  has a training test, so only a holdout note can appear.
- R4 `VERSION = "factor-evaluation/6"`; every test pin moves. Reported p-values do not change; the selected row and every `strongest_*`
  figure can.
- R5 Text: module docstring, `SPEC.limitations`, `strongest_factor_selected_on` and `ic_inference_policy` state the rule, that "strongest"
  means smallest training p and not largest effect, that the T-045 selection figures described the former rule, and this task's
  stamped numbers, never guessed. If a criterion fails, the text says so.
- R6 Tests that pin the former rule move to the new one and are listed in Observations: at least `test_quant_factors_independent.py`
  around the own-pipeline selection oracle, `test_quant_factors_overlap.py::test_RR5b_*` and `test_RR1_*`. The oracle computes the
  argmin with its own code. Any planted-effect assertion that fails under the new rule is reported to the director, never loosened.

## Pre-registered acceptance (declared 2026-11-05 before any result of this rule on these designs or seeds exists)
Fresh seeds: 3000000 and up (T-045's review stopped below that). All panels N = 20, sigma 0.02, `lookback=60, skip=5, reversal_window=5,
vol_window=20`, `rebalance=5`, all four factors, unless stated. A fast emulation is allowed only if a test shows it equals `F.run`'s
training p for every row on at least 3 seeds. The former rule on the same seeds is the control.
- S1 Conformance: a literal hand table of training p-values, including NaN rows and a tie, gives the expected row; the own-pipeline
  oracle's argmin equals `run`'s row on at least 3 panels; the selected row's Holm p equals the family's minimum Holm p.
- S2 Null, horizons [5, 20, 120], T = 600, 500 replications, seeds 3000000+: h = 120's selected share `<= 0.45` and at least 0.15 below
  the former rule's share on the same seeds; each horizon's share `>= 0.15`; no selected row lacks a training test. Shares are printed.
- S3 Planted effect, the T-045 review's generator (`t045_review_probe.py`, `part_select`), horizons [5, 20, 120], T = 400, 500 replications
  each at drift sd 0.002 (seeds 3100000+) and 0.003 (seeds 3200000+): selected rows at h != 120 exceed the former rule's share by
  at least 0.10 at each sd. No selected row lacks a training test. If no row is tested in a replication it is counted and printed.
- S4 Family-wise error needs no new simulation: S1's identity makes "selected Holm p < 0.05" the same event as "any Holm p < 0.05", so T-045's
  stamp `826669` carries over; the test asserts the identity on noise panels.
- S5 Holdout honesty on the selected row, pure noise, horizons [5, 20], T = 750, 500 replications, seeds 3300000+: 5 % rejection of the
  selected row's holdout test `<= 0.0792`. Replications without a holdout test are counted and printed.
- S6 Engine: no tested row gives R2's output without error; later-data invariance of the choice holds (existing test); a holdout-only note
  reaches `strongest_inference_note`; the T-044 and T-045 pins that do not concern selection stand; Holm < 0.05 on seeds 0–29 still passes.
- S7 Planted mutations must each fail S1, S2's fast checks or S6 (a probe, recorded, not committed as a test): `idxmax` for `idxmin`; the
  former `|train_ic_mean|` rule; full-sample `ic_p_hac` for the training p; holdout t in the ranking; R2 falling back to the mean.
- S8 No passing test pins a defective output; no strict xfail is removed or added; every test over about 60 s carries a stated
  `pytest.mark.timeout`.
- Stamps PASS on committed clean trees for: the factors test files including the new one; `tests/unit/test_quant_core.py`,
  `test_quant_study.py`, `test_quant_study_t006.py`, `test_api_quant.py`, `test_quant_verification.py`; then the full suite.
If S2, S3 or S5 fails, the failure is recorded with its number, the rule ships only if the director and reviewer judge it strictly better
than the former rule on the same seeds, and S-1 stays OPEN for that design. **No bound above is changed after a result is seen.**

## Owner decisions
- 2026-11-05 "Yes, take S-1" — owner (chat), in reply to "Should I pre-register a fix for the selection flaw (S-1) next?".
- 2026-11-05 "Smallest training p (Recommended)" — owner (chat), choosing among: smallest training p among tested rows; largest mean among
  tested rows; largest |t| among tested rows; no change.
- Standing: pushing is not authorised. Integration needs the owner's yes for this task; none has been given.

## Bookkeeping-only paths
This file. Every other change needs a new stamp.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |

## Log (newest first)
- 2026-11-05 Claude Code / Opus 5.5 (director): task pre-registered from the owner's two decisions; no result of this rule on the
  acceptance designs or seeds exists. Hand-over to the implementer follows the commit of this file.

## Next action
Implementer: reproduce first (S1 fails on the current rule, FAIL stamp), then R1–R6, then S2–S5 numbers, then stamps.
