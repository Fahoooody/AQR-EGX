# Evidence limits: what T2 can and cannot establish about the CIB (COMI) bonus event

No real notice was represented in this assignment. No source PDF or image was opened, no OCR was run, no transcript was
created or verified, nothing was marked OWNER_VERIFIED, and no record, registry entry or database was written. Everything
below concerns **capability**: what a T2 record could establish once the owner-only steps happen, and what it never can.

## 1. Event representation (what T2 adds)
- **With T2, once the owner has transcribed and verified the page-1 transcripts (T1, owner only), the pipeline can hold one
  record for this one action:**
  - the English ratio as written in words, through `bonus-words/1`. The committed pilot docs report the wording "one bonus
    share for every ten existing shares", which one template covers;
  - the Arabic decimal entitlement through `bonus-decimal-per-share/1`, provided its verified text fits the closed AR template
    "<d> سهم لكل سهم";
  - both as `parallel_versions` of one record. The owner must state `all_captured_versions_included`.
- **Agreement:**
  - if both resolve to 1/10, `terms_status` = AGREE;
  - stated dates are compared only where `dates_in` can parse both. The Arabic "16/12/2025" form is disclosed as
    `DATE_NOT_COMPARABLE` and never parsed.
- **Disclosed discrepancy, preserved:**
  - English 307,851,000 bonus shares against Arabic 307,085,100. The English text's capital figure, EGP 3,070,851,000, does
    not fit 307,851,000 either.
  - It can be stored only as `cross_version_discrepancies`, with verbatim quotes from each version. It is never resolved,
    selected, corrected or used to validate the ratio.
- **Fractional clause, preserved:**
  - Both versions state rounding in favour of smaller holders. T2 has no field for it and does **not** simplify it away.
  - Every T2-convention record is evaluated `NOT_TESTED: FRACTIONAL_HANDLING_NOT_RECORDED` until T3 adds
    `fractional_handling` and its fail-closed keyword scan.
- **Unsupported forms stay refused:**
  - a wording outside the closed templates;
  - a compound or ordinal word;
  - a decimal next to a currency or unit;
  - a decimal not written exactly as given;
  - a words quote containing digits;
  - a decimal quote stating more than one number.

  Adding a template is a reviewed change. These checks run on the text basis around the quote, so trimming a quote cannot
  hide a decoy.
- **Parallel linkage:** each language version must carry its own linkage quote that satisfies the record's linkage basis.
  This links a version to the security, not to this specific action (open item, `NEXT_ACTION.md`).

## 2. Issuer identity and linkage (not established)
- **What each source shows:**
  - The notices name "CIB" only: no ISIN, legal name or share class.
  - The share-information page states the ticker COMI and the legal name. That is the issuer identifying itself on its own
    host, not EGX or MCDR linkage. Its only `www.cibeg.com` occurrence is the print footer, which transcripts must omit.
- **What follows:**
  - So `www.cibeg.com` cannot be registered as the issuer host for the COMI ISIN.
  - Without registration the notice's tier is neither EXCHANGE_OR_DEPOSITORY nor ISSUER_REGISTERED. Recorded at all, it is
    only REPUBLISHER, which is never tested.
  - `ISSUER_AND_CLASS_IN_NOTICE` cannot be satisfied.
- **This is T4, owner only.** T2 changes none of it. No issuer–exchange linkage, ISIN mapping or share-class assertion is
  made here.

## 3. Historical coverage (not established)
- One notice is evidence about **this one event** (announced 3 Dec 2025; cutoff end of 16 Dec 2025; distribution 17 Dec 2025)
  and nothing else.
- **Unknown:**
  - every other COMI corporate action in any series window (bonuses, splits, dividends, rights);
  - whether any event lies within the overlap window of this one;
  - what is known before 3 Dec 2025 or after it;
  - all other issuers.
- Coverage stays `NOT_EVALUATED` (DR-013 Layer C is unapproved). No coverage period is claimed.
- The P0 finding stands: under the event-source policy, 0 of 224 ISINs and 0 of 2,428 series are SUITABLE_LIMITED.
- **Acquisition times:** the PDF CreationDate (18 Oct 2026, +03:00) and the footer URLs are owner-side assertions, not
  authenticated acquisition or origin evidence.
- No historical continuity of the issuer, ticker or URL is asserted.

## 4. Price-basis determination (not established)
- Even if the record were complete and tested, `evaluate` would yield only DROP_SEEN or NO_DROP from the existing 4-sigma
  heuristic, whose error rates are not validated. That is not proof of the price basis.
- **The effective session:**
  - would come from the cutoff as `RESEARCH_ASSUMPTION` (17 Dec 2025, not stated as an ex-date);
  - would be the first staged bar after 16 Dec 2025. That date lies **outside** the calendar's coverage (2026 only, every
    row UNVERIFIED), and the calendar does not establish whether 17 Dec 2025 was a session. The test would also need
    trading bars on both sides in the chosen series.
- No basis determination (`config/basis_determinations.json`) is changed or implied.

## 5. Eligibility and admission (unchanged)
- No series suitability, eligibility, mask, gate, calendar row, event-source policy or admission changes.
- DR-013 v2 is unapproved, and records are `research_only`.
- Nothing here authorises the COMI real-data pilot.
