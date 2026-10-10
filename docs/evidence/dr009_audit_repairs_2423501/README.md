# Evidence: repairs of the independent audit of `2423501` (DR-009 F1-F3), 2026-10-10

Synthetic FIXTURE/DEMO data in temporary stores only. Nothing here touches a real home, a broker or a live source.
Investment validation remains NOT VALIDATED.

The audit folder (`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\independent_audit_claude_2423501_20261009`) was read and
kept read-only; its counterexamples are reproduced as regressions in `tests/invariants/test_dr009_audit_repairs.py`.

| File | What it shows |
|---|---|
| `reversal_checks.py` | Undoes one guard at a time in an isolated copy of the working tree and runs the regression that must catch it; the unmutated copy must pass. Never writes to the repository. Usage: `python reversal_checks.py <empty work dir> <out.json>` |
| `reversal_results.json` | Final run: the unmutated copy passed (16 passed) and 13 of 13 mutations were caught |

**The 13 mutations:**
- **F1** (2): only the last interval's withholding is kept; withholding is checked after new events are written.
- **F2** (6):
  - comparable trials need not share the context;
  - a context that disagrees with its own record is accepted;
  - the verifier trusts the recorded comparable ids;
  - a changed code revision stays comparable;
  - every action of the origin enters the context (review F2-1);
  - a comparable trial's `config_hash` is not re-checked (review F2-2).
- **F3** (5):
  - buys are not limited by settled cash;
  - the reserve is subtracted a second time (review F3-1);
  - unsettled proceeds fund buys;
  - buys do not share one budget;
  - conditional rows are dropped from the suggestions.

**History of the runs.**
- In the first run, before the review, 10 of 11 were caught. The survivor (a context inconsistent with its own record)
  showed that the test's forged context also failed the hash check. The test now forges a matching hash, so only the
  record check can catch it.
- The run after the review caught 12 of 13: mutation A6 did not apply, because a reformatted line changed its target
  text. The target was corrected and every check was rerun for the final result.

**Other checks at this checkpoint** (exact commands and counts are in `docs/IMPLEMENTATION_LOG.md`, entry of 2026-10-10):
- the repair tests and the DR-009 continuous lane suites;
- all invariant tests and the API and UI unit tests;
- web: all tests, the typecheck and the production build.

**Independent review (Opus, read-only).** F1 and F2 were confirmed and F3 partly confirmed. Repaired: F3-1 MEDIUM
(reserve subtracted twice), F2-1 and F2-2 LOW, F2-3 INFO. The documented items are in DR-009 section 14.
