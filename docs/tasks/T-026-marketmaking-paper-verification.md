# T-026 — Independent paper-based verification of the Avellaneda–Stoikov market-making engine (P023)

Status: REVIEW_REQUIRED (verification complete, one reproduced Low defect; independent review by a different client/model has NOT been obtained)
Writer: OpenCode / DeepSeek V4.1 Flash Free (`opencode/deepseek-v4.1-flash-free`), since 2026-11-01 16:05 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-026   Branch: task/T-026   Base: b9be0d05ec85732fd96648eda8b201b33392139f
Resources: test-home
Frontend checks: not needed (no frontend change in scope)

## Goal

Independently verify, from the primary paper rather than from the module's own docstring or tests, that
`src/egxlab/quant/marketmaking.py` (`avellaneda-stoikov/1`) implements the finite-horizon Avellaneda–Stoikov
reservation price and optimal quotes, and that its seeded fill simulation uses the declared intensity. Engine code is
read only.

Why this item: the saved paper queue (`outputs\paper_based_engine_verification_20261028\COVERAGE_AND_SOURCE_PINS.csv`)
lists `marketmaking` as `FOLLOW_ON_NOT_DISPATCHED`, with P023 pinned to a local PDF whose SHA-256 matches the register.
No task file, branch, worktree or stamp directory for T-026 existed before this one; T-025 is a documentation audit
that declares `src\` and `tests\` out of scope, so there is no overlap.

## Source under test

| Field | Value |
| --- | --- |
| Paper | Avellaneda, M. & Stoikov, S. (2008), "High-frequency trading in a limit order book", *Quantitative Finance* 8(3), 217–224 |
| DOI | 10.1080/14697680701381228 |
| Local file | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\quant_paper_library_20261028\pdfs\P023.pdf` |
| SHA-256 | `71fa9268339ae82365171caa7416833b3a5d584f05e4f4c087c4ae72d7121a8d` (recomputed 2026-11-01; equals the queue register) |
| Engine identity | `marketmaking.py` VERSION `avellaneda-stoikov/1`, blob at the tested commit recorded below |

## Scope

Editable:
- `tests/unit/test_quant_marketmaking_paper.py` (new; written from P023, not from `test_quant_marketmaking.py`);
- this task file.

Read only: `src/egxlab/quant/marketmaking.py`, `tests/unit/test_quant_marketmaking.py`, `src/egxlab/quant/workbench.py`,
`src/egxlab/quant/costs.py`, P023.

Out of scope: editing engine code (a defect becomes a separate repair task), other engines, integration, push,
production data, dependencies, the collector.

## Acceptance

All checks use the AGENTS.md form from this worktree:
`powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\verify.ps1 -Task T-026 -CommandLine "python -m pytest tests/unit/test_quant_marketmaking_paper.py"`

- [x] **P023 eq. (3).** The paper's value function is reproduced by an independent Gaussian-quadrature expectation
      (`test_p1_*`). Proves the derivation basis before any closed form is used as an oracle.
- [x] **P023 eqs. (4)–(8).** Reservation bid/ask prices solved numerically from Definition 1 (root-finding on the
      validated value function), and their average equals the engine's `reservation_price` (`test_p2_*`).
- [x] **P023 eqs. (18)–(19).** For the engine's quoted distances, the first-order optimality relation with
      `lambda(delta) = A exp(-kappa delta)` holds when solved numerically (`test_p3_*`).
- [x] **P023 eq. (30) and published anchors.** The time-average of the engine's total spread returns the paper's own
      published average spreads, 1.49 / 1.35 / 3.02 for gamma = 0.1 / 0.01 / 1 (`test_p4_*`).
- [x] **P023 eq. (25).** The spread is inventory-independent and the two quotes are symmetric about the reservation
      price (`test_p5_*`).
- [x] **P023 p. 223 limit.** As gamma -> 0 the quotes and spread collapse to the symmetric `1/kappa` / `2/kappa`
      values (`test_p6_*`).
- [x] **Engine simulation.** On the paper's parameters, every recorded quote satisfies the spread and centring
      identities, and a seeded Poisson-binomial count of symmetric-strategy fills is within 4 standard deviations of
      the declared intensity (`test_p7_*`, `test_p8_*`).
- [x] **Declared variant.** The exact Poisson fill probability `1 - exp(-lambda dt)` is what the engine uses and is
      measurably different from the paper's first-order `lambda dt` at the paper's parameters (`test_p9_*`).
- [x] **No silent repair.** `git diff b9be0d0 -- src` is empty; existing `tests/unit/test_quant_marketmaking.py`
      still passes (26 passed).
- [x] **Checks are meaningful.** A planted mutation of the quote split and of the spread in an isolated clone is
      killed by the new tests (stamps below; mutation not left in the delivery).
- [ ] **Independent review.** Required by AGENTS.md for a consequential numerical claim; a different client/model
      must review the tested commit. This worker's model is not a different model, so this item is open and the
      disposition is `REVIEW_REQUIRED`.
- [x] **Recorded defect.** The reproduced saved-artifact defect is written up below (F-1) with a failing test and a
      proposed minimal repair; no engine code was changed.

## Owner decisions

- 2026-11-01 "Historical EGX backtest-data acquisition is deferred. … Continue auditing and building the lab using
  synthetic/reference datasets. Missing historical EGX data must not block software or mathematical verification." —
  owner brief §2, quoted in T-025.
- 2026-11-01 "Do not perform a wholesale directory reshuffle." and "No production collection, database mutation,
  schedule change, installation, dependency upgrade, push or integration is authorised." — owner brief §11/§4,
  quoted in T-025.

## Bookkeeping-only paths

This file. The test file is a code change and needs its own stamp.

## Checks (stamps only, newest first)

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-01 14:12 | PASS | `26b4176`, test blob `d42183d`, clean worktree; 10 passed, 1 deselected | `python -m pytest tests/unit/test_quant_marketmaking_paper.py -k "not p10" -p no:randomly` | `outputs\tasks\T-026\runs\20261101T141201171Z_a3e425_26b41761\stamp.json` |
| 2026-11-01 14:11 | PASS | `26b4176`, clean worktree; existing author tests, 26 passed | `python -m pytest tests/unit/test_quant_marketmaking.py -p no:randomly` | `outputs\tasks\T-026\runs\20261101T141144100Z_633240_26b41761\stamp.json` |
| 2026-11-01 14:11 | FAIL (planted, meaningfulness) | `26b4176` + dirty digest `2fa3c19a5bacbbd31f82a336c79bce05d0925ce0180466369ae7f3f35706ec8f`, one changed path `src/egxlab/quant/marketmaking.py` (`total_spread` time term removed) in `outputs\tasks\T-026\mutation_m2\repo`; 3 failed (p4, p5, p7), 7 passed, 1 deselected | same selection as the 14:12 PASS | `outputs\tasks\T-026\runs\20261101T141130549Z_11a685_26b41761\stamp.json` |
| 2026-11-01 14:11 | FAIL (planted, meaningfulness) | `26b4176` + dirty digest `33985b8d62cf740ec644cfa0c3bc82be84b4966912500e5384b8e4a174d07c5b`, one changed path `src/egxlab/quant/marketmaking.py` (quote-split sign flipped) in `outputs\tasks\T-026\mutation_m1\repo`; 3 failed (p3, p5, p7), 7 passed, 1 deselected | same selection as the 14:12 PASS | `outputs\tasks\T-026\runs\20261101T141118064Z_0a8e76_26b41761\stamp.json` |
| 2026-11-01 14:09 | FAIL (reproduced defect, kept as evidence) | `26b4176`, full file; 1 failed (p10), 10 passed | `python -m pytest tests/unit/test_quant_marketmaking_paper.py -p no:randomly` | `outputs\tasks\T-026\runs\20261101T140946408Z_d3c28b_b9be0d05\stamp.json` |
| 2026-11-01 14:09 | PASS (superseded by the 14:12 PASS; same tree) | `26b4176`, 10 passed, 1 deselected | `-k "not p10"` selection | `outputs\tasks\T-026\runs\20261101T140932799Z_36391c_b9be0d05\stamp.json` |
| 2026-11-01 14:08 | FAIL (void; three errors in the worker's own oracle, corrected and disclosed) | `b9be0d0` working tree with the new test file; 3 failed (p2, p3, p6), 7 passed, 1 deselected | full new file | `outputs\tasks\T-026\runs\20261101T140839588Z_a0c3ea_b9be0d05\stamp.json` |

A ninth stamp, `20261101T141055813Z_54e438_26b41761`, is **void**: a mis-quoted token split the `-k` expression and
deselected all 11 tests ("11 deselected", exit 5). It is not a check.

## Finding

### F-1 (Low, saved artifact only) — `quotes.reservation` is computed from post-fill inventory

`_simulate` updates `q` from the two fill draws and only then appends the record, so the row's `reservation` uses
`q_after` while its `bid`, `ask`, `spread`, `delta_ask_from_mid` and `delta_bid_from_mid` use the `q_before` that the
quote was actually posted with (`src/egxlab/quant/marketmaking.py`, the `q = q - lot * fa + lot * fb` line before
`rec.append`). On every row where a fill occurs the saved reservation is therefore wrong by exactly
`lot * gamma * sigma^2 * (T - t)` (sign depends on the fill side).

Evidence: the kept FAIL stamp `20261101T140946408Z_d3c28b_b9be0d05`, test
`test_p10_saved_quotes_table_reservation_column_belongs_to_the_quotes_in_the_same_row` — **71 of 200 rows** disagree
at the paper parameters; first is step 1, recorded `99.34893258323022` versus `99.74693258323022` consistent with its
own quotes (gap `0.39800000000000 = 1 * 0.1 * 2^2 * (1 - 0.005)`).

Practical effect: none on the simulation outputs — `pnl`, `cash`, fills, inventory paths, the summary and the `spread`
column are computed from the pre-fill quote and are unaffected. The `quotes` DataFrame exported by `run()` (line 338)
carries the inconsistent column, so any downstream plot/export that puts `reservation` next to `bid`/`ask` (e.g. to
display P023 eq. (25)) is misleading. No production reader inside `src\` uses that column today.

Smallest proposed repair (not applied; follow-up task): capture `q_before = q.copy()` immediately before
`q = q - lot * fa + lot * fb` and pass `q_before[record_path]` to `reservation_price` in the `rec.append` block. Then
move `test_p10` from the deselected set into the default selection.

## Verified vs unresolved

Verified against P023 (all in the 14:12 PASS stamp): eq. (3) by quadrature; eqs. (4)–(8) by root-finding on that value
function; eqs. (18)–(19) by numerical solution of the implicit optimality relation; eq. (25) centring and
inventory-independence; eq. (30) including the published 1.49 / 1.35 / 3.02 anchors; the p. 223 `gamma -> 0` limit; the
seeded simulator's fill count against the declared Poisson-binomial mean (`test_p8`, seed `20261101`, 4000 paths,
`|z| < 4`).

Declared variants / unresolved:
- The engine uses the exact one-step probability `1 - exp(-lambda dt)`; section 3.3 of the paper uses the first-order
  `lambda dt` (the paper's first-order value is about 10% larger at the t=0 quoted distance; `test_p9` asserts
  >5%). This is a variant, not a defect, but it is why the paper's Table 1/2/3 **profit** columns (65.0, 68.6, 31.4)
  are **not** reproduced and remain untested claims here.
- Quotes at extreme inventory are floored at the mid by the engine; those rows are excluded from the identity check
  (332 floored quote sides at the paper parameters) and the floor itself is asserted.
- The saved-artifact defect F-1 above is reproduced but unfixed by design.

## Observations

| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-11-01 16:00 | Main checkout clean at `b9be0d0` on `claude/egx-quant-lab-build-xrej1s`; no `T-026` task file, branch, worktree or stamp directory existed. T-025 (whole-project audit) declares `src\`, `tests\` and `fixtures\` unchanged and out of scope. | OpenCode | this file |
| 2026-11-01 16:02 | `P023.pdf` SHA-256 equals the queue register (`71fa9268…`). Paper is the 2008 *Quantitative Finance* version, 8 pages. | OpenCode | this file |
| 2026-11-01 16:08 | The first run's three failures were mistakes in this worker's oracle, not in the engine: (a) I asserted `r_a - r_b = (1-2q) gamma sigma^2 tau`, but eqs. (6)–(7) give `gamma sigma^2 tau`, independent of `q`; (b) the eq. (18) root bracket `[0, 50]` excluded the negative distance that extreme inventory legitimately produces; (c) the `gamma -> 0` check used an absolute tolerance instead of the analytic `O(gamma)` bound. Fixed; the wrong run is kept as `a0c3ea`. | OpenCode | this file |
| 2026-11-01 16:09 | F-1 reproduced: 71/200 saved rows have a `reservation` belonging to the post-fill inventory. The 10 other new tests pass on the same tree. | OpenCode | `d3c28b` stamp and `run.log` |
| 2026-11-01 16:11 | Both planted mutations are killed even though the test file itself is unchanged: flipping the quote split fails p3/p5/p7; removing the spread's time term fails p4/p5/p7. The clones are outside the worktree and are evidence, not delivery. | OpenCode | `0a8e76`, `11a685` stamps |

## Review

| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| `26b4176136eb5095e39a37c9998b3899b1da1527` (test blob `d42183dada83a5a1283f8178c3ae1c05dd9d2985`) | **REVIEW_REQUIRED** — no different client/model was available in this session; the worker's own model (`opencode/deepseek-v4.1-flash-free`) cannot be its own independent reviewer, and no same-model subagent is claimed as independent | — | Not accepted. A different client/model must re-run the 14:12 selection, inspect F-1 and record a verdict here before this task can be closed. |

## Log (newest first)

- 2026-11-01 16:13 OpenCode: final checks recorded; the two mutation clones are retained under `outputs\tasks\T-026\mutation_m1|m2\repo` as evidence and are not part of the worktree. Task marked `REVIEW_REQUIRED`; independent review not obtained.
- 2026-11-01 16:11 OpenCode: mutations planted one line at a time in isolated clones; both FAIL stamps captured; clean-tree PASS re-run for the new file and the existing author tests.
- 2026-11-01 16:09 OpenCode: defect F-1 reproduced in the full-file run (`d3c28b`, 1 failed / 10 passed) and the defect-free selection passed (`36391c`, 10 passed / 1 deselected); both kept.
- 2026-11-01 16:08 OpenCode: first full run failed on three oracle errors of mine (`a0c3ea`); disclosed, corrected, and the stamp is kept.
- 2026-11-01 16:05 OpenCode: worktree and branch created from `b9be0d0`; task opened; source pin re-verified.

## Next action

Open a separate repair task (suggested `T-027`) for F-1: capture `q_before` before the fill update in `_simulate`, use
it for the saved `reservation` column, and promote `test_p10` out of the deselected set; no other change.
