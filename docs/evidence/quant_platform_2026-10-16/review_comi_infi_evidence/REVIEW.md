# Review: docs/research/comi_infi_evidence_2026-10-17.md (uncommitted)

Reviewer: egx-reviewer (Opus), read-only, 2026-10-17. Snapshot opened `mode=ro&immutable=1` only. Probes in this folder:
r1.py-r10.py (r10 ran `confirm_calendar_row` against a scratch copy of the calendar and scratch evidence roots; the
repo calendar was not touched). No repo, data/, collector, config or network writes.

## Findings

### F1 HIGH (E6): the "smallest next step" cannot be executed as written. CONFIRMED (r10.py)
- Doc: "Recommendations / Calendar" and "Smallest next step" (lines 149-152, 165-169): the owner saves EGX's 8 Oct
  notice in a normal browser, then "the lab runs `calendar-confirm` in a NEW home".
- Code: `confirm_calendar_row` (`src/egxlab/staging/admission_evidence.py:80-105`) loads evidence only through
  `rules_evidence._load_evidence` (`src/egxlab/ops/rules_evidence.py:293-317`). That needs a sidecar under
  `data/verification/rule_evidence/<rule_id>/` with `transport` LIVE (FIXTURE is refused), and only `egxlab rules
  verify-public --live` writes such sidecars. That command makes an automated, robots-honouring HTTP fetch, which EGX
  refuses.
- Probe: a browser-saved page is refused in both forms. With no sidecar: "no archived evidence". With a sidecar marked
  as an owner capture: "evidence sidecar has no valid transport kind (LIVE|FIXTURE)".
- The step is also not "in a NEW home". `calendar-confirm` rewrites `config/egx_calendar.csv` (`CALENDAR_CSV`, line 105
  `path.write_text`), which is repository-wide config and changes every home's calendar fingerprint.
- Failure scenario: the owner saves the page, and the only way to finish the step is to hand-write a sidecar with
  `"transport": "LIVE"`. That would falsify the provenance the gate relies on.
- Smallest fix: restate the step. Saving the page is necessary but not sufficient. Confirming it needs a reviewed,
  owner-approved route for owner-captured primary pages (a new evidence kind that records an owner capture and is never
  labelled LIVE), or a successful `verify-public --live` fetch. Say that `calendar-confirm` edits `config/` for all
  homes, and that the new home is only where the re-import happens.

### F2 MEDIUM (E2): "clears the 49 DATE_CONFLICT issues" is shown for 12, not 49. CONFIRMED (r2.py)
- Re-run of the unchanged `label_finding` over all 1,777 stored quote findings, using the adapter's own history choice
  (the series with the latest last session, `collection.py:767-770`):
  - with 8 Oct closed, exactly the 49 7-Oct quotes change, from UNEXPLAINED to QUOTE_IS_SESSION_AFTER_LABEL/PROVISIONAL;
  - 12 are MATCHES and 37 are NOT_YET_PUBLISHED;
  - no other finding changes and none gets worse;
  - the stored findings reproduce exactly.
- For the 37, the decisive check (`collection.py:640-643`: the next-session history close equals the quote) has not
  run. Only 12 ISINs have any EGX history bar on 11 Oct.
- A new home importing the current collector state will hold 11 Oct bars for them. Any mismatch would still raise
  DATE_CONFLICT. The doc's "without any override" holds; "clears the 49" is conditional.
- Smallest fix: "clears 12 on present evidence. The other 37 pass on the prevClose and calendar conditions; their
  11 Oct closes are untested until a history containing 11 Oct is imported."
- Also save the q5 output (there is no `q5_out.txt`) and list q5 in the Method (line 15 says q1-q4).

### F3 MEDIUM (E1, section 4): the 13 Oct reference history is itself collector-quarantined; the doc omits this. CONFIRMED (r3-r6)
- The 13 Oct EGX_PUBLIC_BETA series (COMI `ser_10fcd07ded7afbcb25d8`, and INFI's equivalent) carries two BLOCKING
  issues: COLLECTOR_QUARANTINE and QUALITY_STATE_UNRECOGNISED. The capture is PARTIAL_RESEARCH_ONLY, with 1 of 707 rows
  quarantined.
- The quarantined row is the 13 Oct bar (close 121.0, flags QUARANTINED_BY_COLLECTOR, incomplete_unverified). This is
  the bar behind the doc's line 39 corroboration ("quote labelled 12 Oct = history's 13 Oct bar").
- The candidate series keep that bar, re-flagged `same_day_after_close_reparsed`. "Identical in all 707 and 709
  sessions" (line 100) is true for close and volume, but the source series is blocked, and the doc presents it as the
  carrier of the EVENT_CONSISTENT result to "carry over" (line 171).
- The 11 Oct bar (122.7, volume 1,290,739) is not quarantined, so the core E1 conclusion stands.
- Failure scenario: the proposed carry-over is implemented as "copy the 13 Oct series' status". The candidate then
  becomes research-eligible on a determination taken from a quarantined capture, and the reason it was quarantined is
  never recorded.
- Smallest fix:
  - disclose the quarantine and the 13 Oct row's status;
  - mark the 13 Oct comparison as using a collector-quarantined, same-day row;
  - specify that the carry-over transfers only the event drop-test results (dates 2023-2026, none touching 13 Oct) with
    their provenance, and that the reviewer checks the quarantine reason.

### F4 LOW (E3): the calendar evidence cites weak items and omits the strongest. CONFIRMED (r1, r7, r8)
- Table line 59 cites the "fetches of 9, 10 and 11 Oct" ending at 7 Oct. The history route publishes with a variable
  lag:
  - the 7 Oct 17:30 UTC fetch ends at 5 Oct;
  - the 11 Oct 17:30 UTC fetch lacks the 11 Oct bar, and 11 Oct certainly traded.

  These fetches are therefore weak evidence. The decisive items:
  - (a) the 13 Oct fetches jump from 7 to 11 Oct for all 12 ISINs that have one, and no staged bar on 2026-10-08 exists
    anywhere;
  - (b) not cited: all 49 quotes written 11 Oct 15:35 carry prevClose equal to the 7 Oct close. This is EGX's own
    previous-close field, and it is the stronger "no session between" signal;
  - (c) the 8 Oct evening quote still showed 7 Oct data, while the 11 Oct quote updated the same day.
- The doc also does not mention a known pattern (`docs/research/collection_integration_2026-10-06.md:290-296`): in
  2026, EGX data contradicts 8 other calendar rows.
  - No ISIN has a bar on 7 May, 31 May, 18 Jun, 2 Jul or 27 Aug (0 of 69).
  - All 69 have bars on the listed holidays 17 Jun, 30 Jun and 26 Aug.

  This both supports the inference method (market-wide zeros on substitute holidays) and shows the calendar issue is
  wider than 8 Oct.
- 6 Oct as a session is well supported: 51 of 69 ISINs have a 6 Oct bar, and the 6 Oct evening quote shows 6 Oct
  trading.
- The stated strength ("strong-indirect plus secondary; primary missing") is honest overall.
- Smallest fix: replace the 9-11 Oct fetches with (a) to (c); add one line referencing the other contradicted rows.

### F5 LOW (E4): the INFI 1.61 corroboration is overstated as independent and specific. CONFIRMED (captures re-read)
- The arithmetic holds. 0.25 / 0.1553 = 1.6098, and 0.25 / 1.61 = 0.15528, which rounds to 0.1553.
- DivvyDiary's own page says "Stock Splits 0", "No splits history available" and "no known stock splits". So it did
  not copy Yahoo's event list as such. But its adjusted amounts must come from some upstream adjustment-factor feed,
  whose independence from Yahoo's vendor is unknown. The page also contradicts itself: it shows adjusted amounts while
  listing no events.
- The check constrains only the cumulative factor between the 27 May 2024 record date and DivvyDiary's data date. A
  single 1.61 event, or the same factors at other dates, fits equally well.
- The truly independent leg is EGX's own unadjusted history, which shows drops of 0.872 and 0.709 on exactly
  20 Feb 2025 and 18 Feb 2026. The doc lists those drops, but does not say that they, not DivvyDiary, fix the dates.
- Uncited extra consistency: DivvyDiary's 2025 amount 0.1786 x 1.4 = 0.250, if the 2024 dividend was EGP 0.25
  (not captured).
- Smallest fix: call it "consistent with the product 1.15 x 1.4; independence of DivvyDiary's adjustment source
  unknown; dates rest on EGX drops plus Yahoo's list". Keep the events unconfirmed (the doc already does).
- The COMI event is CONFIRMED from the capture (sha256 4d0b9458...8208). The text states:
  - 1 bonus share per 10;
  - capital EGP 30,708,510,000 -> 33,779,361,000, an increase of 3,070,851,000;
  - "307,851,000" bonus shares: the doc's typo diagnosis is right, since 3,070,851,000 / 10 = 307,085,100;
  - distribution Wed 17 Dec 2025 to holders at the end of Tue 16 Dec.

### F6 LOW (E5): the Yahoo terms paraphrase drops a qualifier. CONFIRMED (capture re-read)
- Line 123, "using content to build databases or feeds". The clause reads: "to create any database, archive, ... data
  feed ... that competes with or constitutes a material substitute for the Services".
- The automated-collection clause ("any automated means ... for any purpose without our express, prior permission")
  and the commercial-purpose clause are paraphrased accurately. The recommendation still holds on the automated-collection
  clause alone.
- Fix: add "that competes with or substitutes for the Services".

### F7 INFO (E2): PROVISIONAL and the other kinds; the doc's claims hold. CONFIRMED (r2, r3) and code read
- The PROVISIONAL status of a label finding is stored only inside the SESSION_LABEL_UNVERIFIED evidence. No gate reads
  it (grep: its only other consumer is the pilot path, `pilot.py:650`).
- SESSION_LABEL_UNVERIFIED (BLOCKING, raised for every quote, `collection.py:719`) is scoped by `series_ids` to the
  quote series:
  - `issue_applies`, `core.py:217-220`, keeps it off the histories;
  - matrix research exempts it (`matrix.py:42,122`);
  - admission never picks a quote while a dated history exists (`core.py:388-390`).
- DATE_CONFLICT has no `series_ids`, so it is ISIN-wide (`collection.py:723-725`).
- With it gone, the issues still applicable per series are:
  - EGX histories of 6-11 Oct: none;
  - 13 Oct history: COLLECTOR_QUARANTINE and QUALITY_STATE_UNRECOGNISED (F3);
  - candidates: none, though they stay blocked on basis "no determination";
  - YAHOO_CHART: BASIS_INCONSISTENT, PROVIDER_INSTRUMENT_TYPE and COLLECTOR_QUARANTINE.
- A minor citation: the rule spans `collection.py:624-647`, not 624-637 (line 44); the MATCH condition is at 640-643.

### Checked with no finding
- E1: COMI quote labelled 7 Oct: 122.7, prevClose 124.65, 3,740 trades, volume 1,290,739, writeTime 202610111535.
  This equals the 13 Oct history's 11 Oct bar (122.7, 1,290,739); the 7 Oct bar is 124.65.
- The quote labelled 12 Oct (121, 5,613,699) equals the 13 Oct bar.
- INFI quote labelled 7 Oct: 123.8, volume 56,524, prevClose 129.14. This equals the 11 Oct bar; the 7 Oct bar is 129.14.
- All 49 DATE_CONFLICT issues share the one stated `why`.
- The URLs are as the doc states (`price-volume-points` and `market-watch`). No EGX bar has `adj_close`; Yahoo bars all do.
- The Zawya capture says what the doc says (sha256 5c6e6832...6eef).
- Decypha shows INFI / EGS01041C010 with announcements dated 2026-10-15.
- The identity section does not overclaim.

## Claims
| # | Claim | Verdict |
|---|---|---|
| 1 | 122.7 and 124.65 are the same security, field and basis, from different sessions (11 vs 7 Oct) | CONFIRMED |
| 2 | The quote's label lags one session; the 11 Oct bar (and the 13 Oct bar) match | CONFIRMED (the 13 Oct bar is a collector-quarantined row, F3) |
| 3 | All 49 share the `why`; as stored, all are UNEXPLAINED | CONFIRMED |
| 4 | With 8 Oct closed: 49 x SESSION_AFTER_LABEL, 12 MATCHES, 37 NOT_YET_PUBLISHED, all PROVISIONAL | CONFIRMED (independent re-run, adapter's history choice) |
| 5 | The adapter would not raise DATE_CONFLICT; no other kind blocks via PROVISIONAL | CONFIRMED (for the current evidence; 37 still to be tested, F2) |
| 6 | "Clears the 49 DATE_CONFLICT issues without any override" | PARTLY (12 shown; 37 conditional) |
| 7 | 8 Oct closed / 6 Oct a session; strength stated | CONFIRMED in substance; supporting items mis-chosen (F4) |
| 8 | CIB 1-for-10, 17 Dec 2025; share-count typo | CONFIRMED |
| 9 | INFI 2025/2026 events "corroborated indirectly" | PARTLY (product only; independence unknown, F5) |
| 10 | What the consistency check can and cannot establish | CONFIRMED (reasonable and complete) |
| 11 | Identity not documented; nothing contradicts | CONFIRMED |
| 12 | Yahoo terms paraphrase | PARTLY (database clause qualifier dropped, F6) |
| 13 | Candidates identical to the 13 Oct series; no re-run needed | PARTLY (identical close and volume; the source series is quarantined, F3) |
| 14 | Next step: browser-saved page, then `calendar-confirm` in a new home | NOT CONFIRMED (refused by code; writes repo config, F1) |
| 15 | Nothing changed; original hash unchanged | NOT CHECKED (original not opened, by instruction) |

Tool calls: 33.

## Lead disposition (2026-10-17, the session that ran the review; not part of the independent report)

Evidence: read-only snapshot of the v11 home (`immutable=1` backup into scratch; original unchanged), public research by
a general-purpose worker (requested model sonnet), review by `egx-reviewer` (requested model opus). The lead
re-checked F1 in `staging/admission_evidence.py:80-105` and `ops/rules_evidence.py:293-317` before correcting.

| ID | Disposition in `docs/research/comi_infi_evidence_2026-10-17.md` |
|---|---|
| F1 HIGH | CORRECTED: the "smallest next step" now states that `calendar-confirm` accepts only LIVE evidence and rewrites the shared calendar for all homes; a browser-saved page is necessary but not sufficient; the owner decides between one authorised live fetch and a separately reviewed owner-capture route (never labelled LIVE). No sidecar may be hand-written. |
| F2 MEDIUM | CORRECTED: shown to pass for 12 of 49 (11 Oct history MATCHES); the other 37 depend on the 11 Oct bar in a new import. q5 is listed and its output saved. |
| F3 MEDIUM | DISCLOSED: the 13 Oct reference history carries COLLECTOR_QUARANTINE and QUALITY_STATE_UNRECOGNISED (its 13 Oct bar); only event drop-test results may be carried over to the candidate series. |
| F4 LOW | ADDED: the strongest calendar evidence (7 -> 11 Oct jump in all 12 histories, the 49 prevClose matches) and the 8 other 2026 rows EGX's data contradict. |
| F5 LOW | CORRECTED: the INFI 1.61 check fixes only the combined factor after 27 May 2024; independence from Yahoo is unknown. |
| F6 LOW | CORRECTED: the Yahoo database clause is qualified (competing or substitute databases/feeds). |
| F7 INFO | Citation corrected to `collection.py:624-647`. |

Nothing was changed in records, `config/`, homes or code. Captures stay outside the repo (third-party pages).
