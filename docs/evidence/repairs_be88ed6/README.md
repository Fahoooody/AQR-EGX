# Repairs after Codex's review of `be88ed6` (8 October 2026)

Review (read only, unchanged): `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\claude_repairs_review_be88ed6_20261008`
(`AUDIT.md`, `reload_counterexample.json`, `reload_ledger_reproduction.json`, `audit-tests/audit.reload.test.tsx`).
Everything here uses synthetic or demo data only.

## R1: a committed entry whose response was lost, then a page reload

**Before** (review, at `be88ed6`): a fresh page forgot the submission; re-entering the same purchase sent a new submission id;
replayed through the real entry code: 2 events, 20 shares instead of 10.

**Repair.** `web/src/pendingJournal.ts` keeps each entry (kind, submission id, exact payload, form values; never the session
token) in the browser's site storage under the production home id before its first send, and nothing is sent if that copy
cannot be written and read back. After a reload it comes back unresolved; "Send again (safe)" resends the original. It is
removed only when the entry code has answered for that submission, or after an explicit, confirmed discard. Unreadable data
(corrupt, another home's or mode's, an unknown shape) is never replayed and pauses new entries until the owner clears it
after checking their records. A first send rejected before the entry code (HTTP 400/403/413/415/422) is "not recorded"; any
error on a resend keeps the entry unresolved, because the earlier send may have been recorded.

**After: an actual page reload against a real server** (`r1_reload_browser.json`, `r1_after_reload_restored.jpg`): a fresh
demo home on 127.0.0.1:8777 in the desktop app's built-in browser. A test-only `fetch` wrapper let the first purchase (BUY 10
FXB at EGP 5, fees EGP 2) reach the server, which recorded it, and kept the answer from the page. The page showed "outcome is
unknown"; the journal held the original id and payload, without the token. After `location.reload()` (the wrapper gone) the
entry came back unresolved and locked with its values; "Send again (safe)" sent the identical request and the server answered
"Already recorded (same submission) … Nothing was duplicated". Recount with the ledger code: **1 event, 10 shares**, 1
submission record; the journal empty. A deliberate identical purchase through "Record another entry" then went out under a new
id and became a second event (20 shares, 2 records), as intended.

**Regressions** (each failed first): `web/src/entryForms.reload.test.tsx`
- the review's counterexample turned around: committed send, lost response, reload, resend: 1 recorded submission;
- the token is never stored;
- a deliberate new identical trade gets a new id;
- an unresolved entry cannot be replaced by a new one, and discarding it needs a confirmation;
- another window's unresolved entry is shown instead of being overwritten;
- a correction recovers after a reload although its target has disappeared;
- another home or mode is never shown or replayed;
- a copy whose inner home or mode disagrees with its key is not replayed;
- an unwritable store sends nothing;
- an unreadable store sends nothing;
- corrupt data pauses new entries until cleared;
- a first-send 422 is not recorded;
- a resend 403 stays unresolved.

Also: both portfolio views' wording (`web/src/entryForms.test.tsx`), and the server contract the repair relies on
(`tests/unit/test_owner_entries.py`: the review's payload resent under its original id = 1 event and 10 shares; under a new
id = a deliberate second entry). The server was already correct; those two cases pin it, they did not fail first.

## R2: the desktop shortcut and the launcher's data-folder options

`scripts/install_app_shortcut.ps1` forwards `-Mode`, `-HomeDir`, `-Port`, `-StagingHome`, `-BridgeHome`, `-CollectorRoot`
(folder values quoted; unsafe values, relative folders and unknown options refused before anything is written), takes `-Name`,
and replaces an existing file only if it is a shortcut this installer made for this folder. `tests/unit/test_app_shortcut_installer.py`
(59 cases under Windows PowerShell 5.1 and 7, temporary destinations, a stub Python) includes an end-to-end check that the
shortcut's command line delivers each folder value unchanged through `egx_app.cmd`/`egx_app.ps1`. Written by a Sonnet
worker; reviewed and rerun by the lead. Not exercised: an Explorer double-click on the generated shortcut.

## Independent financial-boundary review of R1

A read-only `code-reviewer` (Sonnet) approved the repair with no CRITICAL or HIGH finding and ran the entry tests itself. Its
LOW findings were handled before the commit: writes now name the production home they belong to and are refused before
sending when the service at this address serves another home; the wording mentions private windows and cleared site data; a
service without a home id is reported as out of date instead of leaving the form waiting; a restored entry shows the values of
its frozen payload, so what is shown is what is resent; the paths it named as untested are pinned. Not changed: the journal
update is not atomic across two windows of the same home (a race of microseconds). Details: `docs/IMPLEMENTATION_LOG.md`.
(Later note: that race was reproduced by Codex at `411a8ff` and the "microseconds" wording was unmeasured; it is fixed by the C1 repair, `docs/evidence/repairs_411a8ff/`.)

Counts of the final checks: `verification.json`.
