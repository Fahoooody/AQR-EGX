# DR-013 COMI pilot, result after the owner's PDF saves (2026-10-18; appended; PILOT_REPORT.md unchanged)

## Result: BLOCKED at layer A (no notice record possible under v1); report not run
The owner saved the three pages as PDFs (Microsoft Print To PDF). They were preserved byte for byte in the
**isolated** pilot capture folder only. No issuer could be registered, so no notice was recorded and the one
authorised report was not run. A refused or untestable result is the valid outcome here; nothing was relaxed to get
past it.

## Evidence preserved (pilot only: `data/pilot_dr013_comi_20261018/captures/ca-notice/`)
| File (owner) | sha256 | Bytes | URL (printed browser footer) | `captured_at` (PDF CreationDate) |
|---|---|---|---|---|
| `bonus shares.pdf` (English notice) | `d3bacec8e2ae8eb75dc2638e9facad421264282519ff2d6f0f49619a7a070d3f` | 635,598 | https://www.cibeg.com/en/newsroom/news/12-3-2025-cib-bonus-shares-distribution-2025 | 2026-10-18T17:16:49+03:00 |
| `Bonus shares ar.pdf` (Arabic notice) | `1edac9945e197a75ed0297856f6c51a2a3c7f2c770841ac099fc4f965b473866` | 1,114,438 | https://www.cibeg.com/ar/newsroom/news/12-3-2025-cib-bonus-shares-distribution-2025 | 2026-10-18T17:17:27+03:00 |
| `print.pdf` (share-information page) | `1cfdcb23c854a713aec6c88599a570d86919b1e006bbdb0e7ca70edc0889a586` | 1,013,508 | https://www.cibeg.com/en/about-us/share-and-bank-information | 2026-10-18T17:17:55+03:00 |

- **Capture route.** `egxlab rules owner-capture --rule-id ca-notice --evidence-root <pilot>/captures`: OWNER_CAPTURE,
  never LIVE.
- **Hashes.** They match the owner-side intake manifest and the files on the owner's desktop, before and after.
- **Labelling of the sidecar fields:**
  - `captured_by` comes from the PDF author ("mo fahd");
  - `browser` was not stated by the owner (the PDF producer is Microsoft Print To PDF);
  - the URL and time are the footer and the embedded metadata. Both are owner-side assertions, not authenticated
    origin or redirect evidence.

## Notice content (visual reading of the rendered pages; NOT machine-extracted, NOT used as quotes)
- **English** (3 Dec 2025):
  - "one bonus share for every ten existing shares", written in words;
  - distribution on Wednesday 17 Dec 2025, for shareholders until the end of the Tuesday 16 Dec 2025 session;
  - "Any fractional shares resulting from the allocation will be rounded in favor of smaller shareholders";
  - the capital increase is EGP 3,070,851,000 through **307,851,000** bonus shares;
  - no ex-date is stated.
- **Arabic** (3 Dec 2025):
  - 0.1 share per share;
  - **307,085,100** shares, at a nominal EGP 10 each;
  - the entitlement covers holders and buyers to the end of the Tuesday 16/12/2025 session; distribution on
    Wednesday 17/12/2025;
  - a fractional rounding clause in favour of small shareholders;
  - distribution via MCDR after the listing committee approves listing the new shares.
- **The share counts disagree between the two languages: 307,851,000 (EN) vs 307,085,100 (AR).** The Arabic figure
  equals the EGP 3,070,851,000 increase at par 10. Both are preserved; neither was chosen or corrected.
- **Share-information page:** EGX ticker COMI and the legal name "Commercial International Bank - Egypt (CIB)". This
  is issuer self-identification on the same host, not independent EGX/MCDR corroboration.

## Precise v1 outcome (commands and results)
1. **The text path is blind to these PDFs** (`pdf_text_path_check.json`):
   - `ca_notice._capture` (via `rules_evidence.page_text`) decodes each PDF as raw bytes, giving 310,189, 729,384
     and 562,990 characters respectively.
   - None of the probe strings occur in any of them: "bonus", "cib", "cibeg", "commercial international bank",
     "december", "0.1", the English ratio sentence, the Arabic title word, the ISIN, "comi".
   - The PDFs carry no extractable text layer (pypdf on the owner side: 0 characters on every page).
2. **One isolated registry attempt.** The quote was a visual reading of print.pdf page 2, labelled as such in
   `recorded_by`:
   `egxlab staging ca-notice register-issuer --root <pilot>/notices --evidence-root <pilot>/captures --isin EGS60121C018 --issuer-name "Commercial International Bank - Egypt (CIB)" --host www.cibeg.com --evidence 1cfdcb23…a586 --quote "Commercial International Bank - Egypt (CIB)" ...`
   → `REFUSED: registry quote does not occur verbatim in the captured page` (rc=2). The pilot notices folder is still
   empty.
3. **Not attempted (dependent):**
   - `record`, which would be refused at the host tier because the host is unregistered;
   - `--republisher`, which the owner excluded;
   - `report`, which would test nothing.
4. **Even with a text layer, v1 would still not produce a test:**
   - the English ratio is written in words, which the validator refuses (`value_in_quote` finds no digits);
   - the Arabic "0.1 share per share" fits neither `bonus-b-per-n/1` nor `bonus-percent/1`, and using another
     number from the text would be borrowing;
   - the fractional rounding clause is outside v1's simple-action scope, which gives `NOT_TESTED: UNSUPPORTED_TERMS`
     at best.

## Unchanged (`state_after_pdf_intake.json`, 2026-10-18T14:25:52Z)
- v14 home files: sha and size identical.
- Collector `fingerprint_inputs`: identical.
- `config/ca_notice_sources.json` and `config/egx_calendar.csv`: unchanged.
- The production `data/verification/ca_notices` and `owner_captures/ca-notice` do not exist.
- The home copy is unchanged, and so are the supplied PDFs.
- No code, tolerance, calendar, quarantine, eligibility or admission change.

## Smallest justified next step
**One separately reviewed DR-013 amendment, decision record first, no code.** It has to answer three questions,
because all three block COMI independently:
- **(a) PDF text.** Provenance-aware PDF text or OCR transcription for owner captures: source-PDF hash, transcript
  hash, method and version, page references, and explicit owner verification of the transcription.
- **(b) Ratio wording.** Whether a ratio written in words, or as a decimal per-share entitlement, may be represented,
  and how it is verified without substituting digits.
- **(c) Fractional rounding.** Whether a rounding clause in favour of small holders leaves the price multiplier within
  the simple-action scope or keeps the notice NOT_TESTED.

**Alternative:** accept COMI as NOT_TESTED under v1 and close the pilot. A plain-HTML re-save would remove only
blocker (a).
