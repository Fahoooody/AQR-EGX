# Repairs after Codex's review of `63183a8` (8 October 2026)

Review (read only, unchanged): `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\claude_c1_review_63183a8_20261008` (`AUDIT.md`,
`auditMigration.test.tsx`, `native_journal_results.json`, `audit_dsr.py`, `dsr_results.json`). Synthetic and demo data only.
The audit confirmed the C1 race repair; it reported two migration paths that still failed open (C1-M1, C1-M2), the
statistical defect D1, and a scope correction for the two-window browser evidence.

## C1-M1: an old recovery copy that cannot be read

**Defect.** Reading the `localStorage` copy kept by `411a8ff` swallowed an exception (`catch { return; }`). The journal then
looked empty and usable, so a fresh submission id was accepted while an unresolved old purchase waited in the old copy.

**Repair** (`web/src/pendingJournal.ts`). Only a positive "no old copy" (`null`) lets the journal be used without one. A failed
read is passed on, so `loadJournal` reports the journal unavailable and new entries are paused. The old copy stays in place and
is moved, with its original submission id, on a later load once it can be read.

**Regression** (`web/src/entryForms.migration.test.tsx`, the audit's scenario). The old copy holds a purchase the server had
recorded; reading its key throws `SecurityError`.
- The form sends nothing: 0 calls, where the audit saw 1.
- Once access returns and the page is reloaded, the old purchase comes back and "Send again" sends its original id and
  payload. The server answers "already recorded", so it is recorded once.
- Positive control: when the key is positively absent, the journal is usable.
- Reverting the repair fails the case.

## C1-M2: clearing corrupt IndexedDB data while a readable old copy waits

**Defect.** With a malformed IndexedDB record, the old copy could not be moved, which was correct, and the journal reported
unreadable data. But the "clear" button then set the page to "ok / 0 unreadable" without reading anything. The readable old
copy stayed stranded, and a fresh submission id was accepted.

**Repair** (`web/src/entryForms.tsx`).
1. After the clear, the journal is read again.
2. While it is re-read, the forms stay as they are with new entries paused.
3. The re-read moves the old copy, which is possible now that the corrupt record is gone.
4. The page takes the status exactly as read, and a restored entry replaces an entry not yet sent. Its submission id differs,
   so the form is rebuilt from its frozen payload.
5. If the re-read fails or finds unreadable data, entries stay blocked.

**Regressions** (same file).
- After the clear, no new purchase is offered (0 calls, where the audit saw 1), and the old purchase is finished under its
  original id, recorded once.
- If moving the old copy fails after the clear, new entries stay paused and the old key is kept.
- Reverting the repair fails both cases.
- Final-review follow-ups:
  - while the re-read waits, nothing is sent, even by a programmatic submit, and typed values are kept;
  - a re-read that finds unreadable data keeps entries paused until that is cleared too;
  - a re-read that began before an entry was answered or discarded in this page no longer brings it back (`web/src/entryForms.reread.test.tsx`, which failed first).

## D1: the deflated Sharpe ratio without a measurable spread of trial Sharpes

**Defect.** In `src/egxlab/research/runner.py`, the guard that withholds DSR when fewer than two valid trial Sharpes exist only
applied when `search_accounting` was given. A direct run therefore reported an undeflated probabilistic Sharpe ratio as DSR,
with the unmeasurable variance written as `0.0`. The audit's plain run gave DSR `0.8149586628066757`, equal to PSR against
zero.

**Repair.**
- The guard applies whether `search_accounting` is absent, empty or populated.
- With fewer than two valid trial Sharpes, `var_trial_sharpes` is `None`, flagged by `var_trial_sharpes_unavailable = 1.0`.
  It is never written as `0.0`.
- DSR is withheld (`dsr = None`, `dsr_unavailable_few_trials = 1.0`), and the `deflated_sharpe_prob` gate fails, because a
  missing metric never passes.
- An estimated variance, even exactly 0, keeps its value with the flag at 0.
- Unchanged: trial counting, the research-end filter, holdout access, cost stress, the other gates, and the 0.90 threshold.

**Regressions** (`tests/invariants/test_dsr_insufficient_trials.py`, 12 cases, written first by a Sonnet worker; all failed
before the fix, the absent and empty accounting cases with the audit's exact value). The cases cover:
- one variant with absent, empty, populated-without-Sharpes, and non-finite-Sharpes accounting;
- failed variants in the same run, and failed attempts from an earlier run (counted, no Sharpe);
- positive controls: two variants, two accounting Sharpes, and an estimated zero variance kept;
- a spy confirming the runner never deflates with an invented variance;
- the campaign path, which records unavailable or estimated variance.

Each case checks the stored gate result and a re-evaluation with `evaluate_gates`. The lead re-checked by reverting the guard
to depend on `search_accounting` again: 5 of 22 cases failed (absent accounting, empty accounting, both failed-attempt cases,
and the invented-variance spy). The worker checked every consumer of these metrics (the UI, findings, evidence allowlist,
memory, loop, registry, workflow and CLI): each already shows `None` as not available, so no consumer was changed.

## Browser evidence: scope corrected, and the committed-purchase case demonstrated

The two-window run of the C1 repair (`docs/evidence/repairs_411a8ff/`) showed different things for its two entries.
- **The deposit:** lost-response recovery. It committed and only its answer was withheld.
- **The purchase:** recovery of a refused send. Its first send was refused by the server's single-writer lock, nothing was
  saved, and it was recorded on the resend.

That evidence now says so.

**A committed-purchase lost-response case is demonstrated here** (`purchase_lost_response_browser.json`), on this repair's code as it stood at the time of the run, the code committed with this file except two small follow-ups from the final review to the re-read after a clear, a path this case does not use.
Setup: one tab of the built-in Chromium browser, a fresh synthetic demo home, 127.0.0.1:8778. A test-only wrapper withheld only
a successful answer.
1. The purchase (BUY 10 FXB at EGP 5, fees 2) committed: the withheld answer was "Recorded BUY fill: own:fill:7c068fc3…", and
   the ledger listed it.
2. The page showed "outcome is unknown", and the journal held the original id `f8000779…`.
3. After an actual reload, the entry came back locked with its values.
4. "Send again" sent the identical request under the original id. The server answered "Already recorded (same submission) …
   Nothing was duplicated", and the journal record was deleted.
5. Recount with the ledger code: **1 purchase event, 10 FXB shares, 1 submission record.**

## Reviews and checks

See `docs/IMPLEMENTATION_LOG.md` (entry of 8 October, "repairs after the review of 63183a8") for the independent final review,
and `verification.json` for the exact counts of the final checks.
