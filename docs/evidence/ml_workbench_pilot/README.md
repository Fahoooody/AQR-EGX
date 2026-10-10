# Evidence: research workbench pilot (DR-010), 2026-10-10

DEMO data only: generated prices with seed 7 and 420 sessions, from the DEMO generator `demo/1`. This is software
evidence, not market evidence. Investment validation is NOT VALIDATED. A direction probability is not a price forecast
or an instruction, and nothing here feeds a report, strategy, gate, recommendation or order.

| File | What it shows |
|---|---|
| `reversal_checks.py` | Undoes one guard at a time in an isolated copy (src, tests, config, fixtures) and runs the regression that must catch it. It refuses to count catches unless the unmutated copy passes. It never writes to the repository |
| `reversal_results.json` | Final run: the unmutated copy passes (33 tests) and **22 of 22** mutations are caught by real test failures |

**What the mutations break and what catches each:**
- B1: the LSE tail-label bug.
- B2: a centred feature that looks ahead.
- B3: duplicates resolved by picking one copy.
- B4: corporate actions ignored.
- B5, B6, B18: training rows unknown at the cutoff (label or features).
- B19: research scores spending holdout outcomes.
- B7: the baseline fitted on test outcomes.
- B8: the model fitted on test rows.
- B9, B10, B21: artifact hash and overwrite checks.
- B11: implementation not bound to the run id.
- B12: a failed run reused.
- B13: interruption never reported.
- B14: holdout looks uncounted.
- B15, B17: non-DEMO mode accepted, and the writer lock taken in real mode.
- B16, B22: loose API types and unsupported models.

**Earlier invalid run, kept as a lesson.** The first reversal run reported 17 of 17 "caught". The copy lacked
`fixtures/`, so every test errored during setup. Those were not real catches. The script now copies `fixtures/` and
stops when the unmutated copy fails.

**Other checks on the final tree (commands and counts are in `docs/IMPLEMENTATION_LOG.md`, 2026-10-10):**
- workbench and API tests: 33 passed;
- full backend suite: 1190 collected, 1188 passed, 0 failed, 2 skipped (no `arch`; no symlink privilege);
- web: 17 files and 134 tests, the typecheck and the build pass.

**Browser demo check:** a scratch DEMO home, the app on 127.0.0.1, run in the built-in browser.
- Research workspace → Add panel → "ML workbench": the DEMO note shows and `GET /api/v1/ml` returned 200.
- "Build dataset" gave `mld_1e64a923dbf06942041a`: 2580 labelled rows of 7 DEMO securities.
- Random Forest with the default parameters: run `mlr_62dc4aa1a0cda1d9191c` COMPLETED with 4 folds evaluated.
- The detail showed the planned test window, purged rows, cutoffs, OOB labelled "diagnostic only (not
  out-of-sample)" and the artifact check "OK". The console showed no errors.
- The writes went only to the scratch home.

**Results on DEMO data are not performance.** In the smoke run, the forest's Brier score was slightly worse than the
training base rate (Brier skill about -0.02). That is expected on random-walk demo prices, and no setting was tuned to
change it.

**Independent review** (Sonnet, read-only; leakage and statistics decided by the Opus lead): 2 MEDIUM and 4 LOW findings,
all repaired with regressions, plus documented items. See DR-010 section 9a.
