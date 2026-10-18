# Independent design review: DR-013 revision 2 (PROPOSED, uncommitted on HEAD 8903ee8)

Reviewer: egx-reviewer (Opus). Read-only. Probes: `scratch/probe.py`, `scratch/probe2.py` (synthetic bars, copies of the
calendar CSV in scratch; no store, no data/, no network). CONFIRMED = ran code; PLAUSIBLE = read code.

## Summary
No path in v1 changes eligibility, and the v2 rule is fail-closed for the cases the DR names (single match without
coverage, republisher, quarantined capture, uncertain session). Gaps: the v2 rule's scope (which records must be
DROP_SEEN, and the zero-action case), the same-date overlap claim (it is false, and a wrong-ratio record can pass),
calendar lineage (EgxCalendar cannot provide what section 4 records), stale bars giving a contradiction, and percent-
stated bonuses that cannot be recorded.

## Findings

### H1 HIGH (PLAUSIBLE, v2 spec) - section 6 rule 2 leaves fail-open gaps
DR-013:229-230, 239-244. "Every documented split or bonus action in the window is DROP_SEEN", with candidates being
"current notice records of a supporting tier":
- (a) `REVERSE_SPLIT` is recorded and never tested (DR:144). Whether it counts as a "split" is not stated. If it does
  not, a series with a documented reverse split can become EVENT_CONSISTENT.
- (b) Actions documented only by a REPUBLISHER, or whose primary record is `LINKAGE_UNRESOLVED` or `AMBIGUOUS`, are not
  "supporting-tier current records", so they are not in the set rule 2 checks. A republisher showing a second bonus
  does not withhold.
- (c) With zero documented split/bonus actions, rule 2 is vacuously true. Coverage plus zero actions then gives
  EVENT_CONSISTENT with nothing tested. Today `basis_from_tests` (collection.py:236-248) needs at least one DROP_SEEN.
- (d) An action listed in the coverage artifact but not recorded as a notice is not named as withholding.

Failure: coverage window established, one CIB bonus DROP_SEEN, plus a republisher notice of a 1:2 reverse split in the
window. Rule 2 passes, so the series is EVENT_CONSISTENT and SUITABLE_LIMITED.

Fix: rewrite rule 2 as "every current record of the ISIN in the window, of any tier, linkage state or type other than
CASH_DIVIDEND, is matched by a supporting-tier DROP_SEEN; any other state withholds; every action in the coverage
artifact has such a record; zero actions gives EVENT_EVIDENCE_UNRESOLVED unless the owner decides otherwise under
section 9.2".

### M1 MEDIUM (CONFIRMED) - the overlap claim is false for same-date records, and a wrong-ratio record can pass
DR-013:182-183 ("if they fall close together, the existing overlap rule makes both INCONCLUSIVE"). In
`event_drop_tests` (collection.py:203), overlap is `o != ex and abs(...) <= 10`, and it is computed only among the
events passed in one call.
- P6 / P6b: two records on the same date are not an overlap.
- Q2: one real 6% move, entered as two action_keys at 103/100 and 106/100, gives **both DROP_SEEN**. Under v2 rule 2
  the series is EVENT_CONSISTENT with a wrong-ratio record.
- P7: calls made per event, 3 days apart, give DROP_SEEN + NO_DROP. One call gives INCONCLUSIVE x2. The outcome
  depends on how the evaluator calls the test.

Fix: in `notice_events`, compute overlap over every current record of the ISIN (any tier or state, same date included,
within EVENT_OVERLAP_DAYS) before testing, and give each such record INCONCLUSIVE. Call `event_drop_tests` once per
event. Add an acceptance test for same-date and near-date records with different action_keys.

### M2 MEDIUM (CONFIRMED) - EgxCalendar cannot supply the per-day status and calendar identity that section 4 records
DR-013:194-200; core.py:235-262.
- `EgxCalendar` keeps only `holidays` (any status), `uncertain` and one aggregate `verification`.
- It ignores `session_confirmed` rows.
- `fingerprint()` omits per-row verification. P1: changing a 2026 holiday row from UNVERIFIED to
  VERIFIED_OWNER_CAPTURE leaves the fingerprint identical (aggregate stays UNVERIFIED). That change flips a result
  from `SESSION_UNCERTAIN` to tested with an identical recorded "calendar fingerprint".
- Section 11 lists the calendar as "Not touched" but gives no file for reading row status.
- DR:197-199 conflict for a day outside coverage that has a VERIFIED_OWNER_CAPTURE holiday row. The owner-capture
  writer can add such a row (admission_evidence.py:131-133).
- P3: outside coverage, `is_session` treats every Sun-Thu day as a session.

Fix:
- `notice_events` reads the calendar CSV rows itself (same `csv.DictReader` as `EgxCalendar.load`). It records the
  sha256 of the CSV bytes and each used day's row kind and status. Alternatively, list a small read-only accessor in
  `staging/core.py`.
- State that a verified holiday row outside coverage is accepted, or say it is not.

### M3 MEDIUM (CONFIRMED) - a stale or untraded bar on a stated session becomes a contradiction
Q3: the close is carried forward with volume 0 on the stated session, so the result is NO_DROP. DR:211 makes that a
contradiction, which is CONTRADICTED with a BLOCKING issue in v2.
- The lead's retained finding says stale or missing observations must stay distinct from a contradiction. Qwen's
  STALE_PAIR was dropped (DR:291) with no replacement.
- `event_drop_tests` ignores volume.

Fix: the session-context pre-check also requires both bars to be traded (volume > 0, no stale or quarantine flag).
Otherwise `NOT_TESTED: SESSION_UNCERTAIN`. Add an acceptance test.

### M4 MEDIUM (CONFIRMED) - percent- or decimal-stated bonuses cannot be recorded
DR:142, 150. b and n must be positive integers present in `terms_quote` (`value_in_quote`).
- P11: "10% bonus shares" gives `value_in_quote("10")` False, because it parses as 10/100. "One ... every ten" has no
  numbers (words are not parsed).
- Arabic-Indic digits do work.
- Bonus distributions stated as a percentage or as "0.25 share per share" therefore always fail the quote check. They
  are refused (fail-closed), but the pilot may be blocked, and the refusal reason is wrong.

Fix: either add an explicit convention (`bonus-percent/1`: p% means share multiplier (100+p)/100; the quote must
contain p with the % unit via `quote_numbers`), or state that such notices are `NOT_TESTED: UNSUPPORTED_TERMS` in v1
and test it.

### M5 MEDIUM (PLAUSIBLE) - the issuer registry and exchange host list are edited in place
DR:115-124, 255-259, 318-319. `config/ca_notice_sources.json` is committed empty and edited by the owner. Removing or
changing an entry reclassifies the tier of past records retroactively. `registered_at` is an owner-entered field and
can be backdated. This conflicts with append-only evidence and with section 7's "no backdating".

Fix:
- Freeze the tier, the registry entry and the sha256 of the registry file into each notice version at record time.
- Make the registry append-only (versioned entries with `registered_at` stamped by the lab), or keep it as JSONL
  beside the notices.

### M6 MEDIUM (PLAUSIBLE) - event-source/2 versus Yahoo-only ISINs is undefined
Section 6's conditions are unconditional ("All of these must hold", coverage first, DR:239-241). Section 9.3 leaves
coverage for `event-source/1` open and "not reopened". So under `event-source/2`, a Yahoo-only SELECTED ISIN either
silently gains a coverage requirement or keeps the existential rule. Either is a policy change.

Fix: one sentence in section 6 saying which applies until decision 9.3.

### L1 LOW (CONFIRMED) - the evaluator must pre-check, and map results per input
- P8: with no bar on the stated date, the test slides to the next bar and returns DROP_SEEN.
- P9: an event on the first bar is dropped from the output silently.
- The DR does say context is "checked before any test" (DR:194).

Fix: assert in each result that `bar_before` and `first_bar_on_or_after` equal the pre-checked bars. Decide
`OUTSIDE_SERIES_WINDOW` in the evaluator, and call per event (see M1).

### L2 LOW - v2 must not feed notice results to `basis_from_tests`
`basis_from_tests` turns any NO_DROP into CONTRADICTED (a derived-session NO_DROP would contradict, against DR:212) and
is existential.

Fix: state that v2 uses a new, versioned function.

### L3 LOW - mask dates are ambiguous
DR:237 says "Notice dates". `matrix.masked_sessions` masks the return into the listed session. Masking the stated
cutoff X misses the X-to-E move.

Fix: masks include each effective session, and for derived or uncertain records also next_session(X).

### L4 LOW - history edge cases are unspecified
- Do REPUBLISHER or LINKAGE_UNRESOLVED versions count toward the "two current versions" AMBIGUOUS rule? Fail-closed
  says yes.
- Refuse a `supersedes` that crosses action_keys.
- What is a version's availability when `notice_published_stated` is absent? Fail-closed says not available.

### L5 LOW - section 11 scope details
- The report's output location is not stated. It must not write into a home such as v14.
- Which series are covered is not stated (all current series of the ISIN?).
- The owner-capture `rule_id` namespace for notices is not named. `load_owner_capture` requires it, and the capture
  CLI help describes calendar evidence.

### L6 LOW - section 12 wording
"2 MEDIUM, 2 LOW and INFO findings, all fixed" is not quite right. Step 1's F6 INFO was noted, not fixed
(review_step1_event_source/REVIEW.md:124).

### INFO
- Section 1 precision:
  - `EVENT_EVIDENCE_UNRESOLVED` applies only to SRC_HISTORY series (collection.py:620-623).
  - `basis_from_tests` also requires an EMPIRICAL_EVENT_EVIDENCE determination.
  - The `quant/panel.py:41` citation is the STAGED_RESEARCH label string (lines 38-41).
- The ratio feed is correct (P4): numerator n+b and denominator n give the as-traded hypothesis c0/c1 = 11/10, so
  DROP_SEEN. Feeding 1/10 gives INCONCLUSIVE.
- The derived-session asymmetry is not biased toward eligibility. Every non-DROP_SEEN result withholds; only the label
  and the BLOCKING issue differ. Whether a derived session may carry eligibility in v2 goes beyond the literal owner
  decision 2 and should be confirmed explicitly at v2 approval (Qwen C6 and D3 recommended corroborate-only).
- DROP_SEEN does not confirm the ratio exactly. A record at 3% when the true move is 6% fits within 4 sigma (Q2
  arithmetic). Exactness applies only to the Yahoo-to-notice agreement.
- Quarantined Yahoo captures that list an undocumented action cannot withhold under v2. This is consistent with the
  lead's qualification 4 and is noted only.

## Claims
| Claim | Status |
|---|---|
| v1 changes no eligibility, home, mask, calendar or gate | CONFIRMED (by design; nothing in section 11 writes the store). The calendar reader is missing from the file list (M2) |
| Single match / republisher / quarantined / uncertain session cannot make a series eligible | PARTLY (fail-closed for those; open gaps H1, M1) |
| Section 1 code facts (165-233, 236-248, 276, 622-623, 645, 657-664, matrix 88-89, 136) | CONFIRMED (precision notes in INFO) |
| Overlap rule makes close different-key records INCONCLUSIVE | NOT CONFIRMED (M1) |
| Share multiplier as numerator/denominator is the right hypothesis | CONFIRMED (P4) |
| Calendar fingerprint and per-day status recorded via the calendar | NOT CONFIRMED with EgxCalendar (M2) |
| Owner-capture calendar rows visible | PARTLY: they are in the CSV and in `holidays`, but their status is not visible through EgxCalendar, and `session_confirmed` rows are ignored |
| open_readonly, load_owner_capture re-hash, value_in_quote/quote_numbers exist and behave as cited | CONFIRMED |
| Qwen C1-C17 / D1-D7 resolutions match the body | PARTLY: C3 dropped STALE_PAIR (M3); C5 relies on the overlap claim (M1); C6 goes beyond Qwen (INFO); the rest match |
| No owner decision in section 0 contradicted | CONFIRMED (no direct contradiction found) |
| Section 12 reconciliation (70c8f77, bf7c5a9, v14 0 eligible, 2,353 inputs, single engine path) | CONFIRMED except the L6 wording |

## Unresolved design questions (for the lead or owner, before v2)
1. Does coverage with zero documented actions make a series EVENT_CONSISTENT (H1c)?
2. Which records must withhold under rule 2: reverse split, republisher-only, linkage-unresolved, rights/other (H1)?
3. Does event-source/2 bind Yahoo-only ISINs to coverage (M6)?
4. May a derived-session DROP_SEEN carry eligibility (INFO)?
5. How are percent-stated bonuses recorded (M4)?

## Lead disposition (2026-10-18; not part of the independent report)
All findings are resolved in the DR-013 revision 2 text. Nothing was implemented.
- **H1:** section 6, rule 2, now covers every current record in the window except cash dividends, whatever its tier,
  linkage, type or state. Every action the coverage artifact lists must have a record. Zero actions stays unresolved
  (rule 3; a v2 owner decision).
- **M1:** the evaluator computes overlap itself, same date included, and calls the test once per event (section 3);
  regression test 9.
- **M2:** session context reads calendar CSV row status directly and records the CSV sha256 and each day's status. The
  coverage contradiction is removed (section 4).
- **M3:** both bars must show trading (volume above 0, no stale or quarantine flag); otherwise SESSION_UNCERTAIN.
- **M4:** added the `bonus-percent/1` convention (integer percentages only). A ratio in words is UNSUPPORTED_TERMS.
- **M5:** the host list is reviewed config only. The issuer registry is append-only JSONL with a lab-set
  `registered_at`. Each notice version freezes its tier, registry entry hash and host-list hash.
- **M6:** until owner decision 9.3, Yahoo-only ISINs keep `event-source/1` unchanged; the asymmetry is stated.
- **L1:** the evaluator decides the window and checks that the test used the pre-checked bars.
- **L2:** the notice route has its own aggregation and never uses `basis_from_tests`.
- **L3:** masks include effective sessions.
- **L4:** AMBIGUOUS covers one `action_key`; `supersedes` across action_keys is refused; a missing published date is
  refused.
- **L5:** the report covers every current history series of the ISIN, is written only to a new `--out` folder, and
  captures use rule id `ca-notice`.
- **L6:** section 12 now records F6 as noted, not fixed.
- **INFO:** section 1 now gives the `SRC_HISTORY` and determination precision, and the DROP_SEEN ratio limit.
  Derived-session eligibility is a v2 owner decision (9.5).
