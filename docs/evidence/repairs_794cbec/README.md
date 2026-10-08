# Repair of C1-M3 after Codex's review of `794cbec` (8 October 2026)

Review (read only, unchanged): `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\claude_repair_review_794cbec_20261008`
(`AUDIT.md`, `auditMigration.test.tsx`, `frontend_audit_regressions.json`, `candidate_guard_regressions.json`). Codex verified
the earlier C1-M1, C1-M2 and D1 repairs; they stay closed. Synthetic data only.

## The residual

New entries were paused visually while unreadable journal data was present (`journal.unreadable > 0`), but the first-submit
handler checked only the journal's status. The "clear unreadable data" handler switches the page to "re-reading" only after
its own transaction has committed. A submit dispatched during that transaction therefore saw `ok` and queued a fresh entry
behind the clear, before the old copy could be moved and restored. The audit's synthetic transport recorded a second
submission for the same intended purchase. Under migration, the old entry could then stay hidden as unreadable data. The
ordinary submit button was disabled throughout: this was a programmatic-submit counterexample, not an ordinary click.

## The repair (`web/src/entryForms.tsx`)

The first-submit guard now also refuses a new entry while unreadable data is present:
`if (journal.status === "rereading" || journal.unreadable > 0) return;`

It sits after the existing branch that resends an already unresolved entry under its own submission id, so safe same-id
retries are unchanged. Nothing else changed: the transactions, the restoration of the original payload, and the keeping of
typed drafts across a re-read.

## Regression (`web/src/entryForms.migration.test.tsx`, last case: the audit's scenario, deterministic)

Setup: a valid old copy (`411a8ff` format) holds a purchase the synthetic server had already recorded, and the current
IndexedDB record is corrupt. The owner types the same purchase.

A `fireEvent.submit` is dispatched exactly inside the clear transaction, just before its write, with no sleeps. The case then
requires:
- no fresh send (0 calls, where the audit's transport recorded a second submission);
- the journal holds only the old id;
- the old purchase is restored, and resent under its original id and payload, and recorded once.

Before the fix the case failed, because the old purchase was never restored. A second case
(`web/src/entryForms.reread.test.tsx`) pins the placement of the guard: while unreadable data waits to be cleared, an already
unresolved entry can still be sent again under its own id.

Reversal checks:
- dropping the unreadable check fails the C1-M3 case;
- moving the guard above the resend branch fails the same-id case;
- restored: 9 of 9 in the two files.

## Checks

- Frontend: `npm run typecheck` exit 0; Vitest 15 files, **125 passed**; `npm run build` exit 0.
- Python: no Python file changed, so the full suite was not rerun. Its latest count is from `794cbec`'s tree: 970 collected,
  968 passed, 0 failed, 2 skipped.

Software checks only: investment validation remains NOT VALIDATED.
