# COMI / INFI evidence: the 7 Oct conflict, calendar, identity, corporate actions and provider terms (2026-10-17)

Owner-authorised evidence milestone, continuing from `9c1be12` and the plan
`docs/research/comi_infi_blockers_plan_2026-10-17.md`. **Nothing was changed.**
- No record was edited; no gate, admission or ABSTAIN rule was changed.
- No import, collection, schedule or paid service was used.
- No engine code was touched.

## Method
- **Read-only inspection.** `data/research_home_v11_candidate_20261016/egxlab.sqlite` was in DELETE journal mode with
  no WAL file. It was opened `mode=ro&immutable=1` (no locks, no side files) and copied with SQLite's backup API into
  the session scratch folder. Every query ran on that copy.
  - Original sha256 `293f465a...78748c9a`: unchanged, with the same mtime and directory listing before and after.
  - Copy sha256 `f1d4f907...c5ab31`.
  - Scripts and outputs (outside the repo): notes folder `evidence_v11_readonly/` (`snap.py`, `q1-q5.py`, `q*_out.txt`).
- **Public research.** A Sonnet worker made plain fetches, saved what it relied on, and recorded the URL, UTC time and
  sha256. The captures are third-party pages and stay outside the repo, in the notes folder
  `evidence_captures/captures_index.md`.
  - The lead re-read the two decisive captures: the 8 Oct suspension and CIB's bonus release.
  - Several hosts refused access (below). Nothing was bypassed.
- **Refused hosts, recorded and not bypassed:**
  - `egx.com.eg` (calendar, terms, homepage): connection reset.
  - `beta.egx.com.eg/en/home`: "Request Rejected" (web firewall).
  - `cibeg.com` newsroom: bot challenge.
  - `ticker.app` and `tradinghours.com`: HTTP 403.

  No EGX-primary page, MCDR page or FRA page could be captured.

## 1. The 7 Oct conflict: 122.7 vs 124.65 (COMI); 123.8 vs 129.14 (INFI)
- **Stored issue** (`staged_issues`, evidence field `why`): "write date 2026-10-11 is not the next session 2026-10-08".
  The COMI quote labelled 7 Oct had close 122.7, prevClose 124.65, 3,740 trades and volume 1,290,739, with writeTime
  `202610111535`. All 49 DATE_CONFLICT issues in v11 share this exact reason.
- **Same security, field and basis.** Both prices are EGX closes for ISIN EGS60121C018, both come from
  `beta.egx.com.eg`, and neither series has an adjusted-close field.
  - The quote endpoint is `/api/bff/egx/market-watch`. The history endpoint is
    `/api/bff/egx/price-volume-points?isin=EGS60121C018`.
  - EGX's history fetched on 13 Oct has an **11 Oct** bar with close **122.7** and volume **1,290,739**, identical to
    the quote.
  - The quote labelled 12 Oct (close 121, volume 5,613,699) equals the history's **13 Oct** bar.
  - INFI behaves the same way: the quote labelled 7 Oct (123.8, volume 56,524) equals the history's 11 Oct bar.
- **Finding.**
  - Neither value is wrong: 124.65 is the 7 Oct close and 122.7 is the 11 Oct close.
  - The market-watch quote's date label is the **previous** session's date, one session behind its own data.
  - The adapter's rule (`staging/collection.py:624-647`) already allows exactly this case: a quote describes the next
    session when its prevClose matches. It failed only because the calendar treats Thu 8 Oct as a session.
  - With 8 Oct closed, the next session after 7 Oct is Sun 11 Oct, which equals the write date, and the 11 Oct history
    close equals the quote. All conditions of the rule then hold.
- **Checked by running the unchanged rule.** The script (notes `evidence_v11_readonly/q5.py`) runs on the snapshot
  copy, with an in-memory calendar copy in which only 8 Oct changes from uncertain to closed; `config/` is untouched.
  - **As stored:** all 49 quotes are UNEXPLAINED.
  - **With 8 Oct closed:** all 49 are `QUOTE_IS_SESSION_AFTER_LABEL`. For 12, including COMI and INFI, the 11 Oct
    history close MATCHES. For 37, the latest history fetch has no 11 Oct bar yet (NOT_YET_PUBLISHED).
  - All 49 stay PROVISIONAL ("calendar CONFLICT") while the calendar has unverified CONFLICT rows.
  - The adapter raises DATE_CONFLICT only for UNEXPLAINED findings (`collection.py:722-725`), so none would be raised.

## 2. Calendar: 6 and 8 Oct 2026
| Session | Evidence | Class | Says |
|---|---|---|---|
| Thu 8 Oct | EGX `price-volume-points`, captured by the owner's collector: the 13 Oct histories jump from 7 to 11 Oct for all 12 ISINs that have them; no stored bar anywhere is dated 8 Oct. The 9-11 Oct fetches prove little, as the history route lags (the 11 Oct fetch lacks 11 Oct, which traded) | provider data (EGX), indirect | no trading on 8 Oct |
| Thu 8 Oct | all 49 market-watch quotes written on 11 Oct carry a prevClose equal to the 7 Oct history close | provider data (EGX), indirect | the session before 11 Oct was 7 Oct |
| Thu 8 Oct | Arab Finance via Zawya, https://www.zawya.com/en/capital-markets/the-egyptian-exchange-halts-trading-on-october-8-for-armed-forces-day-1510656 (captured 2026-10-17, sha256 `5c6e6832...6eef`) | secondary, citing an EGX statement | EGX suspends trading Thu 8 Oct; resumes Sun 11 Oct |
| Tue 6 Oct | EGX history has a 6 Oct bar (COMI close 125.16, volume 2,342,336) | provider data (EGX) | trading took place on 6 Oct |
| Tue 6 Oct | same Zawya article | secondary | the paid public holiday was moved from Tue 6 Oct to Thu 8 Oct |
| EGX 2026 holiday list | https://www.egx.com.eg/en/Trading_Calendar.aspx | primary, **refused** (connection reset) | not obtained |

EGX's data also contradict 8 other 2026 rows of `config/egx_calendar.csv`:
- none of 69 ISINs has a bar on 7 May, 31 May, 18 Jun, 2 Jul or 27 Aug;
- all 69 have bars on the listed holidays 17 Jun, 30 Jun and 26 Aug.

This pattern was already noted in `docs/research/collection_integration_2026-10-06.md:290-296`.

**Finding.** The evidence is consistent: 6 Oct was a session and 8 Oct was not. Both are `uncertain, CONFLICT` rows in
`config/egx_calendar.csv`. The aggregators' 6 Oct holiday is contradicted by EGX's own data, and the adapter currently
treats 8 Oct as a session. Primary EGX confirmation is still missing.

## 3. Identity (dated evidence per interval)
- The v11 home holds **no** `security_versions` rows at all (count 0), so no dated REAL identity exists there.
- The candidate packages record identity as `VALID_CANONICAL` (`origin: saved_original`):
  - COMI.CA = "Commercial International Bank-Egypt (CIB)", ISIN EGS60121C018;
  - INFI.CA = "Ismailia National Food Industries", ISIN EGS01041C010.
- Public sources, all secondary:
  - Decypha shows INFI, ISIN EGS01041C010, Ismailia National Food Industries (Foodico), with announcements to 15 Oct 2026;
  - DivvyDiary shows the same ISIN and ticker;
  - CIB's own December 2025 release names Commercial International Bank (Egypt) SAE.

| Interval | COMI evidence | INFI evidence |
|---|---|---|
| Oct 2023 - Oct 2026 | issuer name current (CIB release, Dec 2025); ISIN not shown in any capture | ticker, ISIN and name current (Decypha, DivvyDiary); listed since 2010 (search summary, not captured) |
| any rename, ticker or ISIN change | none found; continuity not affirmatively documented | none found; continuity not affirmatively documented |

**Finding.** No source affirmatively documents identity continuity for each interval, and the identity gate stays
unmet. Nothing found contradicts continuity.

## 4. Corporate actions and what the consistency check establishes
| Security | Event (as tested) | Price evidence in EGX's own history | Event evidence |
|---|---|---|---|
| COMI | 17 Dec 2025, 1.1 | close 117.5 (16 Dec) -> 103.8 (17 Dec), ratio 0.8834 (expected 0.9091 if as traded), DROP_SEEN | **CIB's release** (primary text republished by Investegate, https://www.investegate.co.uk/announcement/rns/commercial-international-bank-egypt-sae-gdr-reg-s---cbkd/cib-bonus-shares-distribution-2025-/9273952, sha256 `4d0b9458...8208`): 1 bonus share per 10; capital EGP 30,708,510,000 -> 33,779,361,000; distributed 17 Dec 2025 to holders at the end of the 16 Dec session. Mubasher (secondary) confirms 1-for-10 and 307.08 M shares; the release's "307,851,000" is inconsistent with its own capital figures, so likely a typo |
| INFI | 8 Feb 2024, 1.1 | ratio 0.8975, DROP_SEEN | Yahoo event list only (unverified) |
| INFI | 20 Feb 2025, 1.15 | ratio 0.8720, DROP_SEEN | Yahoo list; **indirect secondary corroboration** (next row) |
| INFI | 18 Feb 2026, 1.4 | ratio 0.7094 (expected 0.7143), DROP_SEEN | Yahoo list; **indirect secondary corroboration** (next row) |
| INFI | cash dividend EGP 0.25 for 2023 (record date 27 May 2024; Arab Finance, secondary) | — | DivvyDiary's adjusted figure for the same dividend is 0.1553: 0.25 / 0.1553 = 1.61 = 1.15 x 1.4, the two later events. This fixes only the **combined** factor after 27 May 2024, not the dates or the individual ratios. The upstream feed behind DivvyDiary's adjusted amounts is unknown and may not be independent of Yahoo, although DivvyDiary itself lists no splits. The independent evidence for the dates is EGX's own price drops |

- **Stored check results.** The reviewed check (`collection.basis_from_tests`, collector adapter/3) already ran during
  the v11 import:
  - every EGX_PUBLIC_BETA history of COMI and INFI is **EVENT_CONSISTENT** (every tested event DROP_SEEN);
  - the YAHOO_CHART series are **INCONSISTENT** (NO_DROP), as an adjusted series would be.
- **No re-run needed.** The candidate series' bars are identical, in all 707 and 709 sessions, to the 13 Oct collector
  series that carry these results, so re-running the check on the copy would reproduce them. The candidate series
  show "no determination" only because the integration does not carry the basis status over.
- **Disclosure (review F3).** That 13 Oct collector history itself carries two BLOCKING issues, COLLECTOR_QUARANTINE and
  QUALITY_STATE_UNRECOGNISED (capture PARTIAL_RESEARCH_ONLY). Its one quarantined row is the 13 Oct bar (121.0), the
  bar used above to show "quote labelled 12 Oct = 13 Oct bar". The candidates keep that bar, re-flagged
  `same_day_after_close_reparsed`. The 11 Oct bar is not quarantined, so the 7 Oct explanation is unaffected. Only the
  event drop tests, none of which touch 13 Oct, may be carried over.
- **What the check establishes.** At each tested date, EGX's close behaves as an unadjusted (as-traded) price, and
  Yahoo's as an adjusted one.
- **What it cannot establish:**
  - events missing from the list (absence proves nothing);
  - that no adjustment was applied at other dates;
  - an exact ratio (it is a z-score heuristic whose error rates are not validated);
  - an official RAW basis, which needs an EGX statement.
- The INFI ex-dates and ratios are not confirmed by any primary source, and the 8 Feb 2024 event has no corroboration
  at all.

## 5. Provider and terms
- **Actual provider.** For the history, candidate and quote series it is EGX's beta website API, as recorded in each
  series' `source_url` and the candidate's identity block. The `YAHOO_CHART` series are Yahoo's
  `query1.finance.yahoo.com/v8/finance/chart` endpoint. The EGX domain shows who serves the data; it does not show a
  licence.
- **EGX terms.** Not obtained: every egx.com.eg and beta.egx.com.eg page refused automated access. Nothing can be said
  about what EGX permits. The refusal of automated access is a fact on its own.
- **Yahoo** (https://legal.yahoo.com/us/en/yahoo/terms/otos/index.html, primary, sha256 `4bcdd540...b2a257`). Its
  general terms prohibit, without express permission:
  - collecting data by automated means;
  - using content to build databases or feeds that compete with or substitute for Yahoo's services (the clause is
    qualified);
  - commercial reuse.

  No terms specific to the chart endpoint were found.

## Evidence matrix
| Question | Answer | Strength | Source |
|---|---|---|---|
| 122.7 and 124.65: same security, field and basis? | yes; different sessions (11 Oct vs 7 Oct) | strong (exact close and volume match) | v11 snapshot (EGX history and quote) |
| Why DATE_CONFLICT? | quote label lags one session; calendar wrongly treats 8 Oct as a session | strong | stored `why`; adapter rule |
| 8 Oct 2026 | closed | strong-indirect (EGX data) plus secondary (EGX statement reported) | snapshot; Zawya/Arab Finance |
| 6 Oct 2026 | session | strong-indirect (EGX bar) plus secondary (holiday moved) | snapshot; Zawya |
| Identity continuity Oct 2023 - Oct 2026 | not documented; nothing contradicts | weak | secondary listings; none in v11 |
| COMI 17 Dec 2025 1-for-10 | confirmed; EGX series unadjusted there | primary (issuer release) | Investegate (CIB) |
| INFI 2025 and 2026 events | corroborated indirectly | secondary | DivvyDiary vs Arab Finance |
| INFI 2024 event | unconfirmed | Yahoo only | — |
| EGX terms | unknown | — | refused |
| Yahoo terms | automated collection and databases prohibited without permission | primary | legal.yahoo.com |

## Unresolved questions
1. EGX's own notice for 8 Oct and its official 2026 holiday list (the hosts refuse automated access).
2. Dated identity evidence (ISIN and ticker per year) for both securities.
3. Primary confirmation of INFI's events (8 Feb 2024, 20 Feb 2025, 18 Feb 2026) and ratios.
4. EGX's terms of use for its website and beta API.

## Recommendations
- **Calendar.** EGX's own history establishes the facts in substance: 6 Oct traded, 8 Oct did not. The gate, however,
  requires a LIVE primary capture; see "Smallest next step". EGX's data also contradict 8 other 2026 calendar rows
  (finding F4 of the review), so a reviewed calendar refresh is due, not only for October.
- **Corporate-action sources.** Prefer, in this order:
  - issuer releases (CIB's is available);
  - EGX disclosure notices (the owner can capture them manually, as automated access is refused);
  - MCDR notices.

  Treat Yahoo's event list as a lead, never as evidence.
- **Identity sources.** Issuers' dated annual reports or prospectuses naming the ISIN, plus EGX's listing page saved by
  the owner. Secondary listings (Decypha, DivvyDiary) are supporting only.
- **Permission.** Keep EGX_PUBLIC_BETA UNDECIDED until the owner has read EGX's terms in a browser. Yahoo's general
  terms do not permit automated collection without permission, so YAHOO_CHART should not be used beyond its current
  research-only, non-admitted role.

## Smallest next step (corrected after the independent review, F1)
- **What the code requires.** `egxlab staging calendar-confirm` (`staging/admission_evidence.py:80-105`) accepts only
  archived evidence whose sidecar says `transport: LIVE` (`ops/rules_evidence.py:293-317`). Only the lab's own
  `rules verify-public --live` fetch writes such a sidecar. It also rewrites `config/egx_calendar.csv`, which **every**
  home uses, not only a new one.
- **So a page the owner saves in a browser is necessary but not sufficient.** The reviewer tried one against a scratch
  calendar copy, and the code refused it. Hand-writing a LIVE sidecar would falsify the evidence the gate relies on and
  must not be done.
- **Owner decision needed (one):**
  - (a) Authorise one live `rules verify-public --live` fetch of EGX's 8 Oct notice or 2026 calendar. EGX refused
    automated access in this research, so it may fail.
  - (b) Approve a separately reviewed route for owner-captured pages. It would record them as owner captures, never as
    LIVE, and its rules would need a decision record and an independent review.

  Either path then edits the shared calendar for all homes, which is also the owner's call.
- **What would follow.** A new home re-imports the current collector state. The adapter's unchanged rule then explains
  the 7 Oct quotes:
  - for the 12 ISINs whose history already has the 11 Oct bar, the rule is shown to pass (MATCHES);
  - for the other 37, the check that the 11 Oct history close equals the quote has not run, and the result depends
    on that bar in the new import.
- **Separate and not started:** the candidate series' missing basis status. A small reviewed code change could carry
  over the identical collector series' **event drop-test results** only. The 13 Oct collector history itself carries
  COLLECTOR_QUARANTINE and QUALITY_STATE_UNRECOGNISED (finding F3), which must not be carried over.

## Authorised live fetch (owner, 2026-10-17): refused
The owner authorised one live `egxlab rules verify-public --live` fetch of EGX's 8 Oct notice or 2026 trading calendar.
- **Scope.** It was run with a one-check file containing only the existing check `cal-egx-trading-calendar-2026`
  (https://www.egx.com.eg/en/Trading_Calendar.aspx).
- **Archive.** It wrote to a NEW folder, `data/verification/rule_evidence_live_20261017/`, so the 6 Oct record in
  `data/verification/rule_evidence/` was not overwritten.
- **Time.** 2026-10-17 17:55:53 to 17:55:58 UTC.
- **Result.** `BLOCKED`: "RobotsDisallowed: robots_unavailable: RemoteProtocolError: Server disconnected without
  sending a response". The transport honours robots.txt, and EGX's server dropped the robots.txt request, so the
  calendar page itself was never requested. Nothing was archived (no sha256), and no calendar row or record changed.
  The 6 Oct 2026 attempt had failed the same way.
- **Per the owner's instruction, work stops here.** The remaining route to primary calendar evidence is a separately
  reviewed owner-capture route (never labelled LIVE), which needs the owner's decision.

Follow-up (owner-capture outline, the eight other 2026 calendar discrepancies, calendar-refresh proposal): `docs/research/egx_calendar_owner_capture_and_refresh_2026-10-17.md`.

*Update 2026-10-18:* the DATE_CONFLICT is resolved for research in a new home. Research home v12, imported under
the owner-approved corrected calendar (`40e9fb8`), has 0 DATE_CONFLICT issues, and COMI and INFI are
SUITABLE_LIMITED for close-only research (`docs/evidence/research_home_v12_2026-10-18/README.md`).
- Unchanged: the calendar is UNVERIFIED, and identity, permission and RAW basis remain open; admission is unchanged.
- Corporate-action evidence intake: `docs/research/corporate_action_evidence_intake_2026-10-18.md`.
