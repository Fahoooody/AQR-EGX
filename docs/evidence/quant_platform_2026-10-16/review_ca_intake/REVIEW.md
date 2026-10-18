# Independent review: corporate-action evidence intake (staged, documentation only), 2026-10-18

Reviewer: egx-reviewer (Opus), read-only. Scope: `git diff --cached` at HEAD `bc4b903` (6 files, 217 insertions,
0 deletions). Unstaged owner WIP was ignored. The only writes were this file and `probe_basis.py`, both in this folder.

Disposition: **accept after text fixes.** The evidence transcription is accurate: all hashes, counts and ratio ranges
match, and the owner's limits are preserved. One code characterisation is materially wrong (F1) and is repeated in
the handoff (F2). The recommended milestone is still reasonable, but its justification must state F1.

## Findings

### F1 MEDIUM, CONFIRMED (probe and code): provider events are a required positive input to SUITABLE_LIMITED, not only fail-closed
- **Where the note is wrong:**
  - intake note lines 70-71: "Provider events only widen masks or raise `BASIS_CONTRADICTED`";
  - lines 91-94: "Effects are fail-closed (masks widen or a BLOCKING issue is raised)";
  - this framing also carries into backlog item 2 (line 161) and section 8.
- **What the code does:**
  - `staging/matrix.py:134-136` makes `basis_status != "EVENT_CONSISTENT"` a reason for NOT_SUITABLE.
  - `basis_from_tests` (`staging/collection.py:235-247`) returns EVENT_CONSISTENT only when at least one DROP_SEEN
    test exists on the tested event list.
  - For an EGX history, that list is `other_events` (`collection.py:519-520`). It comes from
    `events_by_isin.setdefault` (`:748-753`): the first raw-verified Yahoo capture of the ISIN, in folder order, whose
    event list is non-empty. That capture's quality is not consulted.
  - The probe `probe_basis.py` gave: no events -> ROUTE_INFERRED; DROP_SEEN -> EVENT_CONSISTENT; DROP_SEEN plus
    NO_DROP -> CONTRADICTED.
- **Failure scenario:**
  - ISIN X has Yahoo capture A (older, QUARANTINED `instrument_type_mismatch`, events = {split 2024-05-14}) and Yahoo
    capture B (newer, events = {split 2024-05-14, bonus 2025-03-10}).
  - Folder order makes A the source. The EGX series shows a drop at the split, so it is EVENT_CONSISTENT and
    SUITABLE_LIMITED.
  - If B were the source and the EGX series showed no drop at 2025-03-10, the result would be CONTRADICTED, a BLOCKING
    issue and NOT_SUITABLE.
  - If no Yahoo capture had events, the result would be ROUTE_INFERRED and NOT_SUITABLE.
  - So the implicit choice can raise a series to SUITABLE_LIMITED, and a later contradicting event goes untested. Masks
    still take the union of every series' events (`matrix.isin_event_dates`), so returns across that event are still
    withheld.
- **What else follows:**
  - The research status of all 21 v12 ISINs depends on this implicit choice. For ARAB, the only Yahoo capture in the
    evidence (`..._16`) is QUARANTINED. That it supplied ARAB's 6:1 event is PLAUSIBLE: the home was not opened.
  - `provenance.event_source` (`:550`) records only a category label, not the capture id. The text "the event source
    is recorded in provenance" overstates it.
- **Smallest fix (text only):**
  - Rewrite lines 70-71 and 91-94: provider events are tested against the series' own closes. A DROP_SEEN is required
    for EVENT_CONSISTENT and therefore for SUITABLE_LIMITED. The source capture is chosen implicitly and its quality is
    ignored. Only the masks are a union over all sources.
  - Backlog item 2: say that it can change `basis_status` and research suitability. Move it up to "with item 1", or
    make item-1 runs record the event-source capture id.
  - Section 8: add this as a stated condition of any v12 run.

### F2 MEDIUM, PLAUSIBLE (read; textual contradiction): the handoff says there is no quality-blind defect
- **Where:** `docs/handoff/CLAUDE_CONTINUATION_HANDOFF.md`, new block: "The external 'latest folder' and quality-blind
  defects do not exist in this repo's import."
- **Why it is wrong:** the intake note itself (line 92) and `collection.py:748-753` show that the event-source selection
  ignores Yahoo capture quality. The note's own claim (line 90) is limited to "latest directory", which is correct.
- **Failure:** the next session reads the handoff first and treats the quality question as closed.
- **Fix:** "The 'latest folder' defect does not exist (every capture is staged). Staged series are gated on capture
  quality, but the provider-event source ignores Yahoo capture quality and depends on folder order
  (`collection.py:748-753`), and it can decide SUITABLE_LIMITED."

### F3 LOW, PLAUSIBLE (read): the replay description is slightly too absolute
- **Where:** intake note lines 117-120: "That is portfolio accounting, not a decision using future knowledge."
- **What is right:** booking at the ex-date is correct accounting.
- **What is missing:**
  - `research/runner.py:203` loads every `CorporateAction` of the origin with no `recorded_at`/`announced_at` cut.
  - `execution/definition.py:366-377` cancels orders and marks the security untradable at the ex-date, based on the
    action's *current* verification state.
  - So an action announced after its ex-date, or verified later, changes the replay's trading state at that ex-date.
    Today this is harmless (owner-entered or DEMO actions; no register).
- **Fix:** qualify the sentence ("accounting at the ex-date using the current action records; not filtered by
  announcement or record time") and extend backlog item 5 to cover the `recorded_at` and verification as-of.

### F4 LOW, PLAUSIBLE (read): the cause of the capture discrepancy is stated more strongly than the independent check
- **Where:** line 39 says "caused by the external scripts' capture selection, not by any change in the data"; line 135
  lists the cause under "Resolved".
- **Why it is too strong:**
  - The lead review independently confirmed the row comparison only. The `dirs[-1]` cause is the producer's finding.
  - The two captures do differ: 8 dates are unique to each.
- **Fix:** "attributed by the producer to the external scripts' capture selection; the 698 shared rows are identical
  (lead check)".

### F5 LOW, PLAUSIBLE (read): "possible for the first time" (line 172) is unsupported
- `staged_panel` exists since `ac3f16f` (2026-10-16).
- `docs/evidence/research_home_v10_vs_v9.json` records 9 and 14 SUITABLE_LIMITED series in earlier homes.
- The v12 README records only that COMI and INFI were blocked in v11.
- **Fix:** "now possible for COMI, INFI and ARAB, among 21 ISINs".

### F6 LOW, PLAUSIBLE (read): backlog item 1 omits a panel version bump
- `ResearchPanel.digest` hashes `provenance` (`quant/panel.py:96-98`), and `experiment_id` uses the digest
  (`quant/workbench.py:250`).
- Adding `capture_id`/`raw_sha256` to the provenance changes every staged experiment id for unchanged inputs.
- The tie-break key `fetched_at` is not a field of the `usage_matrix` rows. It must come from `series_rows` or the
  payload.
- **Fix:** add "bump `PANEL_VERSION`" to the scope, and an acceptance test that the version is recorded.

### F7 LOW, PLAUSIBLE (read): backlog item 3's bypass needs owner approval
- Line 162 allows a "documented diagnostic bypass is recorded".
- All of BL_001-BL_003 need the fully QUARANTINED Yahoo ARAB capture, so the bypass would be the normal path.
- The producer's handoff (section 3, item 3) requires "documented and approved".
- **Fix:** "an owner-approved bypass, recorded per run".

### F8 INFO: the U7/U8 numbering collides with the r4 intake
- The note's U1-U6 follow `SUMMARY.md`. Its U7 (mutable registers) and U8 (38 references) come from the r4 review's
  qualifications 1 and 4.
- In `ca_evidence_r4_completion_20261018\CLAUDE_INTAKE.md`, U7 is the August freezes and U8 is `RIGHTS_END_DATE`.
- **Fix:** add one line: "U1-U6 as in SUMMARY.md; U7-U8 added here."

### F9 INFO: the section 5 heading cites HEAD `40e9fb8`
- HEAD is `bc4b903`. `git diff 40e9fb8 bc4b903 -- src tests` is empty, so every line reference holds at HEAD.

## Line references checked (D2)
All of these are accurate at HEAD:
- `collection.py`: 63, 94, 401-409, 535-543, 545-551, 550, 729, 748-753 (`setdefault` at 753);
- `core.py`: 76-81 (`series_id`, 77-81), 210, 381-388, 424;
- `panel.py`: 12-14, 284-285, 315;
- `workbench.py`: 211-214;
- `matrix.py`: 121-122, 150;
- `price_candidate.py`: 229-231, 409, 425-427;
- `contracts._shape`: zero or missing ratio rejected, record and payment dates checked against the ex-date;
- the four cited tests exist.

The tie-break claim is correct. The sort at `panel.py:284` is stable, and its input order comes from `series_rows`
`ORDER BY source, source_symbol`, so the order between vintages of one symbol is unspecified. The "future
requirement" items have no code path today; `announced_at` is used only in `runner.actions_hash`.

## Claims
| Claim | Status | Basis |
|---|---|---|
| Hashes (7) match `HASH_MANIFEST.csv` | CONFIRMED | grep: each of the 7 full hashes found once |
| 32 manifest records verified; r4 has 26 | CONFIRMED | `CHECKS.json` `manifest_records: 32`; r4 `REVIEW.md` |
| 706 / 698 / 8 / 8; shared rows identical | CONFIRMED (evidence) | `CHECKS.json` vintages, `changed_shared_keys: []` |
| Arithmetic identical between vintages; invariance only | CONFIRMED (evidence) | `REVIEW.md` qualification 2 |
| Ratio ranges (BL_001-003); "rounded, not factors" | CONFIRMED | `CHECKS.json` `ratio_ranges`, `constant: false` |
| `parsed_row_count`; Yahoo 2,450 QUARANTINED; not admission | CONFIRMED (evidence) | `CHECKS.json` `yahoo_quality` |
| Writer path explains the artifacts, no proof of no rewrite | CONFIRMED | wording matches `REVIEW.md` qualification 3 |
| Look-ahead is a hazard, not a current defect; a cutoff is insufficient | CONFIRMED | no register in `src/egxlab`; r4 qualification 1 |
| ETEL 133, ARAB 131 vs 132, 38 absences | CONFIRMED (evidence) | r4 `REVIEW.md` |
| U1-U8 | PARTLY | content correct; numbering collision (F8) |
| Cause of the capture discrepancy is "resolved" | PARTLY | F4 |
| D1 overall | PARTLY | F2, F4 |
| D2 line references | CONFIRMED | list above |
| D2 event source is "fail-closed" | NOT CONFIRMED | F1 (probe) |
| D2 replay/ledger at the ex-date is not look-ahead | PARTLY | F3 |
| D2 future requirements are not current defects | CONFIRMED | read |
| D3 backlog has no forbidden policy | CONFIRMED | no auto-dedupe, no zero-as-no-op, no uniform factor, no legal-date inference, no tolerance widening |
| D3 backlog is complete and ordered | PARTLY | F1 (item 2 ordering), F6, F7 |
| D4 v12: 21 SUITABLE_LIMITED ISINs, several vintages per ISIN | CONFIRMED | `v12_result.json` (COMI: 7+ suitable series; INFI: 7 of 8) |
| D4 milestone changes no gate | CONFIRMED | item 1 scope reads the matrix only |
| D4 justification complete | PARTLY | F1, F5 |
| D5 append-only | CONFIRMED | `git diff --cached --numstat`: 0 deletions in every file |
| D5 additions accurate | PARTLY | v12 facts correct; handoff overclaim (F2) |

Tool calls: 28.

## Lead disposition (2026-10-18; not part of the independent report)

Code map by egx-implementer (requested model sonnet, read-only); review by egx-reviewer (requested opus; the agent reported effective model claude-opus-5-5).

- F1 MEDIUM: CORRECTED. The provider-event source is no longer called fail-closed; it decides EVENT_CONSISTENT and so research eligibility. Backlog item 2 is raised to now, and the single recommended milestone is deterministic, recorded staged-research input selection (item 2, then item 1) behind one owner decision.
- F2 MEDIUM: CORRECTED in the handoff (only the latest-folder claim kept; the quality-blind event-source selection is named).
- F3 LOW: CORRECTED (runner loads all actions without a cutoff, runner.py:203; replay cancel/untradable uses current verification; backlog item 5 extended).
- F4 LOW: CORRECTED (the cause is attributed to the producer).
- F5 LOW: CORRECTED (staged panels exist since ac3f16f; the new elements are the cleared DATE_CONFLICT and the number of suitable ISINs).
- F6, F7 LOW: CORRECTED in backlog items 1 and 3 (PANEL_VERSION bump; owner-approved diagnostic bypass).
- F8 INFO: numbering note added. F9 INFO: no change needed (source identical at bc4b903).

Checks: reference check over the changed docs (all added repo paths and file:line references resolve; pre-existing glob references in older handoff text unchanged); table shape check. No application code changed, so the application suite was not run.
