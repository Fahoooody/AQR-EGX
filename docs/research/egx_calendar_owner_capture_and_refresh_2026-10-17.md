# EGX calendar: OWNER_CAPTURE outline, the eight 2026 discrepancies, and a calendar-refresh proposal (2026-10-17)

This is documentation only. Nothing here is implemented. No record, calendar row, home, gate or `config/` file was
changed. It follows the owner's option-(a) instruction after the authorised live fetch was refused (`3763792`;
`docs/research/comi_infi_evidence_2026-10-17.md`, last section). The identity, price-basis and permission gates are
unchanged.

## 1. Smallest honest owner-capture workflow (OWNER_CAPTURE) — outline, not implemented

**Why it is needed.** `staging calendar-confirm` accepts only archived evidence whose sidecar says `transport: LIVE`
(`staging/admission_evidence.py:98`), and only `rules verify-public --live` writes that. EGX's server drops automated
requests, as it did on 6 Oct and 17 Oct 2026. A page the owner saves in a browser therefore cannot enter today, and it
must never be disguised as LIVE.

**What the owner saves.**
1. The page: EGX's own notice of the closure, or its trading calendar. On the English or Arabic site of
   `egx.com.eg` (for example `Trading_Calendar.aspx`), or the EGX news page announcing the 8 Oct 2026 suspension.
   Secondary reports (Zawya, Arab Finance) do not qualify.
2. How: in a normal browser, without logins and without circumventing anything. Save it as a "complete web page" or
   "Save as PDF" (print), so the printed date and the URL bar are visible. Record:
   - the exact URL;
   - the browser and its version;
   - the local date and time of the save;
   - for a PDF, whether the browser's print header shows the URL and date.
3. One file per notice, unedited.

**How it would be hashed and indexed (proposed).**
- A command such as `egxlab rules owner-capture --rule-id cal-egx-trading-calendar-2026 --file <saved> --url <url>
  --captured-at <ISO> --captured-by <owner>` would copy the file into a NEW content-addressed folder,
  `data/verification/owner_captures/<rule_id>/<sha256>.<ext>`.
- Beside it, it would write a sidecar `<sha256>.json` holding:
  - `transport: "OWNER_CAPTURE"` (never `LIVE`);
  - `url`, `captured_at`, `captured_by`, `browser`, `sha256`, `size`, `content_type`;
  - `recorded_at` (the lab's clock);
  - `http_status: null` (unknown to the lab);
  - a statement that the lab did not fetch the page.
- Folders and sidecars would be append-only: a second capture of the same notice is a second file. Nothing in
  `data/verification/rule_evidence/` would be touched.

**What the gate would accept, and what it would still refuse (proposed rules).**
- **Accept:** a confirmation of one calendar date from an OWNER_CAPTURE item only when all of these hold:
  - the file re-hashes to its sha256;
  - the operator's verbatim quote occurs in the page text and names that date;
  - the page's host is an EGX host (`egx.com.eg` or `beta.egx.com.eg`);
  - the owner's identity and capture time are recorded.

  The resulting calendar row would carry `verification: VERIFIED_OWNER_CAPTURE`, which is distinct from `VERIFIED`
  (LIVE). Whether admission treats both as verified is the owner's decision (below).
- **Refuse:**
  - a non-EGX host, which includes secondary news, aggregators and government public-sector decisions (exchange
    closure needs an exchange notice);
  - a quote that is missing or does not name the date;
  - a modified file;
  - a sidecar claiming LIVE;
  - any attempt to confirm a date from price-data absence alone;
  - coverage (the whole-year list) unless the page is the complete calendar for that year.

**Review and decision record needed.** A short DR, for example "DR-012 owner-captured primary evidence", stating that
the lab cannot prove the page came from the URL, and that the owner's attestation is the evidence. The DR must also
cover whether `VERIFIED_OWNER_CAPTURE` satisfies the admission calendar gate or only research use. The implementation
then needs an independent `egx-reviewer` review: no path may label an owner capture LIVE, and refusal tests must cover
each rule above.

**Shared calendar and existing homes.** `calendar-confirm` rewrites `config/egx_calendar.csv`, which every home reads,
so a confirmation affects all homes from then on.
- Existing homes keep their recorded issues: issues are insert-only, and nothing resolves them in place.
- The new calendar takes effect only for a **new** home imported afterwards. The calendar's fingerprint is part of
  each series' derivation identity, so the new import gives new series ids, and old homes stay as historical
  records.

## 2. The eight other 2026 calendar discrepancies (read-only evidence)
Price data: the latest `EGX_PUBLIC_BETA` history of each of the 69 ISINs that have one in the v11 snapshot (read-only
copy; script `evidence_v11_readonly/q6.py` in the notes folder). EGX trades Sunday to Thursday.

| Date (weekday) | Current calendar row | EGX price data (69 ISINs covering the date) | Explicit closure or notice evidence | Uncertainty |
|---|---|---|---|---|
| 7 May (Thu) | none (a normal session) | 0 with a bar, 69 without | none — absence in price data only | high: a route-wide gap is possible (the route has shared gaps, e.g. 2023-12-28 to 2024-01-14); possibly a moved holiday, not established |
| 31 May (Sun) | none (a normal session) | 0 with, 69 without | none — absence in price data only | high: possibly an extended Eid al-Adha closure (the calendar lists 26-28 May), not established |
| 17 Jun (Wed) | holiday, UNVERIFIED (Islamic New Year, aggregators) | 69 with a bar, all with volume > 0 | none found | low that the exchange traded (positive volume in every ISIN); the holiday row looks wrong |
| 18 Jun (Thu) | none (a normal session) | 0 with, 69 without | none — absence in price data only | medium: the pattern (holiday traded Wed, next Thu missing) suggests a move to Thursday, but absence alone does not prove a closure |
| 30 Jun (Tue) | holiday, UNVERIFIED (June 30 Revolution) | 69 with, all volume > 0 | none found | low that the exchange traded; the row looks wrong |
| 2 Jul (Thu) | none (a normal session) | 0 with, 69 without | none — absence in price data only | medium: same moved-to-Thursday pattern; unproven |
| 26 Aug (Wed) | holiday, UNVERIFIED (Prophet's Birthday) | 69 with, all volume > 0 | none found | low that the exchange traded; the row looks wrong |
| 27 Aug (Thu) | none (a normal session) | 0 with, 69 without | none — absence in price data only | medium: same moved-to-Thursday pattern; unproven |

**Explicit notices vs absence.**
- **Explicit:** the only explicit closure evidence found for any 2026 date is the secondary report of EGX's own
  statement for **8 Oct** (Zawya / Arab Finance).
- **Positive evidence of trading:** bars with positive volume on 17 Jun, 30 Jun and 26 Aug, and on 6 Oct.
- **Absence only:** for the other five dates the evidence is only that no bars exist. Absence is consistent with a
  closure, but also with a provider gap, so it must not confirm a holiday on its own.

The pattern was first noted in `docs/research/collection_integration_2026-10-06.md:290-296`. None of these rows is
changed here.

## 3. Proposed milestone: separately reviewed calendar refresh (not started)
- **Scope.** All 2026 rows of `config/egx_calendar.csv`:
  - the eight dates above;
  - 6 and 8 Oct;
  - the remaining aggregator-only holidays;
  - the coverage row.

  Optionally 2023-2025 for the history window, where route-wide gaps exist.
- **Evidence standard.**
  - A **holiday** (closed) needs an explicit EGX notice, either LIVE or, if DR-012 is approved, OWNER_CAPTURE.
  - A **session** needs an explicit EGX notice, **or** positive-volume EGX bars across all covered ISINs, recorded as
    `session_evidenced_by_trading` with the capture ids. This is a new evidence kind, so the DR must allow it.
  - Absence of bars never confirms a holiday. It becomes `uncertain` with the counts recorded.
  - Government public-sector decisions and aggregators are leads only.
- **Process.**
  1. Collect the evidence: read-only queries, plus owner captures if approved.
  2. Prepare a proposed CSV diff with one evidence citation per row.
  3. Run an independent `egx-reviewer` review of each row against its evidence.
  4. The owner approves the diff.
  5. Apply it through `calendar-confirm` (or its reviewed extension), never by hand-editing the CSV.
- **Effect on existing homes.** None in place: issues are insert-only and series ids depend on the calendar
  fingerprint. A **new** home imported after the refresh is evaluated under the new calendar.
- **Effect on DATE_CONFLICT.** With 8 Oct confirmed closed, the adapter's unchanged rule explains all 49 7-Oct quotes:
  12 shown to MATCH the 11 Oct close, and 37 pending that bar in the new import. They then stay PROVISIONAL only
  while other calendar CONFLICT rows remain. Any quote whose label still cannot be explained stays BLOCKING.
- **What stays blocked regardless:**
  - price basis RAW for recommendation (no official EGX basis statement);
  - dated identity evidence (no `security_versions`);
  - source permission (EGX terms unread; UNDECIDED);
  - survivorship;
  - publication timestamps.

  Admission and ABSTAIN stay unchanged, and research eligibility is decided only by the matrix in a new home.

## Next step (stop here)
Owner decision on DR-012, which would permit owner-captured EGX notices labelled OWNER_CAPTURE, and on whether
`VERIFIED_OWNER_CAPTURE` counts for the admission calendar gate or only for research. Both the DR-012 implementation
and the calendar refresh would then be separate, independently reviewed milestones.

(Superseded in part: the owner approved DR-012 as research-only; see `docs/decisions/DR-012-owner-captured-evidence.md`.)

## 4. Update (2026-10-17, later): observed holidays explain all eight discrepancies and 6/8 Oct
The owner's research (`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\egypt_observed_holidays_research_20261017\RESEARCH.md`,
read only) reports Egypt's practice since 2020 of moving many midweek holiday observances to Thursday, with Eid
al-Fitr, Eid al-Adha and Christmas excepted then. A targeted public-research pass (Sonnet worker) then looked for each
2026 date individually. Its captures and their index (URL, UTC capture time, sha256, publication date, scope,
PRIMARY/SECONDARY) are kept outside the repo, in the notes folder `evidence_captures/holidays_2026/`. EGX's sites were
not contacted (the authorised live attempt had already been refused). The lead re-read the primary pages for 7 May
and 2 Jul.
- **Three scopes kept apart:**
  - **government:** Prime Minister decrees and Cabinet statements, published on cairo.gov.eg = PRIMARY for government
    and public-sector days off;
  - **banks:** CBE notices, found only in press reports = SECONDARY;
  - **EGX trading:** press reports of EGX statements = SECONDARY, plus EGX's own price data.

  No EGX-hosted notice was captured for any date.
- **Price data:** the 69 ISINs' latest EGX histories in the read-only v11 snapshot (`evidence_v11_readonly/q7.py`,
  `q7_out.txt`).

| Date | Calendar row now | Nominal holiday | Government observance (PRIMARY unless noted; publication date) | Banks (SECONDARY) | EGX trading closure evidence | EGX bars | Conclusion (confidence) |
|---|---|---|---|---|---|---|---|
| Thu 7 May | none | Labour Day, Fri 1 May | Thu 7 May paid holiday, public and private sectors (Cairo Governorate, 23 Apr; decree 22 Apr) | closed 7 May (Egypt Telegraph, 29 Apr) | EGX suspended work 7 May (Egypt Telegraph, 5 May; one outlet) | 0/69 | closed, observed Labour Day (high) |
| Sun 31 May | none | Eid al-Adha | Tue 26 May to Sun 31 May paid holiday (Cairo Governorate, 19 May) | CBE suspended (Cairo Governorate relaying Al-Ahram, 1 Jun) | EGX suspended over Eid (same 1 Jun page; no day-by-day EGX notice) | 0/69 | closed, Eid span (medium-high) |
| Wed 17 Jun | holiday (UNVERIFIED, aggregators) | Islamic New Year | moved to Thu 18 Jun (Ahram Online, 8 Jun; Arab Finance, 9 Jun; SECONDARY, no decree text found) | — | — | 69/69, volume > 0 | session (high, price data) |
| Thu 18 Jun | none | observed Islamic New Year | as above | closed 18 Jun (Egypt Telegraph; Hapi Journal, 11 Jun) | EGX management announced 18 Jun a holiday (Hapi Journal, 11 Jun); a futures launch moved because of it (Arab Finance, 9 Jun) | 0/69 | closed (medium-high) |
| Tue 30 Jun | holiday (UNVERIFIED) | June 30 Revolution | moved to Thu 2 Jul (Cairo Governorate, 24 Jun; PM Decree 1986/2026 of 23 Jun, decree record on IDSC DSpace) | — | — | 69/69, volume > 0 | session (high) |
| Thu 2 Jul | none | observed June 30 | as above; private sector extended by the Ministry of Labour (Ahram, 25 Jun) | closed 2 Jul (Le Petit Journal, one outlet) | EGX statement halting sessions 2 Jul (Banker News, 1 Jul; one outlet) | 0/69 | closed (high) |
| Tue 25 Aug | none | Prophet's Birthday (12 Rabi al-Awwal 1448) | moved to Thu 27 Aug (Cairo Governorate, 18 Aug) | — | — | 69/69 | session (high) |
| Wed 26 Aug | holiday (UNVERIFIED) | none: the calendar's date is off by one (the nominal date was 25 Aug) | — | — | — | 69/69, volume > 0 | session (high); the row is wrong |
| Thu 27 Aug | none | observed Prophet's Birthday | as above | closed 27 Aug (CBE via Ahram Online and Arab Finance, 19 Aug) | EGX suspended 27 Aug (Arab Finance, 24 Aug) | 0/69 | closed (high) |
| Tue 6 Oct | uncertain (CONFLICT) | Armed Forces Day | moved to Thu 8 Oct (Cairo Governorate, 30 Sep; government and public sector only) | — | — | 51/51 | session (high) |
| Thu 8 Oct | uncertain (CONFLICT) | observed Armed Forces Day | as above | — | EGX suspends 8 Oct, resumes 11 Oct (Zawya / Arab Finance; Al Wafd, 8 Oct) | 0/12 (the 7 to 11 Oct jump) | closed (high) |

**Findings.**
- Nominal-versus-observed dates explain **all eight** discrepancies and the 6/8 Oct conflict, each established
  individually. Each moved holiday has its own 2026 announcement. The only exception is Eid (31 May), which is a span,
  not a move.
- One aggregator row is wrong outright: 26 Aug should never have been a holiday, as the nominal date was 25 Aug.
- For every date, the EGX closure evidence is secondary press reporting plus EGX's own price data, and government
  decrees cover government and public-sector employees only. No date has an EGX-hosted notice. So none can become
  VERIFIED (LIVE), and none can become VERIFIED_OWNER_CAPTURE (DR-012 accepts only EGX hosts) without the owner saving
  EGX's own pages.
- The unchanged rows agree with EGX's data: 23 Jul (a Thursday, not moved) and 26-28 May have no bars.

## 5. Smallest reviewed calendar-correction proposal (not applied)
**Principle.** Correct the calendar's **content** to the best available evidence, and keep **every corrected row
UNVERIFIED**. The rows rest on government decrees, secondary EGX reports and price data, not archived EGX evidence. That
is the same verification level as today's aggregator rows, so `calendar_status` stays UNVERIFIED and admission and
ABSTAIN stay blocked. No row may be marked VERIFIED or VERIFIED_OWNER_CAPTURE by this correction.

**Proposed diff to `config/egx_calendar.csv`** (applied only after review and the owner's approval; one commit):

| Change | Date | Row after | `source` / `note` content (abridged) |
|---|---|---|---|
| add | 2026-05-07 | holiday, UNVERIFIED | observed Labour Day (nominal Fri 1 May); PM decree announced 22 Apr (Cairo Governorate, 23 Apr); EGX suspension reported (Egypt Telegraph, 5 May); 0/69 EGX bars |
| add | 2026-05-31 | holiday, UNVERIFIED | Eid al-Adha span 26-31 May (Cairo Governorate, 19 May); EGX and CBE suspension reported (1 Jun); 0/69 bars |
| remove | 2026-06-17 | (normal session) | nominal Islamic New Year moved to 18 Jun; 69/69 bars (recorded in the 18 Jun note) |
| add | 2026-06-18 | holiday, UNVERIFIED | observed Islamic New Year (nominal 17 Jun); Ahram Online 8 Jun, Arab Finance 9 Jun; EGX holiday reported (Hapi Journal, 11 Jun); 0/69 bars |
| remove | 2026-06-30 | (normal session) | nominal June 30 Revolution moved to 2 Jul; 69/69 bars (recorded in the 2 Jul note) |
| add | 2026-07-02 | holiday, UNVERIFIED | observed June 30 (PM Decree 1986/2026; Cairo Governorate, 24 Jun); EGX halt reported (Banker News, 1 Jul); 0/69 bars |
| remove | 2026-08-26 | (normal session) | wrong date in the aggregator list (nominal Prophet's Birthday 25 Aug); 69/69 bars |
| add | 2026-08-27 | holiday, UNVERIFIED | observed Prophet's Birthday (nominal 25 Aug); Cairo Governorate, 18 Aug; EGX suspension reported (Arab Finance, 24 Aug); 0/69 bars |
| change | 2026-10-06 | removed (normal session) | nominal Armed Forces Day moved to 8 Oct (recorded in the 8 Oct note); 51/51 bars |
| change | 2026-10-08 | holiday, UNVERIFIED (was uncertain) | observed Armed Forces Day (nominal 6 Oct); Cairo Governorate, 30 Sep; EGX suspension reported (Zawya / Arab Finance; Al Wafd, 8 Oct); 0/12 bars |

Each note carries the nominal date, the publication date of each source and its class (PRIMARY government or SECONDARY
EGX report), and the capture sha256 from the index. A removed row's evidence lives in its observed partner's note, in
this document and in git history.

**Representation (point 5 of the instruction).**
- *Nominal vs observed* fits in the existing `note` column. No code reads the nominal date.
- *Scope* (government, banks, EGX) is not a separate column, but a row means **EGX closed**, and the sources say what
  they cover.
- *When the closure became known* has no column. No code path needs it today:
  - research replays take sessions from the bars themselves (`pipeline.py:197`), not from `EgxCalendar`;
  - staging uses the calendar after the fact (quote labels, gaps, freshness at evaluation time);
  - the only point-in-time consumer, `research/prospective.py:208`, credits a target as a session only when the whole
    calendar is VERIFIED.
- **No schema change is recommended.** A gap would arise only if a future feature used the calendar at decision time.
  Then an additive `announced_on` column (the publication date of the notice), empty for older rows, should be added
  with that feature.

**Expected effects.**
- **Existing homes:** none. Issues are insert-only, and the calendar fingerprint is part of each series' derivation
  identity (`test_collection_adapter.py:687`).
- **A new home** imported from the current collector state after the correction:
  - **DATE_CONFLICT:** the 49 7-Oct quotes are explained by the unchanged rule; 12 already shown to MATCH the 11 Oct
    close, 37 pending that bar. They are labelled PROVISIONAL ("calendar UNVERIFIED"), which no research gate reads.
  - **Gap masks:** returns across 7 May, 31 May, 18 Jun, 2 Jul and 27 Aug stop being treated as missing sessions, and
    bars on 17 Jun, 30 Jun and 26 Aug stop sitting on "holidays".
  - **Freshness counts:** session counts change wherever a corrected date falls in the window.
  - **Research eligibility** is still decided only by the matrix: basis, raw check, parse, blocking issues. Admission
    stays blocked: the calendar is UNVERIFIED, and identity, permission, basis RAW, survivorship and publication
    timestamps are unchanged.

**Regression tests for that commit.**
1. Pin the corrected rows, each still UNVERIFIED, with no `uncertain` row for 6 or 8 Oct; `calendar_status`
   UNVERIFIED (not VERIFIED).
2. `collection.label_finding` with the shipped calendar on synthetic quotes: a quote labelled 7 Oct, written 11 Oct,
   with prevClose equal to the 7 Oct close, is QUOTE_IS_SESSION_AFTER_LABEL. The same quote with an 8 Oct session is
   UNEXPLAINED (built from a tmp calendar).
3. Gap and mask behaviour: a synthetic history without bars on 18 Jun, 2 Jul or 27 Aug has no gap there, and one with
   a bar on 17 Jun is unaffected.
4. `test_calendar_revision_changes_the_derivative_identity` still holds.
5. Admission with the shipped calendar stays blocked (`test_admission_evidence.py:56`, `:107`).
6. Re-run the tests that load the shipped calendar:
   - `test_candidate_integration.py:124, 127, 240`;
   - `test_collection_adapter.py:166` and its matrix assertions;
   - `test_admission_evidence.py` (its 6/8 Oct fixtures are tmp calendars, so they are unaffected).

**Review.** An independent `egx-reviewer` review of the diff against the cited evidence, row by row, then the owner's
approval. The correction is applied as one commit to `config/egx_calendar.csv`. A later EGX-hosted capture (LIVE, or
owner capture under DR-012) can then raise individual rows to VERIFIED or VERIFIED_OWNER_CAPTURE.

**Owner approval needed:** this diff, as a content correction kept UNVERIFIED. Nothing has been applied.

### 5a. Corrections after the independent review (`egx-reviewer`, opus; notes `review_dr012/REVIEW.md`, part B)
- **Calendar status changes from CONFLICT to UNVERIFIED** when the 6 and 8 Oct `uncertain` rows go. The reviewer
  applied the proposed rows to a scratch copy of the calendar, and two existing tests then failed. Both pin the
  CONFLICT reason text:
  - `tests/unit/test_staging_core.py::test_uncertain_holiday_makes_counts_provisional`;
  - `tests/unit/test_staging_pilot.py::test_real_daily_report_over_pilot_abstains_with_research_only_reasons`
    (expects "calendar CONFLICT" and `CALENDAR_UNVERIFIED:CONFLICT`).

  The correction commit must update their expected reason text to UNVERIFIED, with an assertion that admission and
  ABSTAIN still hold. Only the reason text changes; admission stays blocked.
- **Complete regression list.** Eight test files use the shipped calendar, and all must pass in the correction commit:
  - `test_admission_evidence.py`, `test_candidate_integration.py`, `test_collection_adapter.py`;
  - `test_price_candidate_adapter.py`, `test_price_candidate_integration.py`;
  - `test_snapshot_session_evidence.py`, `test_staging_core.py`, `test_staging_pilot.py`.

  The integration tests need `scripts/` and the fixtures present: run them from the repo, not from a partial copy.
- **Further effects to state and test.** Corrected holidays change the gap span that the split check measures
  (`sessions_spanned`, `staging/collection.py:205`), which can move an event test between DROP_SEEN and INCONCLUSIVE.
  They also change the candidate's `gap_sessions` diagnostic (`staging/price_candidate.py:439`). The correction commit
  must re-run the event drop tests on a synthetic case spanning a corrected date.
- **Citations.**
  - The 8 Oct "Al Wafd" source comes from the owner's research (search-returned text); it is not one of this
    session's captures. The captured sources for 8 Oct are Cairo Governorate (30 Sep) and Zawya / Arab Finance.
  - "Volume > 0" was checked on the read-only snapshot, separately from `q7.py`, by the lead and by the reviewer:
    17 Jun, 30 Jun, 25 Aug and 26 Aug 69/69; 6 Oct 51/51.
  - The reviewer re-hashed all 26 captures against the index, and the primary pages for 7 May, 31 May, 2 Jul, 27 Aug
    and 8 Oct agree with the table.
  - The 18 Jun EGX "announcement" is only a related-article teaser without a year, so its rating stays medium-high.
- **Evidence location.** The cited captures currently live only in the session notes folder. Before any sha256 is
  cited in `config/egx_calendar.csv`, the correction commit must copy them, unchanged, into a new git-ignored
  evidence folder in the lab, for example `data/verification/calendar_research_20261017/` with its index, so that the
  config cites files the lab holds.
- **Interaction with DR-012.** Applying this correction removes the 6 Oct `uncertain` row, so a later owner-capture
  session confirmation for 6 Oct would be refused ("no uncertain row"). That is harmless, because 6 Oct then is a
  normal session, and it is noted in DR-012.

What holds, per the review: keeping the corrected rows UNVERIFIED is honest and weakens no gate (admission at
`core.py:428` and `prospective.py:208` both need VERIFIED; the matrix's research rules do not read the calendar). The
gap-mask effect is confirmed at `quant/panel.py:111` and `:294`, and the "no schema change" conclusion holds.

## 6. Applied (owner-approved, 2026-10-18)
The section 5 diff is applied to `config/egx_calendar.csv` in one commit. Every touched row is UNVERIFIED with an empty
`primary_source`.
- **Rows.** Holidays added: 7 May, 31 May, 18 Jun, 2 Jul and 27 Aug. 8 Oct changed from uncertain to holiday. Removed:
  17 Jun, 30 Jun and 26 Aug, and the 6 Oct uncertain row.
- **Calendar status.** UNVERIFIED (was CONFLICT). Admission and ABSTAIN stay blocked.
- **Evidence.** The captures were copied unchanged into `data/verification/calendar_research_20261017/` (36 files,
  `MANIFEST.json`, git-ignored) before any hash was cited.
- **Wording.** Government pages are cited as the Cairo Governorate portal relaying a named outlet, not as decree text
  (review F1).
- **Tests.**
  - Five tests that pinned the old shipped calendar now keep their behaviour on tmp calendars with uncertain rows.
  - `tests/unit/test_calendar_correction_2026.py` pins the complete holiday set, the sessions, `next_session`, the
    7-Oct label rule, gaps, the split span and blocked admission.
- **Review.** `egx-reviewer` (opus) found no HIGH or MEDIUM; its LOW items are fixed or recorded. Record:
  `docs/evidence/quant_platform_2026-10-16/review_calendar_correction/REVIEW.md`.
- **Checks.** The full suite passes: 1942 passed, 4 skipped.
- **Follow-ups (owner approval needed):**
  - the 6/8 Oct note in `config/market_rules_checks.json:70`;
  - the coverage row's "Aggregator list" note.
- **Existing homes are unchanged.** The 49 DATE_CONFLICTs clear only in a new home imported under this calendar.
