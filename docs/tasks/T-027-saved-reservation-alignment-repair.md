# T-027 — Repair the saved `quotes.reservation` column so it belongs to the quotes in its own row

Status: READY_FOR_INTEGRATION (repair reviewed as ACCEPT_WITHIN_STATED_SCOPE; two Low wording findings applied; owner integrates)
Writer: OpenCode / DeepSeek V4.1 Flash Free (`opencode/deepseek-v4.1-flash-free`), since 2026-11-01 16:40 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-027   Branch: task/T-027   Base: df83943a26c8f04d302b22d72cdf68a2f08d59d1
Resources: test-home
Frontend checks: not needed (no frontend change in scope)

## Goal

Repair finding **F-1** from T-026: `_simulate` records the saved `quotes` row after updating inventory, so the
exported `reservation` column belongs to the post-fill inventory while `bid`, `ask`, `spread`,
`delta_ask_from_mid` and `delta_bid_from_mid` belong to the pre-fill inventory the quote was posted with. Capture
the recorded path's pre-fill inventory and use it for the saved reservation price only; preserve every trading
output (`pnl`, `cash`, fills, inventory paths, summary and comparison) bit for bit.

## Scope

Editable:
- `src/egxlab/quant/marketmaking.py` (the recorded-path capture, the `reservation` field, and the engine `VERSION`
  required by the repository's versioning convention because a saved artifact changes);
- `tests/unit/test_quant_marketmaking_paper.py` (promote p10 into the default selection, describe the repaired
  state without weakening its assertion, pin the pre-repair trading outputs, and exercise recording on and off);
- `tests/unit/test_quant_marketmaking.py` (only the engine-version pin);
- this task file.

Read only: `docs/tasks/T-026-marketmaking-paper-verification.md`, `src/egxlab/quant/workbench.py`,
`src/egxlab/quant/study.py`, `src/egxlab/quant/experiments.py`, the T-026 evidence directory
`outputs\tasks\T-026\`.

Out of scope: any other engine or module, the paper-verification oracles and their tolerances, the Poisson fill
model, the symmetric strategy, the summary schema, integration, push, installation, production data, unrelated
work, and rewriting any previously saved record or T-026 evidence.

## Acceptance

All checks run from this worktree through the AGENTS.md form:

`powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\verify.ps1 -Task T-027 -CommandLine "python -m pytest <selection>"`

- [x] **Pre-repair reproduction.** The unchanged engine reproduces F-1: the full paper-verification file fails
      p10 (and only p10) with the documented 71/200 mismatch. Stamp kept as evidence.
- [x] **Trading outputs unchanged.** A before/after capture at the paper parameters and seed `20261101` proves the
      trading outputs are numerically identical before and after the repair: the `pnl` distribution statistics,
      mean fills, inventory statistics, floored-quote counts, reconciliation error and both comparison rows. The
      saved `reservation` column is the only changed value, and only on filled rows (71 of 200; 0 unfilled rows
      changed; maximum departure from `(q_after - q_before) · gamma · sigma² · remaining` is `1.10e-14`).
- [x] **Recording enabled and disabled.** `test_p11` calls `_simulate` with `record_path=0` and with
      `record_path=None` on the same seeded inputs and shows the trading outputs are identical while only the
      `quotes` list changes.
- [x] **Repaired regression.** `test_p10` runs in the default selection with its assertion unchanged and passes.
- [x] **Existing suites.** `tests/unit/test_quant_marketmaking.py` passes, including the updated version pin; the
      relevant callers (`tests/unit/test_quant_study.py`, `tests/unit/test_quant_study_t006.py`) pass.
- [x] **Version identity.** `VERSION` moved from `avellaneda-stoikov/1` to `avellaneda-stoikov/2` per the
      repository convention (`epo/3` precedent: the experiment id includes the engine version and source hash, so
      old records are neither rewritten nor reinterpreted). The two pins naming `/1` were updated explicitly:
      `test_p0` (which asserts the exact version on purpose) and the author test's `startswith("/1+")` pin. No
      stored record was touched.
- [x] **Independent review.** OpenCode / GLM-5.3 Flash Free (`opencode/glm-5.3-flash-free`, variant high), a
      different model from the worker, reviewed `890706c` read only and returned **ACCEPT_WITHIN_STATED_SCOPE**
      with two Low wording findings, both applied. The reviewer's stamps are recorded under Review.

## Owner decisions

- 2026-11-01 "Do not perform a wholesale directory reshuffle." and "No production collection, database mutation,
  schedule change, installation, dependency upgrade, push or integration is authorised." — owner brief §11/§4,
  quoted in T-025 and carried into T-026.
- 2026-11-01 T-026's closing instruction: "T-027 is open for F-1: capture the recorded path's pre-fill inventory
  before the fill update in `_simulate`, use it for the saved `reservation` column only, and promote `test_p10`
  into the default selection; no other trading change." — `docs/tasks/T-026-marketmaking-paper-verification.md`,
  Next action.

## Bookkeeping-only paths

This file. Every `src\` or `tests\` change is a code change and needs its own stamp.

## Reproduced defect (pre-repair evidence)

F-1 as recorded by T-026 and independently reproduced by its reviewer: on the paper parameters, 71 of 200 saved
`quotes` rows carry a `reservation` computed from post-fill inventory; the first is step 1, saved
`99.34893258323022` versus `99.74693258323022` consistent with the row's own quotes, a gap of
`0.398 = lot · gamma · sigma² · (T − t)`. `_simulate` appends the record after `q = q - lot * fa + lot * fb`.

## Checks (stamps only, newest first)

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-02 07:20 | PASS | `890706c`, no tracked changes (untracked task file only); trading outputs identical, saved reservation corrected on 71/200 filled rows, 0/200 unfilled rows changed, 0 mismatches after, max correction error `1.10e-14` | `python outputs\tasks\T-027\before_after\capture.py …\post_repair.json …\pre_repair.json` (absolute paths) | `outputs\tasks\T-027\runs\20261102T072028622Z_00851d_890706ce\stamp.json` |
| 2026-11-02 07:19 | PASS | `890706c`, no tracked changes (untracked task file only); relevant callers, 30 passed | `python -m pytest tests/unit/test_quant_study.py tests/unit/test_quant_study_t006.py -p no:randomly` | `outputs\tasks\T-027\runs\20261102T071913002Z_e336d5_890706ce\stamp.json` |
| 2026-11-01 14:46 | PASS | `890706c`, no tracked changes (untracked task file only); existing author tests, 26 passed | `python -m pytest tests/unit/test_quant_marketmaking.py -p no:randomly` | `outputs\tasks\T-027\runs\20261101T144629283Z_276285_890706ce\stamp.json` |
| 2026-11-01 14:46 | PASS | `890706c`, no tracked changes (untracked task file only); **full** paper file including p10, 12 passed | `python -m pytest tests/unit/test_quant_marketmaking_paper.py -p no:randomly` | `outputs\tasks\T-027\runs\20261101T144610888Z_152b1b_890706ce\stamp.json` |
| 2026-11-01 14:44 | PASS (superseded by the 07:20 clean-commit stamp; same code, dirty worktree) | `df83943` + dirty digest, one file changed (`marketmaking.py`) and two tests; trading outputs identical, reservation corrected on 71 filled rows | same capture command | `outputs\tasks\T-027\runs\20261101T144403596Z_109296_df83943a\stamp.json` |
| 2026-11-01 14:44 | PASS (superseded by the 14:46 clean-commit stamp; same code) | `df83943` + dirty digest; existing author tests, 26 passed | `python -m pytest tests/unit/test_quant_marketmaking.py -p no:randomly` | `outputs\tasks\T-027\runs\20261101T144422575Z_de3485_df83943a\stamp.json` |
| 2026-11-01 14:44 | PASS (superseded by the 07:19 clean-commit stamp; same code) | `df83943` + dirty digest; callers, 30 passed | `python -m pytest tests/unit/test_quant_study.py tests/unit/test_quant_study_t006.py -p no:randomly` | `outputs\tasks\T-027\runs\20261101T144445795Z_244ef8_df83943a\stamp.json` |
| 2026-11-01 14:43 | PASS (superseded by the 14:46 clean-commit stamp; same code) | `df83943` + dirty digest; full paper file, 12 passed | `python -m pytest tests/unit/test_quant_marketmaking_paper.py -p no:randomly` | `outputs\tasks\T-027\runs\20261101T144322166Z_535468_df83943a\stamp.json` |
| 2026-11-01 14:42 | PASS | `df83943`, clean pre-repair engine `avellaneda-stoikov/1`; capture records 71/200 reservation mismatches and the trading baseline later pinned by p11 | `python outputs\tasks\T-027\before_after\capture.py …\pre_repair.json` (absolute path) | `outputs\tasks\T-027\runs\20261101T144212896Z_241766_df83943a\stamp.json` |
| 2026-11-01 14:41 | **FAIL (reproduced defect, kept)** | `df83943`, clean unchanged engine; full paper file, 1 failed (p10) / 10 passed, 71/200 rows, first `99.34893258323022` vs `99.74693258323022` | `python -m pytest tests/unit/test_quant_marketmaking_paper.py -p no:randomly` | `outputs\tasks\T-027\runs\20261101T144133065Z_e09372_df83943a\stamp.json` |

One further stamp, `20261101T144344603Z_df04bd_df83943a`, is **void**: the worker's own comparison harness had a
sign error in its correction formula (`q_before - q_after` instead of `q_after - q_before`), so it reported a
`0.796` discrepancy in the expected direction of a `0.398` correction. The harness was corrected outside the
repository; the code under test was not changed, and the clean comparison stamp above supersedes it.

Every worker stamp above was taken before this task file was committed, so its stamp identity is the named commit
plus a dirty digest whose one changed path is this untracked task file. That is the exact state the stamp records;
the engine and tests were exactly the named commit. The reviewer's two stamps were taken after `94c396f` with a
zero-path dirty digest.

## Observations

| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-11-01 16:40 | T-027 was unused before this task: no branch, worktree, task file, outputs directory or stamp existed. The worktree was created from T-026's reviewed/bookkeeping head `df83943`; clean on `task/T-027`. | OpenCode | this file |
| 2026-11-01 16:41 | Control flow inspected before editing: `_simulate` computes the quotes and fill draws, updates `q`, `cash` and `fills`, writes `abs_inv`/`inv_path`, and only then appends the record. The record block already runs under `if record_path is not None`, so the pre-fill capture was put on the same condition immediately before the `q` update, as one scalar `float(q[record_path])`; no array copy is made and no work is added when recording is disabled. `inventory_after` still stores the post-fill `q`, as required. | OpenCode | `src/egxlab/quant/marketmaking.py` |
| 2026-11-01 16:41 | Version policy followed from the `epo/3` precedent (T-005, D-d): `VERSION` is part of the experiment id together with the source hash, so a changed saved artifact gets a bump and stored records are neither rewritten nor reinterpreted. `avellaneda-stoikov/2` was chosen; the `run` path passes `record_path=0` for both strategies, so the recording-disabled branch is exercised directly through `_simulate`. | OpenCode | this file; `src/egxlab/quant/workbench.py` |
| 2026-11-01 16:42 | Pre-repair capture (`241766`) reproduces T-026's numbers exactly: 71/200 saved reservations disagree, and the saved `99.34893258323022` versus pre-fill `99.74693258323022` at step 1 matches the F-1 gap of `0.398`. | OpenCode | `before_after\pre_repair.json`, `241766` stamp |
| 2026-11-02 07:20 | Clean-commit comparison (`00851d`) reports every trading field identical, the reservation corrected on 71 filled rows and 0 unfilled rows, and no remaining mismatch. The `332` floored quote sides and `0` floored symmetric sides are unchanged, as are both comparison rows and the full inventory-path table digest pinned by `test_p11`. | OpenCode | `before_after\post_repair.json`, `00851d` stamp |

## Review

| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| `890706ce126c8743bc445655e9ca5f6fd0b940a0` (parent `df83943a26c8f04d302b22d72cdf68a2f08d59d1`); bookkeeping head `94c396f7e24bff920cb3d6823514e31bb4eb8680` differs only by this task file | **OpenCode / GLM-5.3 Flash Free** (`opencode/glm-5.3-flash-free`, variant high) — a different model from the worker (`opencode/deepseek-v4.1-flash-free`), read only; wrote no code and no repository file | **ACCEPT_WITHIN_STATED_SCOPE.** Verified: the scalar pre-fill capture sits under `record_path is not None`, immediately before the inventory update, and `inventory_after` stays post-fill; quotes, spread, fills, cash, P&L, inventory paths, floor counts, summary and comparison are numerically unchanged (the full inventory-table digest matches and the comparison would catch a trading change); p10's assertion is byte-identical to the failing version and p11 genuinely covers recording on and off with pins matching `pre_repair.json`; the `/2` bump is justified by the `workbench.py` experiment-id construction and both `/1` pins are updated. **Two Low findings, no Medium/High:** (i) the Checks table said "clean worktree" while those stamps carry this task file as one untracked changed path; (ii) the outside-repository `capture.py` docstring stated the correction with the sign reversed (its code was correct). | Both Low findings applied in this bookkeeping commit: the stamp identities are now described as "no tracked changes (untracked task file only)" with an explanatory note, and the harness docstring sign is corrected. Reviewer stamps: `20261102T072610862Z_bf458c_94c396f7` (PASS, full paper file, 12 passed) and `20261102T072631530Z_6c5199_94c396f7` (PASS, existing author tests, 26 passed), both at `94c396f` with a zero-path dirty digest. |

## Remaining limitations

- The engine is **not** fully verified. This task repaired one saved-artifact column; it did not re-open T-026's
  scope. The paper's Table 1/2/3 **profit** columns remain untested claims, the fill-count check covers only the
  symmetric strategy at one seeded configuration, and the closed-form quote identities exclude floored rows (the
  floor is asserted separately).
- The before/after row-level diff covers recorded path 0 only. Trading invariance for all 400 paths rests on the
  full distribution, comparison and inventory-table digest comparisons, which match at full precision.
- The before/after harness and the void FAIL stamp live outside the repository and are not pytest-covered; the
  void stamp stays disclosed above. The harness's `1e-9` tolerances are sensible but do not pin the reservation
  column to the digest level used for the inventory table.
- "No stored record was rewritten" is a structural statement: the store is append-only, the version bump changes
  new experiment ids, and the stamps show the worktree and protected external resources unchanged. The research
  homes were not enumerated.
- Everything here is a synthetic Poisson-fill simulation under stated assumptions; it is not investment validation
  and not evidence of an EGX-tradeable strategy.

## Log (newest first)

- 2026-11-02 07:27 OpenCode: recorded the independent **ACCEPT_WITHIN_STATED_SCOPE** review of `890706c` by
  OpenCode / GLM-5.3 Flash Free (different model, read only), both reviewer stamps and the two Low findings; applied
  both (stamp-identity wording and the harness docstring sign), added the remaining limitations, and marked this
  task `READY_FOR_INTEGRATION`. No code changed after the reviewed commit.
- 2026-11-02 07:21 OpenCode: clean-commit checks recorded (full paper file 12 passed, existing author tests 26
  passed, callers 30 passed, before/after comparison PASS); task file ready for independent review of `890706c`.
- 2026-11-01 16:45 OpenCode: repair committed as `890706c` (`T-027: save the pre-fill reservation price in the
  quotes artifact (avellaneda-stoikov/2)`), three files: the engine, the paper test file and the version pin in the
  author test.
- 2026-11-01 16:41 OpenCode: reproduced p10 on the unchanged engine (`e09372`, 71/200, kept) and captured the
  pre-repair trading baseline (`241766`) before editing.
- 2026-11-01 16:40 OpenCode: task opened from `df83943`; scope limited to F-1 plus the version pin and the
  regression promotion.

## Next action

Owner: integrate `task/T-027` at reviewed commit `890706c` (plus the bookkeeping commit that records this review)
into the branch checked out in the main checkout, after confirming that checkout is clean. This task stops at
`READY_FOR_INTEGRATION`; it was not integrated or pushed here.
