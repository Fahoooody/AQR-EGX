# DR-013 Corporate-action events from issuer and EGX notices (research only)

**Status: PROPOSED, revision 2 (2026-10-18), independently reviewed, for the owner's approval of the v1 scope.**
- **Review.** `egx-reviewer` (Opus) found 1 HIGH, 6 MEDIUM, 6 LOW and INFO points. All are resolved in this text.
  Report and disposition: `docs/evidence/quant_platform_2026-10-16/review_dr013_notice_events/REVIEW.md`.
- **v1 status (2026-10-18).** The owner APPROVED the section 11 scope only. v1 is IMPLEMENTED and independently reviewed
  (`docs/evidence/quant_platform_2026-10-16/review_dr013_v1_impl/`). Coverage and eligibility (v2) remain
  **unapproved**.
- **Implemented CLI names:** `egxlab staging ca-notice record|correct|withdraw|register-issuer|report`. The rule id is
  always `ca-notice`.
- **Additions from the implementation review:**
  - overlap is computed over every current, non-withdrawn BONUS/SPLIT/REVERSE_SPLIT version of any tier;
  - ISSUER_AND_CLASS linkage requires the registered issuer name in the quote; the share class is owner-asserted;
  - non-ASCII URLs are refused;
  - `bonus-percent/1` requires "p%" in the quote;
  - `report.json` records the hashes of the notice file and the registry.
- **No real notice recorded.** No real notice has been recorded and no report has been run on any home.
- **Nothing is implemented.** No notice has been collected, no event created, and no eligibility, home, mask, calendar or
  gate has changed.
- **Revision 1** (`8903ee8`) was reviewed by the owner and by Qwen (an independent design review, accepted by the lead
  as design input). This revision supersedes it. The old text stays in git history.

**Owner's request (verbatim).** "Propose a separately reviewed corporate-action event source from issuer or EGX
notices (decision record first), so stocks can regain research eligibility without Yahoo."

**Inputs:**
- **Owner's decisions on revision 1** (2026-10-18), summarised in section 0.
- **Qwen's review:** `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\qwen_notice_event_design_review_20261018\`
  (`CLAUDE_HANDOFF.md` C1-C17, D1-D7; `REVIEW.md`; 54 design scenarios, none executed).
- **The lead's review of Qwen:** `...\outputs\review_qwen_notice_design_20261018\LEAD_REVIEW.md`.
- **Current code** at `8903ee8`. Where a review note and the code differ, the code wins (section 10).

## 0. Owner decisions already made (not re-asked)
1. **Sources.**
   - Direct EGX and MCDR notices, plus issuer domains registered with evidence linking them to the security, may
     support a test.
   - Hosts match exactly: no arbitrary subdomains, no lookalike names.
   - Republishers corroborate only.
   - OWNER_CAPTURE provenance is preserved and never presented as a live fetch or an independently authenticated
     exchange record.
2. **Effective session.**
   - "First trading session after the stated entitlement cutoff" is allowed only as an explicitly labelled research
     assumption, never a legal ex-date.
   - The calendar version and its verification status are recorded. If the session is uncertain, the test stays
     unresolved.
   - Stated dates are checked for market and session context.
   - There is no tolerance for conflicting dates: different dates need an explained resolution.
3. **Research use.**
   - Design a research-only source, but never make a whole history eligible because one documented event matches a
     price move.
   - Four things stay separate: the documented action, local price consistency, coverage of other actions, and
     whole-series suitability.
   - Unresolved coverage and existing gates stay explicit.
4. **First security.** COMI only, from a direct CIB source captured through the permitted route. INFI and ARAB wait
   until COMI's design and evidence path have passed review.
5. **Also required.**
   - Unambiguous, action-specific ratios and direction.
   - Quote matching is presence only.
   - Corrections keep history and times.
   - Quarantine restrictions are preserved.
   - Research status stays distinct from admission.
   - Fractional entitlements and cash-in-lieu are unsupported in the first, simple-action scope.

## 1. What the code does today (verified at `8903ee8`)
- **Gate.** Close-only research suitability needs `basis_status == EVENT_CONSISTENT` (`staging/matrix.py:136`).
  - `basis_from_tests` (`staging/collection.py:236-248`) sets it when at least one tested event is DROP_SEEN and none
    is NO_DROP. That rule is **existential**: one consistent event makes the whole series consistent.
  - `basis_from_tests` also requires an `EMPIRICAL_EVENT_EVIDENCE` determination.
  - Without a SELECTED source, an EGX history series (`SRC_HISTORY`) gets `EVENT_EVIDENCE_UNRESOLVED`
    (`collection.py:622-623`).
- **The local test,** `event_drop_tests` (`collection.py:165-233`).
  - **Method.** It compares the observed log move between the last bar before the event date and the first bar on or
    after it with two hypotheses:
    - as-traded: the price moves by `ratio = numerator/denominator`;
    - continuous: no move.
  - **Tolerance.** The scale is the series' robust daily sigma times √(sessions spanned), with a 4-sigma fit
    (`EVENT_Z_FIT`). This is a heuristic whose error rates have not been validated.
  - **Outcomes:** `DROP_SEEN`, `NO_DROP`, or `INCONCLUSIVE`, with a reason:
    - no sigma (fewer than 20 returns);
    - a gap of more than 5 sessions;
    - another action within 10 days;
    - both hypotheses fit;
    - neither fits.
  - **Event date.** It is used as given, never searched for a better day. Three side effects matter for this DR:
    - when the date has no bar, the test slides to the next bar;
    - events on or before the first bar, or after the last, are silently skipped;
    - overlap is checked only between events passed in the same call, and never between two events on the same date
      (`collection.py:207`).
  - **What DROP_SEEN does not prove.** It does not confirm a ratio exactly: a wrong ratio can still fit within the
    tolerance (for example, a 3% record against a real 6% move).
- **Selection** (`event-source/1`, `collection.py:276`).
  - **Candidates.** Only Yahoo captures, ordered by parsed UTC fetch time, then the text, then capture id. The order
    never depends on folders, and selection fails closed. Acceptable means raw verified, parse matched, quality
    recognised and not quarantined, and no `instrument_type_mismatch`.
  - **Outcomes:** SELECTED, AMBIGUOUS, NO_EVENTS_LISTED or NO_ACCEPTABLE_SOURCE.
  - **Lineage.** The selection is hashed into the series derivation (`collection.py:645`).
- **Existing influence of quarantined captures** (documented here, not changed):
  - Their event dates widen **return masks** only (`collection.py:661-664`; `matrix.py:88-89`).
  - Their tests are stored as `diagnostic_event_tests` labelled DIAGNOSTIC_ONLY (`collection.py:657-660`). They raise
    no issue and never reach `basis_status`.
  - Masks do not change suitability.
  - The Yahoo series' own PROVIDER_INSTRUMENT_TYPE block applies only to that Yahoo series.
  - No eligibility veto comes from quarantined events, and this DR adds none.
- **Calendar.** `config/egx_calendar.csv` covers 2026 only (Sun-Thu sessions minus listed holidays). Every row is
  UNVERIFIED unless the owner confirmed it under DR-012. **Dates in 2025 or earlier are outside its coverage.**
- **What `EgxCalendar` cannot show** (`staging/core.py:235-262`):
  - it has no per-row verification status;
  - outside 2026 it counts every Sun-Thu day as a session;
  - its `fingerprint()` does not change when a row's status changes.

  So this DR reads row status from the CSV itself (section 4).

## 2. Decision (proposed): four separate layers
| Layer | Question | Where it lives | v1 |
|---|---|---|---|
| A. Documented action | What does a primary notice say happened to this security? | the notice record (section 3) | yes |
| B. Local consistency | Do this series' prices around that action move as stated? | per-event test (section 4) | yes, read-only report |
| C. Coverage | Over which window are *all* relevant actions documented? | coverage record (section 5) | **no**: owner decision first |
| D. Series suitability | May this series be used for close-only research? | `basis_status` and matrix (section 6) | **no change in v1** |

- **No layer implies the next one.**
  - Quote presence (A) shows only that the text is in the captured artifact. It does not validate the owner's
    interpretation, the issuer's identity or completeness.
  - A matching price move (B) is supporting evidence, not proof of an adjustment method or of coverage (C).
  - D needs B for every documented action, C for the series window, and every existing gate.
- **Research only.** Admission, ABSTAIN, recommendations, price bases and adjustments, ledgers, holdings and the
  calendar's status are untouched.

## 3. Layer A: the notice record
**Capture and integrity.**
- Pages arrive only through the DR-012 route (`egxlab rules owner-capture`, `transport: OWNER_CAPTURE`, never LIVE),
  under the git-ignored `data/verification/owner_captures`.
- The capture sha256 is re-hashed on every load (`ops/owner_capture.load_owner_capture`).
- **Attestation limit, printed on every record:** "OWNER_ASSERTED origin. The host and URL are owner-supplied capture
  metadata; the lab cannot confirm the page came from that host." A host list therefore checks a label, not
  provenance.

**Source authority**, a separate attribute from integrity:

| Tier | Meaning | May support a test |
|---|---|---|
| `EXCHANGE_OR_DEPOSITORY` | the host is on the fixed EGX/MCDR list in `config/ca_notice_sources.json` | yes |
| `ISSUER_REGISTERED` | the exact host appears in the issuer registry for this ISIN | yes |
| `REPUBLISHER` | any other host the owner names, including vendor-hosted issuer pages not in the registry | no: corroborating only |
| others (news, aggregators, unknown) | | refused |

- **Exact hosts only.** A host matches only after lowercasing, with no wildcard, no subdomain inheritance and no IDN or
  punycode hosts in v1.
- **The exchange and depository host list** is committed config, changed only by a reviewed commit. The owner enters
  MCDR's and EGX's exact hosts from evidence; this DR asserts no host as fact.
- **The issuer registry is append-only:** `data/verification/ca_notices/issuer_registry.jsonl`.
  - Each entry holds the ISIN, issuer name, the exact host, and the sha256 of an owner capture that links that host to
    that issuer (e.g. an EGX company profile naming the IR site).
  - The lab sets `registered_at` at write time; the owner cannot supply it.
  - Revocation is a new entry. Nothing is edited in place.
- **Frozen at record time.** Each notice version stores:
  - its tier;
  - the registry entry id and hash it relied on;
  - the host-list hash.

  A later change to the list or the registry never reclassifies an earlier version.

**Permission** is a third attribute.
- Recording a notice changes no permission or admission status.
- The existing permission gate stays as it is (UNDECIDED).

**Linking the notice to the security.**
- Required fields:
  - `linkage_basis`: `ISIN_IN_NOTICE`, or `ISSUER_AND_CLASS_IN_NOTICE` with an `ISSUER_REGISTERED` host;
  - `linkage_quote`: verbatim text naming the ISIN, or the issuer and the share class.
- **Refused:** an unstated linkage, and a name match alone on a non-registered host. This is the same class of error as
  the Yahoo instrument-type mismatch that caused the current gap.

**Action terms.**
- Each action type has its own fields. There is no uniform factor field.

  | `action_type` | Fields (positive integers) | Share multiplier | Price multiplier | Expected move | v1 test |
  |---|---|---|---|---|---|
  | `BONUS` | `bonus_shares` b, `per_held` n ("b for every n held") | (n+b)/n | n/(n+b) | FALL | yes |
  | `SPLIT` | `shares_after` a, `shares_before` c, with a > c | a/c | c/a | FALL | yes |
  | `REVERSE_SPLIT` | `shares_after` a, `shares_before` c, with a < c | a/c | c/a | RISE | **no** (recorded only) |
  | `CASH_DIVIDEND`, `RIGHTS`, `OTHER` | as stated | — | — | — | never tested, never a factor |

- **Example.** "One bonus share for every ten held" is `BONUS b=1 n=10`: shares 11/10, price 10/11. That is not a
  1:10 split.
- **Percentage bonus.** A bonus stated as a percentage uses a second convention, `bonus-percent/1`.
  - The field `bonus_percent` p must be an integer, and the quote must contain "p%" or the Arabic equivalent.
  - b/n = p/100, reduced; for example, 10% is 1/10, giving 11/10.
  - A non-integer percentage, or a ratio written only in words, is `NOT_TESTED: UNSUPPORTED_TERMS` in v1.
  - The reason: `value_in_quote` matches digits (Arabic-Indic included), not number words, and "10" does not match
    "10%".
- **Ratio checks.**
  - `terms_quote` must contain each integer; this is presence only.
  - The derived multipliers are stored as exact fractions, with the convention id (`bonus-b-per-n/1`,
    `split-after-before/1`).
  - The interpretation is recorded as the owner's assertion (`interpreted_by`) and is open to review.
- **Not supported in v1:**
  - Reverse splits: v1 has no case, and the two-sided test is not reviewed for them.
  - Fractional entitlements, cash-in-lieu, and actions with a cash or optional component. A notice whose terms depend
    on these is recorded with `NOT_TESTED: UNSUPPORTED_TERMS`.

**Dates.**
- **Kinds.** Each date is stored exactly as labelled, with a verbatim quote: `ex_date_stated`,
  `entitlement_cutoff_stated` ("holders at the end of session X"), `distribution_date_stated`,
  `notice_published_stated`.
- **Not legal determinations.** Neither a stated nor a derived date is ever shown as a legal ex-date.
- **Refused:** a quote missing from the saved page, a zero, missing or non-integer term, an unknown action type, and
  any host outside the table above.
- **No fitting.** Ratios and dates are inputs read from the artifact and compared exactly. They are never searched for
  over a candidate space, and no return-size threshold classifies a move as an action.

**History** (append-only `data/verification/ca_notices/<ISIN>.jsonl`).
- Each version records:
  - `record_id` (a content hash);
  - `action_key`, a stable id the owner issues per corporate action;
  - `kind`: `RECORD`, `CORRECTION` or `WITHDRAWAL`;
  - `supersedes`: an explicit `record_id`;
  - `reason`, required for corrections and withdrawals;
  - an optional `relation_quote` when the correcting notice states it;
  - `recorded_at` (UTC) and `recorded_by`.
- **Current version.** It is the latest version of an `action_key` that nothing supersedes.
  - Two current versions of one `action_key` with different terms or dates, and no explicit supersession, make it
    **AMBIGUOUS**: not tested until the owner records an explained correction.
  - A withdrawn version leaves the tested set but stays in history.
  - **Scope of AMBIGUOUS.** It covers only that `action_key`. Every other action in the window still needs its own
    result (section 6), so the ambiguity withholds eligibility.
- **Refused:**
  - `supersedes` pointing to a record of another `action_key`, or to an unknown record;
  - a missing published date. Without one, the version could never be available for decision-time use (section 7).
- **No inferred relations.** Relations are never inferred from similarity, and records with different `action_key`s
  are never merged.
- **Overlap** is computed by the notice evaluator itself, not by `event_drop_tests`.
  - It covers all current records of the ISIN, same date included.
  - Any two split or bonus actions whose effective sessions are within `EVENT_OVERLAP_DAYS` (10 days), or identical,
    are `INCONCLUSIVE: OVERLAP`.
  - The test is then called once per event. Without this, a wrong-ratio duplicate can pass: a 6% move recorded at
    both 103/100 and 106/100 gives DROP_SEEN for both.

## 4. Layer B: local consistency (v1, read-only)
**Effective session.**

| Basis | Rule | Label |
|---|---|---|
| `ex_date_stated` | the stated date itself | `STATED` |
| only `entitlement_cutoff_stated` X | the first trading session after X | `RESEARCH_ASSUMPTION` (owner decision 2) |
| neither | none | `NOT_TESTED: NO_EFFECTIVE_SESSION` |

**Session context.** The evaluator checks it before any test. If any check fails, the result is
`NOT_TESTED: SESSION_UNCERTAIN`.
- The series has a bar on the effective session itself, and on the session before it (for a derived session, X
  itself).
- **Both bars must show trading:** volume present and above 0, with no stale or quarantine flag. A carried-forward
  close is not a session observation; this replaces Qwen's STALE_PAIR.
- Each calendar day strictly between those two bars must be one of:
  - a Friday or Saturday (the Sun-Thu week, recorded as an UNVERIFIED calendar assumption);
  - a Sun-Thu day with a holiday row of status `VERIFIED` or `VERIFIED_OWNER_CAPTURE` in the calendar CSV, whether
    or not the day is inside the CSV's coverage.
- Any other intervening Sun-Thu day is uncertain: an UNVERIFIED row, or no row at all.
- **Calendar status.** The evaluator reads row status directly from `config/egx_calendar.csv`, because `EgxCalendar`
  carries no status. Every result records the CSV's sha256, its coverage, and the row status of each day used.
- **Window.** The evaluator decides `OUTSIDE_SERIES_WINDOW` itself: the effective session must be after the first bar
  and no later than the last.
- **Bar check.** After the test, the evaluator confirms that its `bar_before` and `first_bar_on_or_after` are the bars
  it pre-checked. On any mismatch the result is `NOT_TESTED: SESSION_UNCERTAIN`; the test is never allowed to slide.

**The test.**
- `event_drop_tests` is reused **unchanged**: its `ratio` is the share multiplier, and its date is the effective
  session. Its tolerance is the existing heuristic; this DR sets no new threshold.
- **Per-event result:**
  - the test's own `DROP_SEEN`, `NO_DROP` or `INCONCLUSIVE` (with reason);
  - or `NOT_TESTED`, with one reason: `UNSUPPORTED_TERMS`, `NO_EFFECTIVE_SESSION`, `SESSION_UNCERTAIN`,
    `DATE_AMBIGUOUS`, `LINKAGE_UNRESOLVED`, `CORROBORATING_ONLY`, `OUTSIDE_SERIES_WINDOW` or `WITHDRAWN`.
- **What each result means:**
  - `NOT_TESTED` and `INCONCLUSIVE` are missing or unresolved evidence, never a contradiction.
  - `NO_DROP` on a `STATED` session is a contradiction.
  - `NO_DROP` on a `RESEARCH_ASSUMPTION` session is reported as "contradicts the assumption". It withholds, but does
    not establish a basis contradiction.
- **v1 output.** A read-only report per ISIN (`egxlab staging ca-notice-report`). It holds:
  - every record version;
  - the per-event results with full lineage: record ids, capture shas, hosts, tiers, calendar fingerprint and series
    id;
  - the explicit statement "coverage: NOT EVALUATED; series suitability: unchanged".

  **The report's inputs and output:**
  - It covers every current EGX history series of the ISIN in the given store.
  - The store is opened with `Store.open_readonly` and is never written.
  - The report is written only to a new folder named by `--out`. It refuses a path inside any research home, the
    collector root or an existing evidence folder.
  - Notice pages are captured under the owner-capture rule id `ca-notice`.

## 5. Layer C: coverage (not in v1; owner decision required)
- **The problem.** Notices document individual actions; a set of them is not a register. Without a coverage
  determination, the absence of other documented actions proves nothing.
- **Owner decision.** Section 9 asks the owner to choose the mechanism.

## 6. Layer D: series suitability (v2, after the coverage decision; specified now so v1 fits)
**`event-source/2`, a new policy version.**
- **Candidates.** The acceptable Yahoo captures, under `event-source/1` unchanged, plus current notice records of a
  supporting tier.
- **Quarantined captures** stay excluded from the tested set. Their mask and diagnostic roles are unchanged.
- **Agreement.** When both kinds exist, each split or bonus from Yahoo inside the window must equal a current notice
  action exactly (session and exact multiplier), and the reverse within the Yahoo capture's horizon. Any difference
  makes the ISIN `AMBIGUOUS`. No tolerance applies.
- **Lineage.** The tested and excluded events are recorded one by one, with reasons, and hashed into the derivation.
  The adapter version is bumped.
- **Masks.** Every version and tier feeds `mask_event_dates`: each stated date and each effective session, derived
  ones included. This is conservative widening only.
- **Yahoo-only ISINs.** Until owner decision 9.3, an ISIN with no notice records keeps the `event-source/1` behaviour
  unchanged; no coverage is required. This is a known asymmetry, stated in the matrix reason.
- **Aggregation.** The notice route has its own aggregation. It never passes notice results to `basis_from_tests`,
  because that function would turn a derived-session NO_DROP into CONTRADICTED.

**When a notice-route series may be `EVENT_CONSISTENT`.** All of these must hold (fail-closed):
1. Coverage is established for the series window, which v1 cannot do. Every action the coverage artifact lists in
   the window has a notice record.
2. Every current record in the window has a supporting-tier `DROP_SEEN`. This applies whatever its tier, linkage,
   type or state, except `CASH_DIVIDEND`. Any other outcome withholds, including:
   - a reverse split, rights issue or `OTHER` action;
   - a record that is republisher-only, LINKAGE_UNRESOLVED, AMBIGUOUS, NOT_TESTED or INCONCLUSIVE.
3. At least one tested action exists in the window. With zero documented actions the series stays unresolved, unless
   the owner decides otherwise under 9.2.
4. There is no `NO_DROP` on a stated session. That gives `CONTRADICTED` and the existing BASIS_CONTRADICTED issue.
5. Every existing gate passes.

Any `RESEARCH_ASSUMPTION` session the result relies on is named in the matrix reason. Anything else gives
`EVENT_EVIDENCE_UNRESOLVED`, the existing status, with the reason named. The matrix reason lists the documented
actions, the tested sessions and the coverage window.

## 7. Point-in-time and history
- **Times kept separately for each version:**
  - `notice_published_stated`, the notice's own claim;
  - `captured_at`, when the owner saved the page;
  - `recorded_at`, when the lab recorded it;
  - `registered_at`, for the issuer-host link.
- **Availability.** A version is available to any later decision-time use at `as_of` only if `recorded_at <= as_of`,
  `captured_at <= as_of` and the published date is on or before `as_of`. The same holds for the registry entry it
  relies on.
- **No backdating.** Superseded versions remain, so a past view uses what had been recorded by then. A link recorded
  today is never treated as known earlier (the ARAB 223317 / 4154382 hazard).
- **Staged research** is not point-in-time (`quant/panel.py:41`). It uses current versions, and these times are
  recorded for future use.

## 8. Quarantine and boundaries
- **Quarantined captures** never supply a tested event or a positive signal. Their existing mask and diagnostic roles
  are documented in section 1 and not changed. No new eligibility veto comes from them.
- **Research status vs admission.** Research status (`VERIFIED_OWNER_CAPTURE` notices, `basis_status`, the matrix
  research columns) stays distinct from admission, which stays NOT_ADMITTED under its own gates.
- **Unchanged:**
  - the rules against deduplication and against zero-factor no-ops;
  - the rule against widening tolerances, including for the ARAB residual;
  - the rule that a missing list never means "no actions".
- **No claims** of real-data or investment validation.

## 9. Remaining owner decisions
1. **Approve the v1 scope** (section 11): layers A and B only, with no eligibility change.
2. **The coverage mechanism, needed before v2.** Recommended: a coverage record backed by an owner-captured artifact
   from a supporting tier that lists the issuer's capital changes over a stated window, such as an issuer
   capital-history statement or an EGX company disclosure list.
   - The record holds the window, a quote and the capture sha.
   - Suitability requires the window to cover the whole series.
   - Truncating a series to its covered window is the alternative. It needs panel changes and is not proposed now.
3. **Whether the same coverage rule should bind `event-source/1`.** Yahoo-based eligibility is also existential; it
   treats a provider's event list as coverage. This is moot today (no acceptable Yahoo capture), and it is not
   reopened here.

**Owner decisions needed at v2 approval, not for v1:**
4. Whether coverage with zero documented actions can make a series eligible. Proposed: no (section 6, rule 3).
5. Whether a derived-session (`RESEARCH_ASSUMPTION`) DROP_SEEN may carry eligibility. Owner decision 2 allowed the
   assumption for testing. Using it for eligibility goes further, so it must be confirmed explicitly.

## 10. How each review point is resolved
| Point | Resolution |
|---|---|
| Ratio semantics (Qwen C1; owner) | Section 3 table: action-specific fields, exact share and price multipliers, convention id, verbatim terms. |
| Direction, reverse split (C2) | The existing test is two-hypothesis on the log ratio, not literally drop-only. Reverse splits are still not tested in v1 (no case, not reviewed). Expected move is recorded. |
| Outcome vocabulary (C3) | Existing DROP_SEEN, NO_DROP and INCONCLUSIVE, plus one `NOT_TESTED` with reasons (section 4). Qwen's full state list is not adopted. Stale or missing bars are covered by the "both bars traded" pre-check (`SESSION_UNCERTAIN`). |
| Whole-series limit (C4; owner) | Structural: layers C and D; `EVENT_CONSISTENT` needs coverage and every documented action consistent; no eligibility in v1. |
| Date tolerance (C5; owner) | Removed. Same-action date differences are AMBIGUOUS until an explained correction. Different actions within 10 days, or on the same date, are INCONCLUSIVE under the evaluator's own overlap rule (section 3). |
| Calendar contradiction (C6; owner) | The session-context rule in section 4 records the calendar version and status; uncertain gives NOT_TESTED. Derived sessions are allowed as a labelled assumption (owner decision); their NO_DROP withholds but does not contradict. |
| Relations (C7, C14) | `action_key`, `supersedes`, `CORRECTION`, `WITHDRAWAL`, `reason`, `relation_quote`; nothing inferred. |
| Linkage (C8) | `linkage_basis` and `linkage_quote`; unstated is refused. |
| Integrity, authority, permission (C9) | Three separate attributes, with the attestation limit printed. |
| Republishers (C10; owner) | `REPUBLISHER` is corroborating only, by rule. COMI needs a CIB-domain capture (the Investegate copy only corroborates). |
| `usable` and the two vocabularies (C11) | Section 4: per-event results; section 6: selection status. SELECTED is not eligibility. |
| Precedence, sequencing (C12) | Section 6 agreement rule. Intake backlog item 2 (folder order) was already fixed by `event-source/1` (`70c8f77`), so it is not reopened. |
| Quarantine (C13; D4) | The existing mask and diagnostic influence is documented; no new veto (lead's qualification 4). |
| COMI example (C15) | Section 11: all premises unverified, no claim. |
| Tests (C16) | Section 11 list. |
| No fitting (C17; lead) | Section 3: no ratio, date or threshold search. |
| D1 date ambiguity | Owner: withholds (unresolved), never a contradiction. |
| D2 coverage | Remaining owner decision 2. |
| D3 derived session | Owner: allowed as a labelled research assumption. |
| D5 tiers | Owner: EGX/MCDR plus evidence-linked registered issuer hosts; the registry is owner-attested (stated). |
| D6 pilot | Owner: COMI. |
| D7 fractional / cash-in-lieu | Owner: unsupported in v1. |
| Large unexplained returns | Not used as evidence of an action; no threshold (lead's qualification 1). |

## 11. Bounded implementation scope (v1, only after approval)
**Files (new unless noted):**
- `src/egxlab/ops/ca_notice.py`: record validation, the append-only JSONL store, versions and relations, tiers and
  linkage. It reuses `ops/owner_capture.load_owner_capture` and `ops/rules_evidence.value_in_quote` /
  `quote_numbers`.
- `config/ca_notice_sources.json`: the exchange and depository host list only, **committed empty**. The owner fills it
  from evidence through a reviewed commit.
- `ops/ca_notice.py` also writes the append-only issuer registry `data/verification/ca_notices/issuer_registry.jsonl`
  (git-ignored). The lab sets `registered_at`, and each notice version freezes its tier, registry entry hash and
  host-list hash.
- `src/egxlab/staging/notice_events.py`: pure evaluation. Records, bars and the calendar CSV rows with their status go
  in; per-event results come out.
  - It decides session context, window and overlap itself.
  - It calls `collection.event_drop_tests` unchanged, once per event.
  - It checks that the test used the pre-checked bars.
- `src/egxlab/cli.py` (edited): `staging ca-notice-record`, `ca-notice-correct`, `ca-notice-withdraw` and the read-only
  `ca-notice-report`.
- `tests/unit/test_ca_notice.py`.

**Not touched:** `collection.py`, `matrix.py`, `quant/panel.py`, `ADAPTER_VERSION`, `event-source/1`, masks,
admission, the calendar, every home, the collector and `data/` contents beyond test temp folders.

**Acceptance tests:**
1. Ratios: bonus 1-for-10 gives 11/10 and 10/11; a 6-for-1 split gives 6 and 1/6. A reverse split is recorded and not
   tested.
2. Refusals: zero, missing or non-integer terms; unknown type; missing quote; unstated linkage; a non-exact,
   subdomain or IDN host; an unregistered issuer host.
3. Republishers and unregistered vendor hosts give `CORROBORATING_ONLY`.
4. History: correction, withdrawal, two current versions giving AMBIGUOUS, history preserved, no relation inferred
   from similarity.
5. Dates: stated, derived (`RESEARCH_ASSUMPTION`), neither; session context covering adjacency, a weekend, a verified
   holiday row, an UNVERIFIED row and outside calendar coverage, each giving the expected result.
6. Synthetic series: a stated-session drop gives DROP_SEEN; a no-move gives NO_DROP; a derived-session no-move is
   labelled as contradicting the assumption; gap, overlap and short history are INCONCLUSIVE.
7. The report opens the store read-only (file hash unchanged), and states that coverage is not evaluated and
   suitability unchanged. It refuses an `--out` path inside a home, the collector root or an existing evidence
   folder.
8. Lineage fields are present.
9. Review regressions:
   - **Overlap:** a 6% move recorded at 103/100 and 106/100 on one date, and two actions 3 days apart, give
     INCONCLUSIVE for both, in either input order.
   - **Stale bar:** volume 0 on a stated session gives SESSION_UNCERTAIN, not NO_DROP.
   - **Sliding:** a stated date with no bar, or an event on the first bar, gives NOT_TESTED, never a slid test.
   - **Percentage bonus:** "10%" gives 11/10. A number in words gives UNSUPPORTED_TERMS.
   - **Frozen tier:** a registry or host-list change does not reclassify an earlier version, and `registered_at` is
     set by the lab.
   - **Calendar status:** changing a calendar row from UNVERIFIED to VERIFIED_OWNER_CAPTURE changes the recorded CSV
     sha and the day status.
   - **Refusals:** a `supersedes` across action_keys, and a missing published date.
10. The existing focused suites pass: event-source selection, collection adapter, staged panel pinning, owner capture.

**Workers:** `egx-implementer` (Sonnet) builds, then `egx-reviewer` (Opus) reviews independently. Focused tests per
change, then the full suite once.

**After v1, each step a separate owner approval:**
1. The owner captures CIB's notice from CIB's own domain, registers the host with evidence, and records the action.
2. `ca-notice-report` runs read-only on `research_home_v14_eventsource_20261018`.
3. **The COMI premises are all unverified until that report:** the notice's terms and dates, 16 and 17 Dec 2025 as
   sessions, the bars on both days, and the earlier DROP_SEEN.

   16 and 17 Dec 2025 fall outside the 2026 calendar. They are adjacent days, so session context could be met by
   adjacency if both bars exist.
4. v2 (layer D) comes only after the coverage decision and its own review.

## 12. The deterministic-input milestone (owner-approved 2026-10-18), reconciled
| Step | State | Evidence |
|---|---|---|
| 1. Event-source selection `event-source/1` (`collection-adapter/4`) | **Implemented** (`70c8f77`) and **independently reviewed** (2 MEDIUM and 2 LOW findings fixed, INFO F5/F7 fixed, F6 INFO noted, not fixed) | `docs/evidence/quant_platform_2026-10-16/review_step1_event_source/REVIEW.md` |
| Comparison home | `research_home_v14_eventsource_20261018` exists. 2,353 raw inputs identical to v12; the 21 previously eligible ISINs are all NO_ACCEPTABLE_SOURCE, so **0 are eligible**. v13 is superseded. | `docs/evidence/event_source_selection_2026-10-18/` |
| 2. Pinned price inputs `staged-selection/1` | **Implemented** (`bf7c5a9`) and **independently reviewed** (4 LOW findings fixed; F6 INFO: cross-source panels allowed and recorded) | `docs/evidence/quant_platform_2026-10-16/review_step2_pinned_inputs/REVIEW.md` |

**Is exact pinning complete?**
- **Implemented for the one engine path that reads staged prices:** `quant.workbench.build_panel` → `panel.staged_panel`
  (verified by source search). It covers series pins, the deterministic tie-break, the recorded capture, raw sha, fetch
  time and event selection, and `replay_panel_spec`.
- **Replay is exact only on an unchanged store.** A changed store gives a visibly different digest.
- **Not yet exercised on real data.** A pin must name a SUITABLE_LIMITED series, and v14 has none. Pinning will first
  matter once some series is eligible again.
- **Experiments recorded before `bf7c5a9`** carry no pins and are not replayable through `replay_panel_spec`
  (append-only, unchanged).
- **Unfinished, outside this DR:** the COMI/INFI v4 loader histories are not imported into any home; no strategy
  evaluation has started; the admission gates (calendar UNVERIFIED, identity, permission UNDECIDED, RAW basis) are
  unchanged.
