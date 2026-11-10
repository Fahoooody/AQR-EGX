# EGX trading calendar 2026: evidence review (T-062, 2026-11-10)

Task: `docs/tasks/T-062-egx-trading-calendar-evidence.md`. Follows the owner-approved correction of 2026-10-18
(`docs/research/egx_calendar_owner_capture_and_refresh_2026-10-17.md`, section 6). Every date below is a calendar date
in Africa/Cairo.

## Result in one paragraph
All 18 holiday rows and the Sun–Thu session rule hold against the new evidence. No date was added, removed or moved.
16 of the 18 rows now cite a dated EGX notice, as reproduced verbatim by Mondo Visione or reported by Arab Finance or
Zawya. 2 Jul and 27 Aug still rest on secondary press only. All of this is still SECONDARY evidence: EGX's own hosts
reset the connection again (robots.txt, 2026-11-10T01:47:45Z), so no egx.com.eg page was fetched or archived. Every
row therefore stays `UNVERIFIED` with an empty `primary_source`, and the calendar status is `UNVERIFIED`. Admission and
ABSTAIN are unchanged.

## Evidence locations (outside the repo, append-only)
- `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-062\research\`:
  - `INDEX.csv`: URL, UTC capture time, sha256, size, publication date, scope and class for each capture;
  - `captures\` (20 files);
  - `FINDINGS.md`: the Sonnet research worker's per-date table;
  - `LEAD_ADDITIONS.md`: the lead's added Labor Day capture.

  All 20 hashes were re-computed by the lead and match `INDEX.csv`.
- `...\research\bars\`: read-only bar counts (`bars2026_v14.csv`, sha256 `92e6ee14e625…`), produced by `bars2026.py`
  on an immutable copy of `research_home_v14_eventsource_20261018` (sha256 `737d7485741e…`), plus the script that
  applied the row text (`t062_apply.py`).

## Source links (all SECONDARY; capture file, sha256 prefix)
Mondo Visione:
- `https://mondovisione.com/news/egx-holiday-on-thursday-1st-of-january-2026-20251231` (`mv_newyear.html`, `dc7f59dd6669`)
- `https://mondovisione.com/news/eastern-christmas-holiday-at-egx-202616` (`mv_coptic_xmas.html`, `e3bdf0b85398`)
- `https://mondovisione.com/media-and-resources/news/egx-holiday-for-the-25th-of-january-revolution-and-police-day-2026-2026126`
  (`mv_jan25.html`, `0040389bbd52`)
- `https://mondovisione.com/media-and-resources/news/egx-eid-el-fitr-al-mubarak-holidays-for-2026-2026317`
  (`mv_eid_fitr.html`, `1179db097fc5`)
- `https://mondovisione.com/news/easter-and-sham-el-nessim-holidays-at-egx-2026-202649/` (`mv_easter.html`, `bc91e6a41a04`)
- `https://mondovisione.com/media-and-resources/news/labor-day-holiday-at-egx-202655/` (`mv_labour.html`, `38956f21eadd`)
- `https://mondovisione.com/news/egx-eid-el-adha-al-mubarak-holiday-2026-2026521/` (`mv_eid_adha.html`, `1537767f3523`)
- `https://mondovisione.com/media-and-resources/news/egx-islamic-new-year-holiday-1448-2026611/`
  (`mv_islamic_ny.html`, `26ec46ca2ecf`)
- `https://mondovisione.com/media-and-resources/news/egx-announces-the-trading-hours-during-the-holy-month-of-ramadan-2026216`
  (`mv_ramadan2026.html`, `7c7f12f0c3c0`)

Arab Finance:
- `https://arabfinance.com/en/news/newdetails/cbe-egx-to-halt-operations-on-coptic-christmas` (`af_coptic.html`, `fc9253757756`)
- `https://arabfinance.com/en/news/newdetails/egx-declares-five-day-holiday-for-eid-al-fitr` (`af_fitr5.html`, `3970aa58e3ad`)
- `https://arabfinance.com/en/news/newdetails/egx-declares-six-day-holiday-for-eid-al-adha` (`af_adha6.html`, `9715b01d21bd`)
- `https://arabfinance.com/en/news/newdetails/egx-to-close-on-july-23rd-for-revolution-day-holiday` (`af_july23.html`, `ab684925ff30`)
- `https://www.arabfinance.com/en/news/newdetails/egx-to-extends-trading-hours-after-eid-el-fitr` (`af_fitr_hours.html`, `29dd762fb587`)

Other outlets:
- Zawya: `https://www.zawya.com/en/capital-markets/the-egyptian-exchange-halts-trading-on-october-8-for-armed-forces-day-1510656`
  (`zawya_oct8.html`, `cb131f42b698`)
- Amwal Al Ghad: `https://en.amwalalghad.com/?p=226699` (`aw_easter.html`, `ca14ae12b619`) and `https://amwalalghad.com/0eh6`
  (`aw_apr23_session.html`, `2fbb8700e32b`)
- Al Ain: `https://al-ain.com/article/egyptian-stock-exchange-working-hours-ramadan-2026` (`alain_ramadan.html`, `e33a52db9355`)
- Egyptian Streets: `https://egyptianstreets.com/2026/04/19/egypt-declares-25-april-public-holiday-for-sinai-liberation-day/`
  (`egyptianstreets_sinai.html`, `5efa04ad1833`)
- Ahram Online: `https://english.ahram.org.eg/News/566238.aspx` (`ahram_sinai.html`, `7e23a43d75da`)

"Reproduced verbatim" is Mondo Visione's presentation. It cannot be checked against EGX's own pages, which were not
fetched. Every Arab Finance item is SECONDARY.

## Per row
"Notice" means an EGX statement reproduced by the named outlet. The dates in brackets are the notice dates. None of
these sources is an EGX host.

| Row | Evidence (notice date) | Bars (v14, 89 ISINs) | Disposition |
|---|---|---|---|
| Thu 1 Jan | Mondo Visione (31 Dec 2025): "official holiday on Thursday 1st of January 2026"; trading resumes Sun 4 Jan | 0/89 | kept |
| Wed 7 Jan | Mondo Visione and Arab Finance (6 Jan): holiday on Wed 7 Jan; trading resumes Thu 8 Jan (not moved) | 0/89; 8 Jan traded | kept |
| Thu 29 Jan | Mondo Visione (26 Jan): holiday on Thu 29 Jan "instead of Sunday 25th January" | 0/89; 25 Jan 89/89 | kept (25 Jan is a session) |
| Thu 19, Sun 22, Mon 23 Mar | Mondo Visione (17 Mar) and Arab Finance: Eid al-Fitr holidays Thu 19 to Mon 23 Mar; trading resumes Tue 24 Mar | 0/89 each; 24 Mar 88/89 | kept |
| Sun 12, Mon 13 Apr | Mondo Visione and Amwal Al Ghad (9 Apr): Easter Sunday and Sham El-Nessim; trading resumes Tue 14 Apr | 0/89 each | kept |
| Thu 7 May | Mondo Visione (5 May): "Thursday, 7th of May 2026 will be an official holiday at EGX"; trading resumes Sun 10 May | 0/89 | kept |
| Tue 26 to Thu 28 May, Sun 31 May | Mondo Visione (21 May) and Arab Finance: Eid al-Adha span Tue 26 to Sun 31 May; trading resumes Mon 1 Jun | 0/89 each | kept |
| Thu 18 Jun | Mondo Visione (11 Jun): holiday for Islamic New Year; trading resumes Sun 21 Jun | 0/89; 17 Jun 89/89 | kept |
| Thu 2 Jul | Banker News (1 Jul), earlier research; no EGX-text reproduction found on 2026-11-10 | 0/89; 30 Jun 89/89 | kept (weakest; one outlet) |
| Thu 23 Jul | Arab Finance (EGX disclosure 15 Jul): official holiday; trading resumes Sun 26 Jul | 0/89 | kept |
| Thu 27 Aug | Arab Finance (24 Aug), earlier research; no EGX-text reproduction found | 0/89; 25 and 26 Aug 89/89 | kept (one outlet) |
| Thu 8 Oct | Zawya (6 Oct): EGX halts trading on 8 Oct and resumes Sun 11 Oct | 0/32; 6 Oct 71/71 | kept |
| Sat 25 Apr (Sinai Liberation Day) | The government holiday stayed on the Saturday (Ahram Online; Egyptian Streets, 19 Apr). Amwal Al Ghad reports a Thu 23 Apr session | 23 Apr 88/89 | no row needed |
| 9 Oct to 31 Dec | No EGX closure or exceptional-hours notice found (searched 2026-11-10, English and Arabic; absence is not proof) | bars end 14 Oct | no row |

The bar counts are leads only. Over 2026-01-01 to 2026-10-14 the bars agree with every row: no holiday has a bar, and
every Sun–Thu session date that the covered ISINs span has bars for at least 94% of the covering ISINs: 187 dates, the lowest 84/89 on 17 and 18 Mar, and most dates complete.

## Session hours (Africa/Cairo); not represented in the calendar file
- **Ramadan 2026.** Discovery session 09:30, main session 10:00 to 13:30, closing auction from 13:15 (EGX notice of
  16 Feb, via Mondo Visione and Al Ain). The exact first and last Ramadan session dates are not confirmed. The Eid
  holiday began on Thu 19 Mar.
- **Normal hours.** 10:00 to 14:30 before Ramadan. On 12 Feb the EGX board approved 09:30 to 15:00 "after the Eid
  El-Fitr holiday" (Arab Finance, 12 Feb). Its go-live is **UNCONFIRMED**: an Arab Finance item of 28 Apr reportedly
  says the extension is still being studied. It was seen in search results only and is not captured, so it is not
  evidence.
- **Loader impact (unresolved, out of scope).** `EgxCalendar.close_local` is fixed at 14:30 and `publish_lag_minutes`
  at 60, giving a 15:30 Cairo cut-off. If the close is 15:00, the effective publication lag is 30 minutes. During
  Ramadan, the cut-off was later than needed, which is conservative. No code is changed. Admission already requires a
  VERIFIED calendar.

## What blocks VERIFIED, exactly
1. **Coverage row and all 18 holiday rows.** None has `VERIFIED` with an archived `sha256:` primary source. A LIVE
   capture (`egxlab rules verify-public --live`) is impossible while EGX resets this PC's connections.
2. **Research-only alternative (DR-012).** The owner can save EGX's own pages in a browser and run
   `egxlab rules owner-capture` then `egxlab staging calendar-confirm --owner-capture`. Rows confirmed this way become
   `VERIFIED_OWNER_CAPTURE`, which still does not make the calendar VERIFIED. The coverage row cannot be verified this
   way. Candidate pages (not fetched; contents unknown):
   - `https://egx.com.eg/en/Trading_calendar.aspx`;
   - `https://www.egx.com.eg/en/Trading_Hours.aspx`;
   - EGX `NewsDetails.aspx` notices for each 2026 holiday.
3. **Coverage end.** Coverage ends 2026-12-31, seven weeks from now. No EGX 2027 calendar was found. Past that date,
   `next_session` falls back to the weekday rule and `covers` is false.

## Files changed in T-062
- `config/egx_calendar.csv`: text appended to the `source` and `note` fields of 19 rows. Kinds, dates, `until`,
  verification and `primary_source` are unchanged (pinned by test).
- `tests/unit/test_calendar_evidence_2026_t062.py` (new, 7 tests).
- This note, and the task file.
