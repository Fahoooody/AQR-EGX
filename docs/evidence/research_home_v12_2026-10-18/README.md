# Research home v12 under the corrected calendar (owner-approved, 2026-10-18)

**Owner's instruction.** "I approve importing a NEW research home from the current collector state under the corrected
calendar, read-only to the collector, to see whether the 7-Oct DATE_CONFLICTs clear. Do not edit existing homes."

## What was run
- **Driver.** `drive_v12.py` (this folder) ran at calendar commit `40e9fb8`. It refuses to run if the home exists.
- **Command.** `egxlab --mode real --home data/research_home_v12_calendar_20261018 staging import-collection
  --collector-root <egx_collection_v1>/data`.
  - The collector was read only through the app's own routes. `collector_bridge.fingerprint_inputs` was taken before
    and after the import, and the two are identical (`collector_unchanged: true`).
  - Existing homes v1-v11 were not opened for writing.
- **Calendar.** The shipped, corrected calendar: UNVERIFIED, no uncertain rows. Its fingerprint is in
  `v12_result.json`.
- **Scope.** Only the collection import ran. No price-candidate steps ran.
- **Afterwards.** The new home was read read-only (`mode=ro`) for issue counts and the 7-Oct quote findings, and through
  `staging.matrix.usage_matrix` on `Store.open_readonly`.

## Result (`v12_result.json`)
| | v11 (`research_home_v11_candidate_20261016`, old calendar) | v12 (corrected calendar) |
|---|---|---|
| DATE_CONFLICT issues | 49 ("write date 2026-10-11 is not the next session 2026-10-08") | **0** |
| 7-Oct quote findings | 49 UNEXPLAINED | 32 `QUOTE_IS_SESSION_AFTER_LABEL` with the 11 Oct history close MATCHING; 37 the same but NOT_YET_PUBLISHED; all PROVISIONAL ("calendar UNVERIFIED") |
| Close-only research (`SUITABLE_LIMITED`) | blocked for COMI and INFI | 21 ISINs, among them COMI (EGS60121C018), INFI (EGS01041C010) and ARAB (EGS694A1C018) |
| Recommendation | NOT_ADMITTED | NOT_ADMITTED (unchanged) |

- **Imported.** 2,428 staged series.
- **Other issues as recorded:**
  - COLLECTOR_QUARANTINE 106;
  - PROVIDER_INSTRUMENT_TYPE 94;
  - BASIS_INCONSISTENT 94;
  - QUALITY_STATE_UNRECOGNISED 12;
  - RAW_PARSE_MISMATCH 3;
  - SESSION_LABEL_UNVERIFIED 2,221. These are scoped to quote series, which the research checks exempt.
- **COMI and INFI series.** Each has one EGX history series that stays NOT_SUITABLE because of its own capture's
  BLOCKING issues.

## What this does and does not establish
- **Established.** With the corrected calendar the adapter's unchanged quote-label rule explains the 7-Oct quotes, and
  the matrix returns SUITABLE_LIMITED for close-only research on COMI, INFI and ARAB through its unchanged gates.
- **Not established:**
  - admission (the calendar is UNVERIFIED; basis RAW, identity, permission, survivorship and publication timestamps
    are unchanged);
  - any investment result.

  The matrix decides research eligibility only. Nothing here is VALIDATED.
- **Not included.** The price-candidate series (v4) were not imported into v12; that would be a separate, owner-approved
  step.
