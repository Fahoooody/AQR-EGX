# Price-candidate loader: repairs and integration (2026-10-16)

Starting point: the isolated COMI/INFI trial (clone `AQR-EGX-TRIAL-price-loader-v4-20261016`, branch
`trial/price-loader-v4-comi-infi`, base `51a0a37`): `price_candidate.py` and its 60 tests, copied unchanged
(sha256 `6f079c70...a23a7b` and `ae617196...2232aa`), then repaired here. The trial clone and its home are untouched.

Independent director review (`review_loader_trial_v4_20261016/REVIEW.md`, read only) reproduced two residual
boundaries. Both were reproduced again here as failing tests before the fix (14 of the 18 new integration tests
failed), and the reviewer's own probe (copied into scratch and pointed at the repaired source, `reviewer_probe_adapted.py`)
now reports `reviewer_probe_after_fix.json`:

| Boundary | Before (reviewer) | After |
|---|---|---|
| Second-history write error | series/bars/observations `[1, 8, 1]` survive | `[0, 0, 0]`; selections and occurrences 0 |
| SPLIT carried by another source on 2026-01-06 | return `-0.01886...` served | withheld, reason `provider_event_mask` |

## What changed
- `Store.tx()` is re-entrant: a nested block is a SAVEPOINT, nothing is visible or durable until the outermost commit,
  a transaction the handle did not open is never joined, and the model-attempt journal still refuses to reserve inside
  an open transaction. `import_candidates` is one transaction for every history's series, bars, occurrence, current
  selection and observation. Tests: injected write error, observation error, reader visibility (0 rows seen mid-batch),
  retry equals a clean import, an earlier committed history unchanged, repeat writes nothing, and a real subprocess
  killed with `os._exit` mid-batch leaves nothing and releases the OS writer lock.
- One mask policy: `matrix.isin_event_dates` (extracted, same logic) feeds both the usage matrix and `research_returns`,
  whose masks are the package's required masks plus the matrix's event and jump masks. Tests: another source's events,
  a Friday event, duplicates, an event in a data gap (`gap_sessions` from the configured calendar), dividends as
  information, equality with the matrix's masks, ISIN-wide versus peer-scoped BLOCKING issues.
- `staging/candidate_integration.py`: application raw check through `collector_bridge.snapshot` (manifest) and
  `verify_blob` (content address), the app's own parser (`collection.parse_raw_payload`, extracted from `reparse_raw`)
  and `collection.reconcile`; a VERIFIED check stages a new current derivation with `raw_verified` and `parse_check`
  MATCH (the trial series is kept); cross-source reconciliation with exact decimals and NULL distinct from zero;
  the provenance clarification record; `candidate_status`. CLI: `egxlab staging price-candidate import|verify-raw|
  reconcile|provenance|status --review-home <home>`.
- Browser: `GET /api/v1/staging/candidates`, `GET /api/v1/staging/candidates/{id}` and
  `POST /api/v1/actions/candidate` (import / verify-raw / reconcile, token + origin, real mode and separate review home
  only); the "Candidate histories" terminal panel (Data workspace, Add panel): close-only line, NULL volume shown as
  missing, withheld returns with reasons, package versus application per-use decisions, lineage, verification and the
  provenance statement. Worker: Sonnet (requested `sonnet`, general-purpose agent with the egx-implementer rules).

## Real run (`real_run.json`, driver `drive.py`; new home `data/research_home_v11_candidate_20261016`, git-ignored)
- `staging import-collection`: 189 captures, 1938 series (161 histories).
- Candidate import: COMI 707, INFI 709; repeat: 0 new, 2 unchanged.
- Application raw check: both VERIFIED; app re-parse MATCH 707/707 and 709/709; payloads copied to the home's
  `candidate_evidence/`. Repeat: 0 to check. Import after verification: 0 new (the verified derivative stays current).
- Reconciliation: 13 pairs (7 COMI, 6 INFI captures of `EGX_PUBLIC_BETA`), all IDENTICAL on every shared session.
  Lineage: the candidate is a second copy of the same provider evidence, not an independent confirmation.
- Provenance clarification: manifest field `service_git_base_checkpoint=6952d8c` is the historical base; reviewed
  checkpoint `7c2f83030a9a493dc9703997c7fb87c61a956aa1`; pinned `pyproject.toml` and the validator are IDENTICAL to the
  reviewed source; the builder is IDENTICAL_AFTER_CRLF_NORMALISATION (`7a71f064...` = the reviewed LF file with CRLF).
  Manifest digest `dc143aa5...bcf3` unchanged; v4 not rewritten or rebuilt.
- Collector input fingerprint identical before and after; all v4 files byte-identical before and after.
- Finding (not bypassed): this new home holds an ISIN-wide BLOCKING `DATE_CONFLICT` for COMI and INFI (a 7 Oct
  market-watch quote close differs from the history close), opened by the collection adapter. It blocks close-only
  research for every COMI/INFI series in this home, so `research_returns` is refused there.

## Still blocked (unchanged gates)
Price basis UNKNOWN (no basis determination for the candidate series), close-only fields, calendar UNVERIFIED,
staleness, no dated REAL security versions, source permission UNDECIDED, survivorship bias, no publication timestamps.
`research_close_only` stays NOT_SUITABLE for the candidate series; execution backtest DISABLED; recommendation
NOT_ADMITTED. NULL versus zero volume is still exercised only on synthetic data (the real histories have neither).

## Checks
- Focused: adapter 60 + integration 18 + candidate integration 17 + API 17 (worker) pass.
- Full suite after the `Store.tx()` change (`full_suite_after_tx_change.txt`): 1532 passed, 5 skipped, 1 warning.
- Web (worker): typecheck, `candidates.test.tsx` 8, terminal tests 44, build.
