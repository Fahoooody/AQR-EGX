# Corporate-action evidence intake: capture lineage, count semantics, hazards and backlog (2026-10-18)

This is a documentation-only intake of external, read-only research into ARAB.CA corporate-action conflict windows
(BL_001-BL_003) and the related windows of ASPI, CFGH, ETEL and TMGH.
- **No change.** No application or engine behaviour, data, calendar, quarantine, admission, mask or price changed.
- **Not validated.** Nothing here is real-data or investment validation.
- **Routing.** Code mapping was done by `egx-implementer` (requested model sonnet, read-only). Notes are outside the
  repo in the side-session notes folder (`ca_code_map.md`); the Opus lead verified the cited lines. The independent
  review is recorded with the commit.

## 1. Sources (external, read only) and their verification
| Input | Path (under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\`) | Status |
|---|---|---|
| Producer summary and handoff | `ca_capture_provenance_reconciliation_20261018\SUMMARY.md`, `CLAUDE_HANDOFF.md`, `CAPTURE_LINEAGE.csv`, `CHECK_RESULTS.json`, `HASH_MANIFEST.csv` | producer claims; qualified below |
| Independent lead check | `review_ca_provenance_reconciliation_20261018\REVIEW.md`, `CHECKS.json` | **all 32 records in `HASH_MANIFEST.csv` match size and SHA-256**, re-hashed by that review |
| Earlier review | `review_ca_r4_completion_20261018\REVIEW.md` | 26 r4 manifest records match (that review) |

**Hashes the conclusions rest on.** These are copied from `HASH_MANIFEST.csv`. The 2026-10-18 lead check verified them;
this session did not re-hash them, because the collector is protected and is read only through the app.

| File | SHA-256 |
|---|---|
| EGX ARAB capture `20261006T035532336304Z_26` `rows.csv` | `93522a225e880e3a5f0f7af97195b4f88e23a35169ab09d39d44af8cd227e2d7` |
| EGX ARAB capture `20261017T173023444025Z_217` `rows.csv` | `975f897d7d55cec4fbf2b7b82a153445e9e4d3fe493c2950547e94845d39486d` |
| Yahoo ARAB capture `20261006T035514212385Z_16` `rows.csv` | `c82c48169eec984d2507cf5f6d8dae45388e0e95025e7a8f5a1bf0e4422a5af0` |
| `ca_evidence_r3_20261017\work\window_ratios.csv` | `26064c5e02306dc6ad7bbbe789e0d9c87fd5d63b27bc783b77040003e471b336` |
| `ca_conflict_evidence_20261017\work\window_detail.csv` | `806609505c4198640f8e3d78e18cdf346d2a9428c6dadf56ac939412721372ff` |
| `ca_evidence_r4_completion_20261018\CLAUDE_INTAKE.md` | `510cf55ae134b6969928ccaef5fe48a5e7ddf98952955a30d8814242d9f4886c` |
| `MISSING_DATA_BACKLOG_v2_20261010.csv` | `e27cb7aa423322f64a5fb486e7596c12505a246ae511dbf774e7caa34d2e4e37` |

The other captures (ASPI, CFGH, ETEL, TMGH; EGX and Yahoo) are listed with their hashes in `CAPTURE_LINEAGE.csv` and
`HASH_MANIFEST.csv`.

## 2. Capture lineage and resolved count semantics (accepted, with limits)
- **Two ARAB EGX vintages.** The two derived tables cite different EGX captures:
  - `window_ratios.csv` cites `20261006T035532336304Z_26` (2026-10-06);
  - `window_detail.csv` cites `20261017T173023444025Z_217` (2026-10-17).

  The producer attributes this to the external scripts' capture selection (`dirs[-1]`); the independent check confirms
  the overlap figures below, not the cause.
  - Each capture has **706 rows**: **698** shared security/date keys and **8** dates unique to each.
  - On every shared key, close, volume, currency and basis are identical.
  - All three ARAB windows lie inside the overlap.
- **Diagnostics identical between the vintages.** The affected window calculations give the same values under either
  capture.
  - That supports the invariance of this arithmetic only.
  - It establishes no earlier classification, corporate-action explanation, legal date, permission or admission.
- **Ratios are rounded descriptions, not factors.** 6.0000, 1.4547 and 1.2954 summarise ranges. EGX/Yahoo ranges over
  each window (50-digit Decimal, lead check):
  - BL_001: 6 to 6.0000111606…;
  - BL_002: 1.4546769639… to 1.4546812378…;
  - BL_003: 1.2953575154… to 1.2953596837….

  The ratios are not constant within a window. The BL_003 residual stays open, and no tolerance may be widened.
- **`parsed_row_count`.** It counts rows whose `record_status` is `PARSED_RESEARCH_ONLY`. Quarantined rows still exist in
  `rows.csv`: the Yahoo ARAB capture has 2,450 rows, all QUARANTINED because of `instrument_type_mismatch` (Yahoo says
  `MUTUALFUND`), so `parsed_row_count` is 0.
- **`PARSED_RESEARCH_ONLY` is an ingest row status.** It is not production admission and not an investable record.
  Identity and basis can remain unknown even where numbers can be computed.
- **Writer path.** The current collector parser and writer explain the saved artifacts. They do not conclusively
  exclude a later rewrite or an alternate execution, which only contemporaneous logs or a pinned code/output lineage
  would prove.

## 3. Numerical diagnostics vs event evidence vs admission
| Layer | What it is | What it can establish | What it cannot |
|---|---|---|---|
| Numerical diagnostic | ratio or difference between two price series over a window (external scripts; in this lab, `event_drop_tests` and `candidate_integration.compare_pair`) | that two series differ by about a stated range on stated dates | a factor, an ex-date, the cause, or that an action occurred |
| Event evidence | a dated, sourced statement that an action occurred (issuer or EGX notice; provider event lists only as leads) | that an action of a given type and terms was published, by a stated time | its effect on any particular series, unless tested against that series |
| Admission | the lab's gates (`staging/core.py:admission_report`, `staging/matrix.py`) | eligibility for research or recommendation under the gates in force | investment value |

Research diagnostics never set admission, masks or prices in this lab. Provider events are never applied to prices,
but they are not inert. They widen masks and can raise `BASIS_CONTRADICTED`. A DROP_SEEN against them is also what
makes a series EVENT_CONSISTENT, which `matrix.py:134` requires for close-only research (`staging/collection.py:186-247`,
`staging/matrix.py:isin_event_dates`). See section 5, item 2.

## 4. Hazards established by the research (not shown to be current defects)
- **Look-ahead in register links.** ARAB action 223317 has EFFECTIVE_DATE 2026-04-01 and cites announcement 4154382,
  published 2026-07-01 (`DT 20260701114602`). Backdating that link to the effective date would leak future knowledge.
  - **Not a current defect:** this lab ingests no corporate-action register (section 5).
  - **Insufficient fix on its own:** a publication cutoff is necessary but does not reconstruct the historical
    contents of a mutable register; that needs vintaged captures of the register.
- **Field semantics vary by action type.** For example, `SPLIT_FACTOR = 0` on non-split actions is an unresolved
  sentinel, not a no-op.
- **Counts across vintages.**
  - ETEL: 133 unique captured IDs equal the advertised 133, but pages span vintages. That is coverage of the captured
    page set, not an atomic snapshot.
  - ARAB: 131 unique captured IDs against 132 advertised later. One record is unidentified.

## 5. Current code map (verified file and line references, HEAD `40e9fb8`)
**Observed in the code**
1. **Collection import stages every capture.** `staging/collection.py:94 iter_captures` and `import_collection` (`:729`)
   stage each capture as its own immutable series. The series id hashes the raw sha and derivation (`core.py:76-81`,
   `collection.py:535-543`). There is no "latest directory" selection, so the external defect does not exist here.
2. **Provider events depend on folder order.** At `collection.py:748-753`, the first raw-verified Yahoo capture per ISIN,
   in folder order, supplies the event list used to test EGX histories (`setdefault`). That capture's quality state is
   not consulted, so a QUARANTINED Yahoo capture can supply events. **This is not fail-closed.**
   - `basis_from_tests` (`:235-247`) returns EVENT_CONSISTENT only after a DROP_SEEN against that list, and the matrix
     requires EVENT_CONSISTENT for SUITABLE_LIMITED (`matrix.py:134`). Folder order can therefore decide research
     eligibility, and can skip a later capture's event that would have contradicted the series. Masks still take the
     union of all events (`matrix.isin_event_dates`).
   - `event_source` (`:550`) records a label, not which capture supplied the events.
   - All 21 SUITABLE_LIMITED ISINs in research home v12 rest on this choice. For ARAB the only Yahoo capture in the
     external evidence is QUARANTINED (`instrument_type_mismatch`); that it supplied ARAB's event is plausible, not
     verified.
   - This is an observed design gap in a gate input (reported by the independent review, F1), not proof that any
     current status is wrong.
3. **Tie-break between vintages.** `quant/panel.py:284-285 staged_panel` picks among SUITABLE_LIMITED rows by
   (`last_session`, EGX route, `n_rows`). On a tie, the order comes from `core.py:210`, which orders by source and
   symbol only, so the order between vintages is unspecified. No test pins it.
   - `core.py:381-388 admission_report` is deterministic up to the same ties.
4. **No caller can pin a series or capture for an engine panel.** `quant/workbench.py:211-214` accepts `isins` only.
   - Panel provenance (`panel.py:315`) records the `series_id`, but not `capture_id` or `raw_sha256` (both are
     recoverable through the series payload, `collection.py:401-409, 545-551`).
   - The price-candidate path is pinned (`price_candidate.py:229-231`; `research_returns(series_id)` at `:409`).
5. **Quarantine is enforced by issues, not by dropping rows.** Quarantined rows are staged as flagged bars
   (`collection.py:63, 503-505`).
   - BLOCKING issues (COLLECTOR_QUARANTINE, QUALITY_INCONSISTENT, QUALITY_STATE_UNRECOGNISED, PROVIDER_INSTRUMENT_TYPE)
     make the series NOT_SUITABLE (`matrix.py:121-122, 150`), and `staged_panel`, `research_returns` (`:425-427`) and
     admission (`core.py:424`) refuse it.
   - `core.bars_of` returns flagged bars unconditionally. Every in-repo reader checks issues first, but a new reader
     must too.
   - Pinned by `test_collection_adapter.py::test_quarantined_egx_history_is_not_research_suitable`,
     `::test_capture_level_quarantine_and_contradictory_quality_block_research` and
     `test_collector_bridge.py::test_a_quarantined_capture_stays_quarantined_and_nothing_becomes_eligible_for_backtest_or_recommendation`.
6. **Corporate actions as built.** No EGX register, announcement id, action-to-announcement link or `SPLIT_FACTOR` exists
   in `src/egxlab`.
   - `contracts.CorporateAction` carries `announced_at` and validates record and payment dates against the ex-date. It
     rejects a zero or missing ratio for share-changing types (`contracts.py`, `_shape`).
   - The interval replay (`execution/definition.py:270-300, 360-385`) and the ledger apply an action at its ex-date, as
     portfolio accounting. One qualification: the research runner loads every stored corporate action without an
     announcement- or record-time cutoff (`research/runner.py:203`), and the replay cancels orders and marks a security
     untradable at the ex-date using the action's current verification state (`definition.py:366-377`). With
     owner-entered or DEMO actions this matters little; with ingested registers it would (backlog item 5). Unverified share-changing actions, multiple
     actions on one day and unsupported types make the security untradable, with orders cancelled
     (`UNSUPPORTED_ACTION_ADJUSTMENT`).
   - Provider events carry no publication time and are never applied to prices.
7. **Point-in-time.** `marketdata.bars_asof` compares knowledge instants exactly
   (`test_store_marketdata.py::test_revision_is_new_version_and_asof_respects_knowledge_time`). Staged histories are
   documented as not point-in-time (`quant/panel.py:12-14`).
8. **No in-repo equivalent of the external window-ratio scripts.** The nearest is
   `staging/candidate_integration.py:compare_pair` and `reconcile_sources`, which compare exact closes on shared
   sessions between current series, selected by `is_current`.

**Future requirements (no current code path; not defects).** Register ingestion with publication and vintage
provenance; per-type field semantics; pinned series in engine panels; a deterministic vintage tie-break; a two-source
window diagnostic.

## 6. Resolved and open questions
**Resolved** (within the stated limits):
- the cause of the capture-ID discrepancy;
- row-level invariance on the 698 shared keys;
- identical window arithmetic under both vintages;
- `parsed_row_count` = 0 with a non-empty `rows.csv`;
- Stage A capture quality and Stage C backlog state are distinct objects.

**Open** (this note's numbering; the r4 `CLAUDE_INTAKE.md` numbers differ, e.g. its U7 is the August freezes):
| Item | Question |
|---|---|
| U1 | the missing ARAB announcement between 2026-06-03 and 2026-06-10 (advertised 131 -> 132) |
| U2 | TMGH: 29 rows in 16 candidate groups (13 pairs). Are they instalments or vendor errors? Never deduplicate automatically |
| U3 | the meaning of `SPLIT_FACTOR = 0` on non-split action types |
| U4 | the cause of the August freezes across observed tickers |
| U5 | the BL_003 precision residual (1.0e-5 .. 1.2e-5); no tolerance widening |
| U6 | whether `RIGHTS_END_DATE` is a legal ex-date; never inferred |
| U7 | historical contents of the mutable registers (needs vintaged captures) |
| U8 | the 38 missing register references: unresolved absences, not proven expired |

**Practical consequences.** No corporate action from these registers can be booked, applied as a factor, used as a
mask source or used to clear an issue. The ARAB, ASPI, ETEL and TMGH windows remain research diagnostics. The lab's own
`event_drop_tests` results are unchanged.

## 7. Implementation backlog (prioritised; nothing started)
| # | Problem and evidence | Proposed scope | Dependencies / owner decisions | Acceptance tests | When |
|---|---|---|---|---|---|
| 1 | Engine panels cannot pin a series, and ties between vintages fall to an unspecified order (`panel.py:284-285`, `core.py:210`, `workbench.py:211-214`); panel provenance lacks `capture_id`/`raw_sha256` | accept optional `series_ids` in the staged `panel_spec` (each must belong to its ISIN and be SUITABLE_LIMITED, else `PanelRefused`); a documented deterministic tie-break (latest `fetched_at`, then `series_id`); add `capture_id` and `raw_sha256` to panel provenance and bump `PANEL_VERSION`, because the panel digest hashes the provenance (`panel.py:96-98`) and every staged experiment id changes; `fetched_at` comes from the series payload, as it is not in the `usage_matrix` rows; reuse the existing payload fields | none: no gate changes. The research use of v12 is already permitted by the matrix | two vintages with the same `last_session`: a pinned id is used; unpinned, the documented rule picks the same series regardless of insertion order; a pinned NOT_SUITABLE or foreign series is refused; the experiment id changes with the pinned series; provenance carries `capture_id` and `raw_sha256` | **now** (recommended next milestone) |
| 2 | The provider-event source depends on folder order and ignores Yahoo capture quality (`collection.py:748-753`) | an explicit rule: all raw-verified Yahoo captures of the ISIN, ordered by `fetched_at`; prefer captures without capture-level quarantine, or record the quarantine with the events; record every source capture id | owner decision: may a QUARANTINED (`instrument_type_mismatch`) Yahoo capture supply event **leads**? | two Yahoo captures with different events: the result is independent of folder order; the provenance lists the chosen capture ids and their quality; a quarantined source is handled per the decision; an EVENT_CONSISTENT status names the capture whose event produced the DROP_SEEN | **now, together with 1** (it decides research eligibility) |
| 3 | No in-repo diagnostic reproduces the external window ratios with pinned inputs | only if the owner needs it in the app: a two-source window diagnostic taking explicit `series_id`s, reporting exact Decimal min/max per window, refusing quarantined inputs unless the owner approves a diagnostic bypass. All of BL_001-BL_003 depend on the quarantined Yahoo ARAB capture, so the bypass would be the normal path | owner decision on need; reuse `compare_pair` | dual-vintage invariance for BL_001-BL_003 on fixtures; min/max reported, never a single rounded factor; no tolerance parameter that could absorb the BL_003 residual | deferred |
| 4 | Corporate-action register ingestion (none today) would carry look-ahead and type-semantics hazards | a decision record first: register vintages captured; an announcement `published_at` and a capture time per link; eligibility `published_at <= as_of`; per-type field mapping with `SPLIT_FACTOR = 0` as UNKNOWN (never a no-op); no automatic deduplication; no legal-date inference | owner decisions: sources and permission; the as-of policy; how vintages are captured | ARAB 223317 / 4154382 is not eligible as of 2026-04-01; a zero factor on a non-split type stays UNKNOWN; TMGH candidate groups are preserved; a `RIGHTS_END_DATE` is never written as an ex-date | deferred |
| 5 | `CorporateAction.announced_at` is never compared with decision times; harmless today, as actions are owner-entered or DEMO and the ledger applies them at ex-date | when item 4 exists, or before any real-data replay: decision paths, including the runner's action load (`runner.py:203`) and the replay's cancel/untradable step, see only actions published, and verification states recorded, by the decision instant; ledger accounting stays at ex-date | item 4 | a decision before `announced_at` does not see the action; booking at ex-date is unchanged | deferred |
| 6 | `core.bars_of` returns flagged (quarantined) bars | a reader guard or helper for any new consumer | none | a new consumer refuses a series with a BLOCKING quarantine issue | deferred (with any new reader) |

## 8. Recommended next implementation milestone
**Deterministic, recorded selection of staged-research inputs: backlog items 2 and 1 as one milestone.**
- **Item 2 first.** The provider-event source behind every EVENT_CONSISTENT status becomes an explicit, folder-order
  independent rule over all raw-verified Yahoo captures of the ISIN. The capture ids and their quality are recorded.
  It needs **one owner decision**: may a QUARANTINED Yahoo capture supply event leads? A new research home is then
  imported, and its eligibility statuses are compared with v12.
- **Then item 1.** Optional pinned `series_ids` in staged panels, a documented deterministic tie-break, and
  `capture_id`/`raw_sha256` in panel provenance, with a `PANEL_VERSION` bump.
- **Why now.** Research home v12 (`docs/evidence/research_home_v12_2026-10-18/README.md`) rates 21 ISINs
  SUITABLE_LIMITED, with several suitable series per ISIN. Those statuses rest on an implicit event-source choice. Any
  restricted-historical engine run on them should be reproducible and attributable to exact inputs.
  - Staged panels have existed since `ac3f16f`, and earlier homes already had suitable series. The new elements are
    the cleared DATE_CONFLICT and the number of suitable ISINs.
- **What it unlocks.** Research eligibility that does not depend on folder order, and restricted-historical
  experiments whose records name the exact series, capture, raw bytes and event source.
- **What it changes.** No admission or ABSTAIN gate changes. Statuses may change where the event-source rule changes
  the outcome, and that comparison is part of the milestone.
