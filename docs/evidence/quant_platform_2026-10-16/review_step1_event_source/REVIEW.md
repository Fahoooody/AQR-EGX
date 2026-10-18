# Review: step 1, event-source/1 (uncommitted on claude/egx-quant-lab-build-xrej1s, HEAD 8b7bc1d)

Reviewer: egx-reviewer (Opus), read-only. Date 2026-10-18. Scratch: this folder (`tree/` = working-tree copy, `head/` = `git archive HEAD`,
`mut/` = mutants, `probes/` = probe scripts and logs). No repository, git, data, collector or config writes.

Baseline: the scratch tree passes `test_event_source_selection.py` + `test_collection_adapter.py` (64 passed) and
`test_staging_core`, `test_collector_bridge`, `test_candidate_integration`, `test_price_candidate_integration`, `test_quant_core`,
`test_calendar_correction_2026` (97 passed). 64 + 97 = 161, which matches the worker's count.

## Findings

### F1 MEDIUM, CONFIRMED: an `instrument_type_mismatch` recorded in quality.json `flags` (not `errors`) is an acceptable event source
- Location: `src/egxlab/staging/collection.py:317` checks only `errors`. The Yahoo series' own blocking check at `:681-682` checks
  `errors + flags`.
- Scenario: a clean Yahoo capture with `{"status": "PARSED_RESEARCH_ONLY", "flags": ["instrument_type_mismatch"], "errors": []}`
  and the 2:1 split. The selection is SELECTED, the EGX series is EVENT_CONSISTENT and the matrix rates it **SUITABLE_LIMITED**. In the
  same import, the Yahoo series of that capture gets PROVIDER_INSTRUMENT_TYPE BLOCKING. So a capture whose provider identity the app
  itself treats as unresolved still establishes eligibility. Probe: `probes/test_review_probe.py::test_flag_only_type_mismatch_reaches_matrix`
  fails on the tree with `('SELECTED', 'SUITABLE_LIMITED')`.
- The spec says "errors", so the worker followed it literally. When the mismatch is in `errors`, the check is redundant: a QUARANTINED
  status is caught as quarantine, and PARSED with errors is caught as a contradiction (mutant M06 is equivalent). The `flags` route is
  the only one that escapes every guard.
- Smallest fix: use the same string as `:681`:
  `json.dumps((c.quality or {}).get("errors") or []) + json.dumps((c.quality or {}).get("flags") or [])`. Add the probe as a test.

### F2 MEDIUM, CONFIRMED: the mask union shrank (the spec says `isin_event_dates` must behave unchanged)
- Location: `collection.py:600-602` (an unresolved selection gives `event_drop_tests == []`), read by `matrix.py:87`
  (`isin_event_dates` takes ex-dates from every series' `provenance.event_drop_tests`). The function is unchanged, but its input is not.
  Diagnostic tests go to `diagnostic_event_tests`, which `isin_event_dates` does not read. For AMBIGUOUS, the acceptable candidates'
  events are recorded nowhere.
- Scenario: a quarantined Yahoo capture whose raw payload lists the 2026-09-08 split, but whose collector `events.json` does not. The same
  happens when the Yahoo capture stages no series (no rows, or every row rejected). HEAD gives
  `isin_event_dates == {'2026-09-08'}`; the tree gives `{}` (`probes/probe.py` P2, run on both trees). After that, `price_candidate.research_returns`
  (`price_candidate.py:430`) and the matrix masks no longer withhold the return across the split. Only the jump mask can still catch it.
  The new test 7 passes only because the collector `events.json` reaches the union through the Yahoo series' `provider_actions`.
- Smallest fix: keep the masks fed by every raw-verified candidate's events, separately from eligibility. For example, record
  `provenance["mask_event_dates"]` (ex-dates of all candidates' raw events, acceptable or not) and union it in
  `isin_event_dates`. Or have `isin_event_dates` also read the ex-dates in `diagnostic_event_tests`, and emit diagnostics for every
  non-selected candidate, AMBIGUOUS ones included. Add the HEAD-vs-tree probe as a regression test.

### F3 LOW, CONFIRMED: the order uses the timestamp string, not the time
- Location: `collection.py:274`, `key=(str(fetched_at_utc), capture_id)`.
- Scenario: `x = 2026-10-06T03:00:00+00:00` and `y = 2026-10-06T05:30:00+03:00` (02:30Z, the earlier one). The selection is `y`, the
  candidate order is `[x, y]`, and the conflict cutoff is taken from the wrong capture (probe P4). This is only real if the collector
  mixes offset formats. Today it appears to write UTC consistently.
- Smallest fix: sort by `(parsed UTC datetime, raw string, capture_id)`. Unparseable times are already unacceptable, so they can sort
  last.

### F4 LOW, CONFIRMED: the tests do not isolate the individual guards; six guard mutants survive the new test file
- The real code is correct. My isolated probes pass on the tree and kill each mutant. But the new tests would not catch the removal
  of any one guard, because the fixtures trip several guards at once. For example, the quarantined fixture also carries
  `instrument_type_mismatch`, and the tampered raw no longer parses.
- Surviving mutants: M01 (quarantine ignored), M07 (unrecognised quality ignored), M08 (contradictions ignored), M11 (`<=` cutoff made
  strict), M16 (unreadable fetch time accepted) and M17 (raw hash mismatch accepted while the bytes still parse).
- Smallest fix: add the six isolated cases from `probes/test_review_probe.py` (quarantine-only capture; no quality.json;
  row_count contradiction; raw with an appended byte; garbage fetched_at; event on the earlier fetch day).

### F5 INFO, CONFIRMED: the golden-id change is fully explained
- With `ADAPTER_VERSION` set back to /3 and `event_selection_sha256` removed (mutant GOLD), the test again yields the old
  `ser_bfee827f42fccbf21eca`. The change therefore comes only from the two intended identity inputs.
- The test docstring still says that GOLDEN "was produced by the code before the quote derivation". Under /4 that is no longer true. A
  structural assertion would keep the original intent: the history id with snapshots present equals the id without them.

### F6 INFO, PLAUSIBLE: the whole-record `event_selection_sha256` moves series identities often
- The record holds every candidate, including unacceptable ones and their reasons. Any new Yahoo capture of an ISIN (even a
  quarantined one) creates a new derivative of every EGX and Yahoo history series of that ISIN, and the old ones become superseded. This is
  deterministic (no volatile field) and errs toward safety. It does mean series churn on every Yahoo backfill.

### F7 INFO, PLAUSIBLE: availability (fail-closed, not unsafe)
- The conflict rule compares the full lists up to the earlier fetch date. It does not limit the comparison to the overlap of the two
  data windows. A short-range Yahoo capture that lacks an older split therefore makes the ISIN AMBIGUOUS.
- `_fetched_day` reads a timestamp without an offset in machine-local time (this predates the change).
- In `test_revised_determination...` (`test_collection_adapter.py:389-391`), the docstring now follows `collector = collector_with_events`,
  so it is a dead string expression. This has no functional effect.

## Claims

| Claim | Verdict | Evidence |
|---|---|---|
| S1 no quarantined / type-mismatched / unverified-raw / quality-unrecognised capture can make a series EVENT_CONSISTENT | **PARTLY** | Quarantined, unverified raw, unrecognised and contradictory captures are refused (isolated probes pass on the tree). Own-payload events of Yahoo series are no longer used. Yahoo series stay at det status INCONSISTENT. Quotes and candidate series carry no basis_status. `isin_event_dates` is mask-only. **F1**: a type mismatch recorded only in `flags` reaches SUITABLE_LIMITED. |
| S2 independent of folder and list order, deterministic ties | **PARTLY** | Folder reversal and list reversal give identical results (M02 and M13 killed). Ties on equal fetch times are broken by capture_id. **F3**: mixed UTC offsets are ordered by string. |
| S3 fail-closed statuses; conflict rule (Cairo cutoff, dividends excluded, exact ratio, empty vs listed) | **CONFIRMED** | M03, M04, M09 and M10 killed by the worker's tests. P3: earlier capture empty and later one listing gives AMBIGUOUS. P5: same-day event gives AMBIGUOUS; 4/"2.0" vs 2/1 agree; 2.0000001 vs 2 gives AMBIGUOUS; dividend-only gives NO_EVENTS_LISTED. P6: quarantined listing plus clean empty capture gives NO_EVENTS_LISTED. M11 is caught only by my probe (F4). M18 (dividends counted) is equivalent, because the raw parser emits no dividends and dividends have no ratio. |
| S4 recording; derivation includes the selection; ADAPTER_VERSION /4; no migration | **CONFIRMED** | Policy, status, capture id, raw sha, fetch time, candidates with reasons, and conflicts are all in provenance (test 8; M14 and M19 killed). The diff contains no migration or home edits. F6 is a note only. |
| S5 edited tests preserve their purpose; golden change justified; nothing weakened | **CONFIRMED** (with notes) | Clean Yahoo captures keep the contradicted-basis and quarantined-EGX tests discriminating. Param B changes value with the same purpose. The golden change is explained (F5). The docstring nits are in F5 and F7. |
| S6 other readers of event_source / basis_status changed silently | **PARTLY** | Other readers: `matrix.py` (reason text, tested by M15) and `close_only_profile.py` (passes values through). No reader branches on ROUTE_INFERRED. **F2**: `isin_event_dates` lost input through `event_drop_tests`, and no test covers it. |
| Worker deviations (Fraction; unreadable fetch unacceptable; latest WITH events; whole-record hash) | **CONFIRMED acceptable** | Fraction comparison is exact. Treating an unreadable fetch as unacceptable is safe. "Latest with events" is safe, because an empty later capture conflicts with any listed event up to the earlier fetch date. The whole-record hash is deterministic (F6). |

## Mutation table (new test file `tests/unit/test_event_source_selection.py`; baseline 12 passed)

| Mutant | Change | Worker tests | Reviewer probe |
|---|---|---|---|
| M01 accept quarantined | quarantine is no longer a reason | **survived** | killed (test_quarantine_only) |
| M02 folder order | no sort | killed | |
| M03 empty list counts as SELECTED | `listing = ok` | killed | |
| M04 no conflict check | AMBIGUOUS never returned | killed | |
| M05 earliest capture | `listing[0]` | killed | |
| M06 ignore type mismatch in errors | | **survived** | survived (equivalent; see F1) |
| M07 ignore unrecognised quality | | **survived** | killed |
| M08 ignore contradictions | | **survived** | killed |
| M09 ratio ignored | | killed | |
| M10 cutoff from the later fetch | | killed | |
| M11 strict `<` cutoff | | **survived** | killed |
| M12 unacceptable events feed eligibility (old behaviour) | | killed | |
| M13 no capture_id tie-break | | killed | |
| M14 selection not in derivation | | killed | |
| M15 matrix reason without status | | killed | |
| M16 unreadable fetch accepted | | **survived** | killed |
| M17 raw hash mismatch accepted | | **survived** | killed |
| M18 dividends counted | | survived | equivalent (raw parser emits splits only) |
| M19 agreeing = selected only | | killed | |
| GOLD (adapter /3, no selection hash) | | | old golden id reproduced |

Score: 11 of 19 mutants killed by the worker's tests. 17 of 19 are killed once my probes are added; the 2 remaining are equivalent.

## Tool calls
About 24 tool calls in this review.

## Lead disposition (2026-10-18; not part of the independent report)
Implementer egx-implementer (requested sonnet); reviewer egx-reviewer (requested opus).
- F1 MEDIUM: FIXED (one shared helper checks instrument_type_mismatch in quality.json errors AND flags for both the candidate rule and the Yahoo series' own blocking issue).
- F2 MEDIUM: FIXED (provenance mask_event_dates records the event dates of every raw-verified candidate, quarantined included, for masks only; matrix.isin_event_dates includes them; eligibility never reads them).
- F3 LOW: FIXED (candidates sorted by parsed UTC fetch time, then text, then capture_id).
- F4 LOW: FIXED (isolated refusal tests, one rule per fixture).
- F5/F7 INFO: FIXED (golden-id docstring explains the collection-adapter/4 identity change; dead docstring line removed). F6 INFO noted (a new Yahoo capture re-versions an ISIN's history series: deterministic, fail-safe).

Lead verification: the reviewer's own probe file (7 tests, several failing on the reviewed code) passes on the repaired code; affected suites 171 passed (test_event_source_selection.py 21 tests, test_collection_adapter.py, test_staging_core.py, test_collector_bridge.py, test_candidate_integration.py, test_price_candidate_integration.py, test_quant_core.py, test_calendar_correction_2026.py). Comparison home v14 built from the repaired code: docs/evidence/event_source_selection_2026-10-18/.
