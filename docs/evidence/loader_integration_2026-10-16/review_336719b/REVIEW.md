# Independent review: commit 336719b (parent 51a0a37), EGX Quant Lab loader integration

Reviewer: egx-reviewer (Opus), read-only. Code was run only on `git archive 336719b` in `review_336719b/tree`, with
PYTHONPATH set to that tree's `src` (`egxlab.__file__` was checked and pointed there). Probes:
`tree/tests/unit/test_zz_review_probe.py` and `test_zz_review_probe2.py`. Nothing in the repository, the collector, v4 or
`data/` was written.

Tests run on the commit tree:
- the 4 new test files plus `test_collection_adapter.py`: **164 passed**;
- `tests/invariants/test_model_attempt_accounting.py` plus `test_store_marketdata.py`: **34 passed**;
- the probes: **5 passed** (they are written to print what they observe).

The full suite was not run.

## Findings

### HIGH-1: CROSS_SOURCE_CONFLICT does not quarantine the candidate's lineage, so returns are still served across the conflict (CONFIRMED)

**Where:**
- `src/egxlab/staging/candidate_integration.py:316-321`: the issue is scoped to `series_ids=[cand, peer]`;
- `src/egxlab/staging/core.py:217-220`: `issue_applies` matches the exact series id only;
- `src/egxlab/staging/candidate_integration.py:204-213`: `_verify_one` stages a derivative with a NEW series id;
- `src/egxlab/staging/price_candidate.py:409-425`: `research_returns` never checks `is_current`;
- `src/egxlab/api/staging_view.py` `candidate()`: it lists `candidate_status` histories with `current_only=False` and calls
  `research_returns` for any of them.

**Scenario A (the documented command order: import, verify-raw, reconcile).**
1. `verify-raw` stages the derivative D1, and the trial series S0 is superseded.
2. `reconcile` finds a close that differs from the EGX_PUBLIC_BETA peer P. It records CONFLICT and a BLOCKING issue scoped
   to `[D1, P]`.
3. Through the real API (`POST /api/v1/actions/candidate` for each step), `GET /api/v1/staging/candidates/{S0}` serves
   **6 non-null returns** with `returns_refused=None`. S0 shows `issues []`, and its bars are identical to D1's.
4. D1 is correctly refused.

**Scenario B (reconcile before verify-raw).**
1. The CONFLICT is scoped to `[S0, P]`.
2. `verify-raw` then stages D1, which becomes current.
3. `research_returns(D1)` serves **6 returns**, and `candidate_status` shows `issues []` for D1.
4. The peer stays blocked.

The same gap exists in reverse on the peer side: a later re-derivation of the peer escapes the scoped issue.

**Effect:** the claim "conflicts quarantine BOTH series" and the claim "BLOCKING issues still veto" are false along the
derivation lineage. The quarantined values stay reachable through the isolated diagnostic and the API. The matrix still says
NOT_SUITABLE, because there is no basis determination.

**Smallest fix:**
1. `research_returns` refuses a non-current series (`is_current`).
2. When `_verify_one` stages a derivative, it refuses (or carries the issue over) if any BLOCKING issue applies to
   `verifies_series`. Equivalently, `research_returns` treats issues scoped to `derivation.verifies_series` as applying.
3. Add a regression test for each order.

### LOW-2: a nested `tx()` hides the original error when SQLite has already rolled back the whole transaction (CONFIRMED)

**Where:** `src/egxlab/db/store.py:139-141` (`ROLLBACK TO`/`RELEASE`) and `:151-152` (`ROLLBACK`).

**Scenario:** an interrupt (SQLITE_INTERRUPT) inside a nested block makes SQLite roll back the entire transaction
automatically.
- `ROLLBACK TO egx_tx_1` raises "no such savepoint".
- The outer `ROLLBACK` then raises "cannot rollback - no transaction is active".
- The caller sees that second error, and the real cause (`interrupted`) survives only two links down the `__context__`
  chain.
- Atomicity is preserved. `_tx_depth` returns to 0 and the handle stays usable (probe).

**Fix:** guard both rollback paths with `if self.conn.in_transaction:`.

### LOW-3: `verify_raw_evidence` has no destination guard, so a review home inside the collector root writes into the collector (CONFIRMED)

**Where:** `src/egxlab/staging/candidate_integration.py:163,194`, plus the CLI and API checks, which only test
"not equal to the configured home".

**Scenario:** with `--review-home <collector>/review_inside`, `verify-raw` writes
`review_inside/candidate_evidence/blobs/..bin` under the collector root (probe). `Store.open` there also creates the
database.

**Fix:** call `collector_bridge._guard_destination(home, base, ())` (as `import_collector` does) before the snapshot, or
refuse when the home is inside `base`.

### INFO-4: the evidence blob is written inside the database transaction and is not rolled back (PLAUSIBLE)

**Where:** `_verify_one` calls `_materialise_blob` inside `with store.tx()`.

**Effect:** a later failure in the batch leaves an orphan content-addressed blob in `candidate_evidence/`. It is harmless
and re-verifiable.

### INFO-5: a capture folder missing from the manifest counts as a contradiction, and the attempt's ISIN is not checked (PLAUSIBLE)

**Missing folder:**
- When `attempts_for_folder == 0`, `_manifest_checks` returns ok=False, so the status is PROVENANCE_MISMATCH and a
  BLOCKING issue opens.
- This is missing evidence, but it is treated as a contradiction: it fails closed, though the wording "missing evidence
  leaves it unset" undersells it.

**ISIN:**
- The manifest attempt's symbol or ISIN is not compared.
- Identity relies on the payload's `isinCode`. In `collection.expected_from_raw`, a record without `isin` is accepted for
  any ISIN.
- The identity gate is not cleared by `raw_verified`, so this is informational.

### INFO-6: reconciliation compares only shared sessions (PLAUSIBLE)

A session present in one source and missing from the other, inside the overlap range, is neither reported nor counted.
IDENTICAL means "equal where both have a bar".

### INFO-7: `_tx_depth` is kept per Store instance, not per thread (PLAUSIBLE, no current route affected)

**Risk:** if two threads ever shared one writable Store, the second thread's `tx()` would silently become a savepoint
inside the first thread's transaction. Before this commit it raised.

**Current routes:** the API opens a fresh Store per write (`_with_writer`), and GET routes use `open_readonly`.

## Checks with no defect found

**Store.tx() callers:**
- An AST scan of all 62 `with *.tx()` blocks in `src` found no `try` inside any of them.
- No helper called inside those blocks opens its own `tx()`, so nothing nested before this commit and no caller changes
  behaviour.
- `migrate`/`executescript` runs only in `Store.open`, outside `tx()`.
- A foreign transaction is refused (test).
- `agents/attempts.reserve` still refuses inside an open transaction (invariant test passes; a savepoint keeps
  `in_transaction` True).
- `_tx_depth` resets after exceptions and after a garbage-collected, abandoned generator (probe).
- A read-only store raises before any state change.

**isin_event_dates:** it is a verbatim move of the old inline code.

**parse_raw_payload:** it is a pure extraction (`c.source` became a parameter); the collection adapter tests pass.

**Matrix after verification:** the candidate stays NOT_SUITABLE, because `basis_status` is absent and the basis is UNKNOWN.
Admission keeps `BASIS:UNKNOWN`.

**Provenance clarification:**
- The v4 `HASH_MANIFEST.json` sha256 is dc143aa5… (equal to the pinned value), and its field `service_git_base_checkpoint`
  is "6952d8c".
- The reviewed checkpoint 7c2f83030a9a… comes from the CLI argument.
- The code only reads files: the tar is read with `extractfile` in memory.

**Panel:** the panel shows a null volume as "missing" (`candidates.tsx:117`). Web tests were not run.

## Claims

| # | Claim | Verdict |
|---|-------|---------|
| 1 | Store.tx re-entrant, savepoints, no foreign join, no caller change, attempts refusal | CONFIRMED (LOW-2 error masking; INFO-7 threads) |
| 2 | import_candidates all-or-nothing, earlier batch untouched, retry = clean, repeat no-op, verified_successor | CONFIRMED (tests run plus code read; verified_successor matches only `verifies_series == s.series_id`, so a different candidate is not hidden) |
| 3 | One mask policy; union of masks; BLOCKING vetoes; diagnostic is not an admission | PARTLY: masks and the matrix are CONFIRMED; the BLOCKING veto fails along the lineage (HIGH-1) |
| 4 | verify_raw_evidence: bridge-only reads, exact linkage, two-way parse, nothing set when evidence is missing, BLOCKING on contradiction, no gate cleared beyond RAW/PARSE, parse extraction identical | PARTLY: routes, conditions, gates and parse are CONFIRMED; no destination guard (LOW-3); INFO-5 |
| 5 | reconcile_sources: exact decimals, NULL vs zero, compatibility, conflicts quarantine both, identical pairs get lineage only | PARTLY: comparison CONFIRMED; the quarantine does not cover derivatives or superseded series (HIGH-1) |
| 6 | Provenance clarification: v4 not rewritten; base 6952d8c vs reviewed 7c2f830 | CONFIRMED |
| 7 | API/UI write guards; GET read-only, no OHLC; no recommendation/order/backtest route; null volume shown as missing | PARTLY: guards, read-only GET routes and close-only output are CONFIRMED by tests and reading; the GET detail serves returns of a superseded series under conflict (HIGH-1); panel CONFIRMED by reading only |

Tool calls: 25.
