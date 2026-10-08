# Repair of C1 after Codex's review of `411a8ff` (8 October 2026)

Review (read only, unchanged): `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\claude_recovery_review_411a8ff_20261008`
(`AUDIT.md`, `check_journal_race.mjs`, `journal_race_reproduction.json`, `lost_journal_ledger.json`). Synthetic and demo data
only.

## The defect

The recovery journal of owner entries whose outcome is unknown was one `localStorage` key per production home. Its three
updates (save, remove, clear) each read the key, built a replacement and wrote it back, with nothing serialising two windows of
the same home. Codex forced the interleavings with the real code: two saves both returned `ok: true` but one recovery copy
was gone; removing an answered entry erased a newly saved purchase. Re-entering that purchase under a new submission id gave
2 purchases and 20 shares instead of 1 and 10.

## The repair: a transactional store

The journal now lives in **IndexedDB** (database `egx-pending-journal`, object store `journal`, one record per production
home id; the record keeps the same home/mode check as before). Every update is **one read-write transaction**:
1. it reads the record;
2. it checks it and decides synchronously;
3. it writes the replacement or deletes the record.

An update counts only once its transaction has committed (durability `strict`). The browser runs read-write transactions on
the same store one after another for all windows of the address, and each sees what the previous one committed. So no window
can replace the journal from a stale read.

- **No network inside a transaction:** nothing is awaited in it, and the request is sent only after the commit.
- **Unavailable store or timeout:** if IndexedDB cannot be used, or a transaction fails or has not finished after 10 s (it is
  then aborted, writing nothing), nothing is changed and nothing new is sent.
- **Copies kept by `411a8ff`:** a copy left in `localStorage` is moved into the store in one transaction, without duplicates,
  then its key is removed. An unreadable copy becomes unreadable data: never replayed, and cleared only by the owner.

**Why not a lock.** A first version of this repair serialised the `localStorage` updates with Web Locks. The independent review
noted that nothing in the specifications makes one window's `localStorage` write visible to the next lock holder in another
process. Chromium keeps a per-process cache that other processes update asynchronously. That version was replaced by IndexedDB
before the commit. A browser run of it the same day is not evidence for the committed code.

**In the forms:**
- **First send:**
  1. the id and payload are frozen at the click;
  2. the form is locked ("Keeping a recovery copy…");
  3. repeated clicks and programmatic submits are ignored;
  4. the request is sent only after the commit.
- **Unresolved entries:**
  - a confirmed discard has its own phase ("Discarding…"), so nothing can be resent while it is being removed;
  - the form's fields are keyed by the submission id, so a form remounted while waiting shows another window's entry when that
    one is adopted.

**Reviews.** Two short read-only reviews (Sonnet), both APPROVE with no CRITICAL or HIGH finding. The first led to the move
from Web Locks to IndexedDB and to the two form fixes above. The second found one MEDIUM: a failed move of a `411a8ff` copy
was reported as an empty, usable journal. Now the journal is unavailable until the copy has been moved, and the old key is
removed only if it has not changed since it was read; both have regressions that failed first. A closed connection is
reopened on the next use, and opening and reading the database are bounded by the same 10 s limit. No unit test exercises
the IndexedDB adapter itself (jsdom has none); it is exercised by the browser run below.

## Controlled interleavings (`web/src/pendingJournal.race.test.ts`)

Each case starts the second window's operation inside the first window's transaction, just before its write, which is the
boundary Codex used. There are no sleeps.

| Case | Result |
|---|---|
| save vs save, different kinds | both entries kept, both acknowledged |
| save vs save, same kind | the first kept; the second told about it (`other_pending`), never acknowledged and lost |
| remove vs save | the new entry kept |
| clear vs save | the new entry kept |
| each update = one transaction | 3 updates, no separate read |
| unavailable store | nothing saved, removed or cleared |
| `411a8ff` copy | moved once, even with two windows at once; an unreadable copy is never replayed; a failed move pauses new entries; an old copy changed during the move is kept and moved next time |

The same four races, written against the `411a8ff` journal, all failed: the four lost-entry assertions plus three others, 7 of 7.

**Form-level cases (`web/src/entryForms.reload.test.tsx`, last group):**
- while another window's transaction runs, nothing is sent and clicks, edits and programmatic submits are ignored; the entry is
  sent once afterwards;
- an entry another window saves meanwhile is kept, both come back after a reload, and the purchase is recorded once;
- a transaction that does not commit sends nothing and leaves the entry editable;
- nothing is resent while a discard is being removed;
- a remounted form shows the adopted entry it would resend.

**Mutation checks:** each mutation was applied to the code, the three test files were run, and the code was restored (59/59
after restoring).

| Mutation | Failures |
|---|---|
| non-atomic journal (read in one step, write the precomputed result in another) | 6 |
| send before the commit | 6 |
| no discarding phase | 1 |
| fields not keyed by the submission id | 6 |

## Two browser windows, real IndexedDB (`c1_two_windows_browser.json`)

Setup: two tabs of the desktop app's built-in browser (Chromium) on 127.0.0.1:8778, with a fresh synthetic demo home.

1. Window A held a read-write transaction on the journal store for 6 s.
2. Window B submitted a purchase (10 FXB at EGP 5, fees 2). Window A submitted a deposit (EGP 100).
3. At 99 ms both showed "Keeping a recovery copy…" and had sent nothing. B's extra click and programmatic submit were ignored.
4. A's transaction completed at 6005 ms, and A's request left at 6021 ms.
5. The journal record held **both** recovery copies.
6. Answers were withheld from both pages, so both showed "outcome is unknown". The server had recorded the deposit and refused
   the purchase with its own single-writer lock.
7. After actual reloads:
   - B restored both entries;
   - the purchase was recorded once under its original id, and the deposit answered "Already recorded … Nothing was duplicated";
   - A resending both got "Already recorded" twice;
   - the journal record was deleted.
8. Recount with the ledger code: **1 purchase event (10 FXB shares), 1 deposit event, 2 submission records.**

**What this run shows, and what it does not** (scope corrected after the review of `63183a8`). The deposit is a lost-response
recovery: it committed on its first send and only its answer was withheld. The purchase is not: its first send was refused
by the server's own single-writer lock (nothing was saved), and it was recorded on the resend after the reload. So this run
demonstrates the cross-window serialisation, lost-response recovery for the deposit, and recovery of a refused purchase.
A purchase that commits and loses only its successful response was demonstrated separately, on the code of the next
repair: `docs/evidence/repairs_63183a8/purchase_lost_response_browser.json` (1 purchase event, 10 shares, resent under its
original id).

Counts of the final checks: `verification.json`.
