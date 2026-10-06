# Official-source evidence for exchange rules and the 6/8 Oct 2026 calendar (collected 2026-10-06)

Status of this file: evidence log for the lead. Nothing here is VERIFIED; `egxlab rules confirm` and `egxlab staging
calendar-confirm` were NOT run. No official page text was archived, because every official EGX page was unreachable from
this PC (see "Blocked hosts"). Assessments below are therefore BLOCKED for every official page. Search-engine summaries of
the official URLs are listed as **leads** only: they are paraphrases by a search tool, are not archived, have no sha256,
and must not be passed to `rules confirm` as quotes.

## 1. What was run

```
uv run egxlab rules verify-public --live        # ONCE, 2026-10-06T04:24:59Z .. 04:25:04Z, EGXLAB_CONTACT set
```

Checks used (`config/market_rules_checks.json`, edited by me): `pub-settle-t2-eod` (Clearing_Settlement.aspx),
`pub-limit-egx-main-2024` (faq_main.aspx), `pub-tick-egx-2018` (now pointed at https://www.egx.com.eg/en/trading_rules.aspx,
phrases cover tick size, 0.001, lot, trading unit, price limit, settlement, T+2, 1122), new
`cal-egx-trading-calendar-2026` (https://www.egx.com.eg/en/Trading_Calendar.aspx; phrases 2026, October, Armed Forces,
6th of October, 8 October, holiday). `pub-comm-thndr-*` and `pub-tax-stamp-*` entries untouched.

Result (data/verification/rule_evidence/<rule_id>/candidates.json written for each):

| rule_id | URL | status | detail |
|---|---|---|---|
| pub-settle-t2-eod | https://www.egx.com.eg/en/Clearing_Settlement.aspx | BLOCKED | `robots_unavailable: RemoteProtocolError: Server disconnected without sending a response`; no HTTP status, no body, no sha256 |
| pub-limit-egx-main-2024 | https://www.egx.com.eg/en/faq_main.aspx | BLOCKED | same |
| pub-tick-egx-2018 | https://www.egx.com.eg/en/trading_rules.aspx | BLOCKED | same |
| cal-egx-trading-calendar-2026 | https://www.egx.com.eg/en/Trading_Calendar.aspx | BLOCKED | same |
| pub-comm-thndr-egp2-plus-01pct | https://thndr.app/pricing | BLOCKED (HTTP 404) | archived 404 page, sha256 `e442604c325953680c96823bb58e8d3f3d7f8c874687e23328174bf03c411166`; the old pricing URL no longer exists, needs a new URL (not an official exchange page) |
| pub-tax-stamp-egx-2026 | none | NO_PRIMARY_URL | unchanged |

The transport honours robots.txt and treats an unreachable robots.txt as disallow, so it never fetched the pages.

### Blocked hosts (not bypassed)

* `www.egx.com.eg` / `egx.com.eg`: TCP connection reset on every request from this PC, before any HTTP response.
  Seen with: the app (above), `curl` on robots.txt and Clearing_Settlement.aspx (2026-10-06 ~04:2xZ, `Recv failure: Connection
  was reset`), and WebFetch on Trading_Calendar.aspx, Trading_System.aspx, trading_rules.aspx, NewsDetails.aspx?NewsID=286222
  (`read ECONNRESET`). Not a 401/403/429 and not a bot-check page; cause unknown (ISP/firewall/WAF at network level).
  I stopped after these attempts and did not use proxies, other user agents or any workaround. The owner may be able to
  open these pages in a normal browser (see "Owner action").
* `beta.egx.com.eg`: `GET /robots.txt` with a generic UA returned HTTP 200 whose body is an F5-style "Request Rejected - The
  requested URL was rejected ... Your support ID is: 4562065021180060924". Treated as a bot/WAF block; no further requests,
  no retry with another UA. (Body not saved; one request, 2026-10-06 ~04:2xZ.)
* Reachable but not useful: `fra.gov.eg` (HTTP 200 after 301; only a Nilex 2011 trading-rules PDF `UG24739_UG25289.pdf`,
  "Decree no 738", was surfaced and its text could not be extracted); `mcdr.com.eg` / `mcsd.com.eg` (HTTP 200 after 307,
  JavaScript site, no static settlement text retrieved; mcsd legacy URL fails TLS verification). No quotes taken.

## 2. Per-rule assessment

All four rules: **BLOCKED** (no official passage retrieved). Leads below.

| Rule | Official URL to read | HTTP status | Retrieved (UTC) | sha256 | Supporting passage | Effective date | Assessment |
|---|---|---|---|---|---|---|---|
| Settlement cycle (T+?) | https://www.egx.com.eg/en/Clearing_Settlement.aspx | none (connection reset) | 2026-10-06T04:25Z | none | none captured | not stated | **BLOCKED** |
| Tick size bands | https://www.egx.com.eg/en/trading_rules.aspx (and the FRA decree it lists) | none | 2026-10-06T04:25Z | none | none captured | not stated | **BLOCKED** |
| Board lot / minimum trading unit | same trading_rules.aspx | none | 2026-10-06T04:25Z | none | none captured | not stated | **BLOCKED** (no lead at all: no source found, even secondary, states a lot size) |
| Daily price limits | https://www.egx.com.eg/en/faq_main.aspx and trading_rules.aspx | none | 2026-10-06T04:25Z | none | none captured | not stated | **BLOCKED** |
| Calendar 6 / 8 Oct 2026 | https://www.egx.com.eg/en/Trading_Calendar.aspx | none | 2026-10-06T04:25Z | none | none captured | n/a | **BLOCKED** |

### Leads from search-engine summaries of official EGX/MCDR/FRA URLs (unarchived, paraphrased; for the owner to confirm in a browser)

Retrieved 2026-10-06 via WebSearch with the domain filter; the summaries are the search tool's text, not verbatim page text.

* Settlement: summary of https://egx.com.eg/en/Clearing_Settlement.aspx says T+2 applies to securities listed on EGX;
  T+0 for member firms licensed by FRA for same-day trading and eligible securities; T+4 for securities not registered at
  the Central Depository; T+0 to T+5 for government bonds/bills; clearing is delivery-versus-payment with MCDR as clearing
  house. A summary of the MCDR site (https://www.mcsd.com.eg/mcdrnew/.../mainsh.aspx?pageid=22) says the same T+2 / T+4 / T+0.
  This matches the quote already recorded in `docs/research/market_rules_and_fees.md` section 1. Assessment if confirmed: SUPPORTED
  for "T+2 standard cycle"; no effective date; same-day (T+0) eligibility is a carve-out the simulator must not apply by default.
* Tick size: a summary of https://www.egx.com.eg/en/trading_rules.aspx references "Decree no. 1122 for the Year 2018" (FRA
  tick-size decree) and says the EGX trading-rules page links the main trading system rules; the tick bands themselves (below
  EGP 2.00 -> 0.001, otherwise 0.01) came only from secondary sources (MDPI J. Risk Financial Manag. 18(1):32, Enterprise;
  both already in market_rules_and_fees.md). The decree text itself was NOT read. Assessment: NOT FOUND on an official page.
* Price limits: summary of https://www.egx.com.eg/en/faq_main.aspx (unfetched) says main market +/-20% from previous close with
  a 10-minute halt past 10%; SME +/-10% with a halt past 5%. Same as the quote already in market_rules_and_fees.md. Not read.
  Index circuit breakers (EGX100 -10% -> 30-minute suspension) appear only in a third-party broker page (tg.efghermes.com
  Market/GetById/1103), a non-official lead.
* Lot size: nothing found. Searches (site-restricted and open) returned only block/negotiated-deal thresholds
  (EGP 10 million / 1% / EGP 500K) which are not a lot size. The Thndr 101 page (broker, not an exchange) is the only
  lead to single-share trading and was not read.
* Non-official aggregator leads (not evidence): tg.efghermes.com/Market/GetById/1103 (broker market page: tick, +/-20%, MVWAP rules),
  enterpriseam.com/egypt/2023/06/08/explaining-the-egxs-new-trading-mechanism-rules/ (press), mnasserlaw.com/egx-trading-system/ (law firm).

## 3. Calendar: 6 and 8 October 2026

What exists, with provenance class:

1. **EGX official calendar page** (https://www.egx.com.eg/en/Trading_Calendar.aspx): unreachable from this PC. A search
   summary of that page (2026-10-06, unarchived) lists "October 6 (Tuesday) - Armed Force Day" among 2026 holidays, and says
   some dates are "liable to change or be confirmed". If accurate this is the original (pre-move) listing and is silent on 8 Oct.
2. **EGX notice for 8 Oct 2026**: NONE FOUND. No egx.com.eg notice, EGX press release, or Mubasher/Mondo Visione relay of an
   EGX notice dated Sept/Oct 2026 was located. A Mondo Visione item ("EGX holiday for the occasion of the 6th of October Armed
   Force Day", URL ends `-2-2020105`) says that following the Prime Minister's decree Thursday 8 October is a holiday and
   trading resumes Sunday 11 October; the URL suffix suggests it is from 2020 (Thursday 8 Oct 2020 was also the substitute day),
   and I could not fetch it to see its date (`ECONNRESET`). Do not use it for 2026.
3. **Government decision (NOT an exchange notice)**: Prime Minister Madbouly decree reported by Arab Finance, published
   2026-09-30: Thursday 8 Oct 2026 is "an official paid holiday for employees in ministries, government agencies, public
   bodies, local administration units, public sector companies, and public business sector companies" instead of Tuesday 6 Oct
   (https://arabfinance.com/ar/news/newdetails/الخميس-8-أكتوبر-إجازة-رسمية-مدفوعة-الأجر-بمناسبة-عيد-القوات-المسلحة , fetched
   2026-10-06; WebFetch summary, original Arabic text not archived). Alkhaleej (2026-09-29) and bnok24 report the same decree.
4. **Central Bank of Egypt** (relayed by Amwal Al Ghad, published 2026-10-04): "Banks in Egypt will be closed on Thursday, 8
   October 2026, to mark Armed Forces Day"; resumes Sunday 11 Oct. The article does not mention EGX. A bank-closure notice is
   not an exchange notice.
5. **Press expectation, not a notice**: Rio Times 2026-10-05: "The exchange is expected to be closed on Thursday 8 October for
   Armed Forces Day." Aggregators (calendarlabs, tradinghours) list Tue 6 Oct.
6. Precedent only (other years; EGX followed the government move): 2025 EGX suspended trading Thu 9 Oct instead of Mon 6 Oct
   (Amwal Al Ghad, 2025-10-06); 2023 EGX and CBE closed Thu 5 Oct (Mubasher, 2023-10-03); 2026-01-29 closed instead of 25 Jan.
   Precedent supports a likely 8 Oct closure and a likely Tue 6 Oct session, but it is not an official statement for 2026.

**Finding:** no official EGX text was obtained for 6 or 8 Oct 2026. The calendar rows for 2026-10-06 and 2026-10-08 in
`config/egx_calendar.csv` must stay CONFLICT/PROVISIONAL on this evidence. Strongest non-official evidence: government
decree (public sector) + CBE bank closure for Thu 8 Oct, and the press expectation that EGX is closed 8 Oct and trades
Sun 11 Oct, which implies Tue 6 Oct is a normal session. Today is Tue 6 Oct 2026, so whether EGX traded today is
directly checkable from today's published EGX market data/close once available.

## 4. Owner action needed to complete this evidence

The pages are very likely readable in a normal browser on the owner's connection (the block is a connection reset from this
PC's network path, not a content restriction I could see). Suggested minimal path: open the four official URLs in section 1
in a browser, save each page (HTML) into `data/verification/rule_evidence/<rule_id>/` or provide them as FixtureTransport
recordings only for reading (FIXTURE origin is never used by the RuleBook), then record verbatim quotes. For lot size and
tick bands, also open the FRA Decree 1122 of 2018 link from trading_rules.aspx. If the owner's network also blocks
www.egx.com.eg, a different network would be needed, which is the owner's call, not mine.

## 5. Other changes made

* `config/market_rules_checks.json`: phrases widened for settlement and price limits; tick check retargeted to
  trading_rules.aspx with lot/limit/settlement phrases; new calendar check `cal-egx-trading-calendar-2026`. No rows in
  `config/market_rules_public.csv` were changed (no LOT_SIZE row exists; unknown rules still block).
