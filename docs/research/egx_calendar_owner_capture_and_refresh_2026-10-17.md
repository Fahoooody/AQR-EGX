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
