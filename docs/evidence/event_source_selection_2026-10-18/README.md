# Event-source selection `event-source/1`: comparison with research home v12 (2026-10-18)

**Owner's decision (verbatim).** "quarantined captures must not supply corporate-action events used to establish research
eligibility. They remain available for explicitly labelled diagnostics. Missing acceptable evidence must produce an
unresolved result, not an empty event list interpreted as 'no actions.'"

## The rule (staging/collection.py, `collection-adapter/4`)
- **Candidates.** For each ISIN, every Yahoo capture, ordered by parsed UTC fetch time, then the timestamp text, then
  capture id, never by folder order.
- **Acceptable** only if all of these hold:
  - the raw file verifies and the app's own re-parse succeeds;
  - the capture quality is recognised, not quarantined and without contradictions;
  - there is no `instrument_type_mismatch` in quality.json errors or flags;
  - the fetch time is readable.
- **Outcomes:**
  - `SELECTED`: the latest acceptable capture that lists a split or bonus, with no conflict;
  - `AMBIGUOUS`: acceptable captures disagree, judged on events up to the earlier capture's fetch date;
  - `NO_ACCEPTABLE_SOURCE`;
  - `NO_EVENTS_LISTED`.
- **Effect on eligibility.** Only `SELECTED` events feed the event drop tests, so only they can make a series
  EVENT_CONSISTENT. Every other outcome gives `basis_status = EVENT_EVIDENCE_UNRESOLVED`, and the matrix rates the series
  NOT_SUITABLE, naming the selection status.
- **Recording.** `provenance.event_selection` holds the policy, the status, the selected capture id, raw sha and fetch
  time, and every candidate with its reasons. The record is hashed into the series derivation.
- **Diagnostics and masks.**
  - Events from non-acceptable captures are kept as `diagnostic_event_tests` labelled DIAGNOSTIC_ONLY.
  - `provenance.mask_event_dates` keeps the return masks as conservative as before (masks only).

## Comparison homes (each new; v12 and every existing home untouched)
| Home | Code | Collector | Raw inputs staged | DATE_CONFLICT | Close-only SUITABLE_LIMITED |
|---|---|---|---|---|---|
| `research_home_v12_calendar_20261018` | `bc4b903` (folder-order event source) | unchanged | 2,353 | 0 | **21** |
| `research_home_v13_eventsource_20261018` | step 1 before the review repairs (superseded) | unchanged | 2,353 | 0 | 0 |
| `research_home_v14_eventsource_20261018` | step 1 after the review repairs (this commit) | unchanged (fingerprint identical before and after) | 2,353 | 0 | **0** |

## The 21 v12 outcomes (`v12_v14_comparison.json`)
- **No data differences.** v12 and v14 staged exactly the same set of (source, symbol, raw sha256) inputs (2,353 each),
  so every change below is a **policy change**.
- **What happened to each.** For all 21 ISINs, every EGX history series is now `NO_ACCEPTABLE_SOURCE /
  EVENT_EVIDENCE_UNRESOLVED`. The ISINs are:
  - INFI, MPCO, IFAP, LUTS, ZMID, GGCC, NCCW;
  - GSSC, COSG, EFID, JUFO, SPIN, DSCW, RMDA;
  - MICH, EFIC, KZPC, EGAS, MFPC, COMI, ARAB.
- **Why.** In v12 each was EVENT_CONSISTENT only through "another source's raw payload". That source is the ISIN's
  single Yahoo capture, which is QUARANTINED (`instrument_type_mismatch`: Yahoo labels the instrument MUTUALFUND). Under
  the owner's decision it can no longer establish eligibility, and no acceptable source exists. The per-ISIN candidate
  reasons are in the JSON.
- **What did not change.** Price bars, DATE_CONFLICT (0), the 7-Oct label findings, the masks policy, admission
  (NOT_ADMITTED), and every gate other than the event source.

## Consequence
- **No staged EGX history is currently eligible for close-only research.** A stock becomes eligible again only through
  an acceptable corporate-action event source. Today that needs either a Yahoo capture with resolved identity and
  quality, or another reviewed event source. The second is not built.
- **Masks are unchanged.** Events from quarantined captures remain available as diagnostics and for conservative
  masks.
