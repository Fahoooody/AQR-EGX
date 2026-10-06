# Source-use terms evidence for owner decisions (collected 2026-10-06)

Purpose: give the owner the actual terms text and provenance facts needed to fill `config/source_permissions.csv`.
This file decides nothing and `config/source_permissions.csv` was not edited. Quotes are kept to short fragments; the full
captured pages are in `data/verification/source_terms_2026-10-06/` (git-ignored; sha256 in `SHA256SUMS.txt` there and
repeated below). This is evidence gathering, not legal advice.

All fetches used `curl` with the project's identifying user agent (`EGXQuantLab-SourceScout/0.1 ... contact: <owner email>`),
one request per page, UTC times below. No credentials, no logins, no CAPTCHA/bot-check encountered except the EGX hosts noted.

## 1. Captures

| Item | URL | Retrieved (UTC) | HTTP | bytes | sha256 |
|---|---|---|---|---|---|
| Yahoo robots (chart API host) | https://query1.finance.yahoo.com/robots.txt | 2026-10-06T04:25:57Z | 200 | 26 | `331ea9090db0c9f6f597bd9840fd5b171830f6e0b3ba1cb24dfa91f0c95aedc1` |
| Yahoo robots (finance site) | https://finance.yahoo.com/robots.txt | 2026-10-06T04:25:58Z | 200 | 2539 | `a01715ceceb6faead3058d083abc97bdec68c7e4c6f522f3211dd0819ce38eb2` |
| Yahoo Terms of Service | https://legal.yahoo.com/us/en/yahoo/terms/otos/index.html | 2026-10-06T04:25:58Z | 200 | 167945 | `4bcdd5402dcb56638165e1566de0c6a980b31a42eb3ab7ff092e1f9dacb2a257` |
| Yahoo Developer API Terms | https://legal.yahoo.com/us/en/yahoo/terms/product-atos/apiforydn/index.html | 2026-10-06T04:25:59Z | 200 | 62984 | `f88226275015c97165d3856db07402eb45f5f86d63e4e95a18e5c5248c1c2f1b` |
| Kaggle robots.txt | https://www.kaggle.com/robots.txt | 2026-10-06T04:26:31Z | 404 (HTML page, no robots rules) | 5492 | `b5d7a1d4fcd1cbd4100e3f692e1e9467e1708d2eb70bff62169023b7e72ce48d` |
| Kaggle dataset 1 | https://www.kaggle.com/datasets/mahmoudalrefaey/egx-egyptian-stocks-2021-2026 | 2026-10-06T04:26:37Z | 200 | 11145 | `8e26def43b2a6f317296ce72e736f810572471aa045580e9236c7b2bdfbf7795` |
| Kaggle dataset 2 | https://www.kaggle.com/datasets/noureldinomran/egyptian-stock-exchange-egx30 | 2026-10-06T04:26:38Z | 200 | 10417 | `2af9dc24e836bd45a83ce225bad612da4b542d67a7e97bb44ddfa32b21af35f9` |
| Kaggle dataset 3 | https://www.kaggle.com/datasets/theahmedrmdan/latest-egx-ipos-ohlcv-data | 2026-10-06T04:26:38Z | 200 | 10089 | `7337b3a45bb596aa01e5abcbfbfc6af5a40a6bd882c1a350e879dd884ebde48b` |
| Kaggle Terms | https://www.kaggle.com/terms | 2026-10-06T04:26:51Z | 200 | 5877 | `db4dd58f5f464528a4a283a52be844b79f3630b993124166aa404cad0cdf4d44` (JavaScript shell: no terms text) |
| CC0 1.0 legal code | https://creativecommons.org/publicdomain/zero/1.0/legalcode | 2026-10-06T04:26:52Z | 200 | 32223 | `b43732f4c1463b087cf10d4daf8d8766514b2bf8f21bc5ef50905f95be227726` |
| Apache-2.0 text | https://www.apache.org/licenses/LICENSE-2.0.txt | 2026-10-06T04:26:53Z | 200 | 11358 | `cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30` |

The Kaggle dataset facts below come from the `application/ld+json` Dataset block embedded in each page (name, description,
license, dateModified), which is the page's own structured data.

## 2. (a) EGX website and beta.egx.com.eg

* **Terms text: NOT OBTAINED.**
  * `www.egx.com.eg` resets every connection from this PC (see `official_evidence_2026-10-06.md`), so no EGX disclaimer / terms
    page could be read. A search-engine summary says the EGX site has a "Disclaimer" section in its footer and a (c) 2026
    notice, but the URL and wording were not found.
  * `beta.egx.com.eg`: `GET /robots.txt` returned an F5-style "Request Rejected" page (support ID 4562065021180060924) with
    HTTP 200. I treated it as a bot/WAF block and made no further requests to that host. So neither the beta robots rules nor
    any beta terms were read, and the `/api/bff/egx/...` endpoints were not contacted.
* Related third-party-licence lead (search summary, unfetched): EGX pages on index methodology say index names are registered
  trademarks, using an EGX index as the underlying of a product needs a licence agreement
  (https://www.egx.com.eg/en/IndexLicensingEGX30.aspx?Nav=1), and S&P/EGX ESG index content may not be redistributed without
  S&P Dow Jones Indices' written permission. Relevant if index levels or constituents are ever republished; market-watch
  stock prices are a separate question not answered by these pages.
* Not covered by any text I could read: personal/research use, redistribution, automated access, commercial use of EGX
  market data or the beta API. The owner's own earlier note (`PROVENANCE.md`) already says "terms not reviewed".

## 3. (b) Yahoo Finance chart data

Yahoo Terms of Service (page title "Yahoo Terms of Service"; contains the 6 May 2025 company-name notice; applicable entity
for finance: "Yahoo Finance LLC") and Developer API Terms. Short fragments, from the captured pages:

* Automated access (ToS, "Use of the Services"-type prohibition): you may not "access or collect data" from the Services using
  "robots, spiders, scrapers, data mining tools" ... "for any purpose without our express, prior permission".
* Commercial use (ToS): "you may not access or reuse the Services, or any portion thereof, for any commercial purpose"
  unless otherwise expressly stated.
* Redistribution / derivative databases (ToS): no use of data "to create any database, archive ... data feed ... that competes
  with or constitutes a material substitute for" the Services; and, without explicit written permission, no reproducing,
  distributing, or exploiting "for any commercial purposes" any part of the Services (incl. APIs).
* Method of access (ToS): do not "try to access them using a method other than the interface and the instructions that we provide".
* Personal use: the ToS grants only a "personal, royalty-free, non-transferable ... revocable" licence to the software and
  APIs "we may provide to you", for using the Services as the terms permit. There is no separate sentence on research use.
* Developer API Terms (apply to the documented Yahoo Developer APIs with API keys): bars selling/sharing the APIs or
  "derive income from the use or provision of the Yahoo APIs" without permission, and use that "exceeds reasonable request volume".
  The `query1.finance.yahoo.com/v8/finance/chart` endpoint used by the lab is not a documented developer-network API with
  keys, so whether these terms or only the general ToS govern it is unknown.
* robots.txt of the chart-API host: `https://query1.finance.yahoo.com/robots.txt` is "User-agent: * / Disallow: /" (a blanket
  disallow). finance.yahoo.com/robots.txt disallows only listed paths for most agents and `/` for named scraper bots.
* Upstream data-provider concern: the ToS speaks of "our data providers"; exchange data shown on Yahoo is licensed to Yahoo
  by exchanges, and nothing on these pages grants the user rights to EGX-originated prices.
* Not found: a Yahoo page that specifically permits yfinance-style personal research use (none was looked for beyond the two
  legal pages captured; third-party library disclaimers were not fetched).

## 4. (c) Kaggle datasets

Kaggle's own Terms of Use and Community Guidelines are JavaScript-rendered and could not be captured (the
`https://www.kaggle.com/terms` capture is an empty shell). A search summary (unarchived, a lead) says Kaggle expects
uploaders to share only content they have the right to share and not to violate the licence/terms of the source.
Dataset facts from the pages:

| Dataset | Licence on page | Page `dateModified` | Stated source / provenance | Uploader |
|---|---|---|---|---|
| mahmoudalrefaey/egx-egyptian-stocks-2021-2026 | "CC0: Public Domain" | 2026-02-05T05:34:14Z | "Source: Yahoo Finance via yfinance API", daily OHLCV + dividends/splits, Jan 2021 to Feb 2026, 200+ companies | Mahmoud Al-Refaey |
| noureldinomran/egyptian-stock-exchange-egx30 | "CC0: Public Domain" | 2023-08-10T23:21:05Z | none stated. Describes "historical daily prices" for EGX30 tickers, 1 Jan 2019 to 9 Aug 2023 | Noureldin Omran |
| theahmedrmdan/latest-egx-ipos-ohlcv-data | "Apache 2.0" | 2026-04-05T11:41:15Z | none stated. OHLCV for Egyptian stocks listed after 2015-01-01 | Ahmed Ramadan |

Licence-text facts (captured legal code):

* CC0 1.0: the affirmer waives their own Copyright and Related Rights (including database rights) "to the greatest extent
  permitted"; but paragraph 4 says the affirmer "disclaims responsibility for clearing rights of other persons that may apply
  to the Work", and gives no warranty of title. So CC0 covers only what the uploader owns.
* Apache-2.0: each Contributor grants a copyright and patent licence for their own Work; a software licence, not designed for
  market data; says nothing about third-party data rights.
* Provenance concerns: (1) Dataset 1 states Yahoo Finance as its source, so Yahoo's ToS (section 3) remain relevant to the
  underlying data and a CC0 label cannot remove them; this dataset is Yahoo data re-published, not independent evidence of EGX
  rights. (2) Datasets 2 and 3 do not say where the prices came from (could be EGX, a broker, Investing.com, Yahoo, or
  hand-built); upstream rights are unknown. (3) No dataset states a verified link to EGX or a licence from EGX.
  (4) Kaggle download (`requiresSubscription: true` in the page metadata) requires a logged-in Kaggle account and acceptance
  of Kaggle terms; the owner's earlier zip downloads are the owner's own account actions.

## 5. Decision table (owner fills the last column; do not edit `config/source_permissions.csv` from this file)

Options: PERMITTED for research only / PERMITTED for recommendations / NOT PERMITTED / NEEDS MORE EVIDENCE.

| Source id (as in source_permissions.csv) | Evidence for permission | Evidence against / risk | Unknown | Owner decision |
|---|---|---|---|---|
| EGX_PUBLIC_BETA | Public website API used by the EGX's own site; owner captured it on 2026-10-05 | WAF rejected a robots.txt request (bot-protection active); no terms read; EGX index content carries redistribution restrictions per search summary | EGX terms of use; whether the beta BFF API is intended for third parties; robots rules; personal vs commercial vs derived-signal use | ______ |
| EGX_PUBLIC_BETA_QUOTE | Same as above (market-watch snapshot) | Same as above | Same, plus whether delayed-quote data has a separate licence | ______ |
| YAHOO_CHART | Free public endpoint; Yahoo ToS grants a "personal ... licence" to APIs it provides; no Yahoo page forbids private reading by hand | ToS bars automated collection without permission, any "commercial purpose", and use outside the instructions provided; chart-host robots.txt is a blanket `Disallow: /` | Whether yfinance-style access is tolerated in practice; whether recommendations from a personal tool count as "commercial"; which terms govern the undocumented chart endpoint | ______ |
| KAGGLE:mahmoudalrefaey/egx-egyptian-stocks-2021-2026 | CC0 label on page; free download | States Yahoo Finance as the source, so Yahoo ToS apply to the underlying data; CC0 disclaims third-party rights | Whether uploader had any right to relicense Yahoo data; Kaggle terms text (not captured) | ______ |
| KAGGLE:noureldinomran/egyptian-stock-exchange-egx30 | CC0 label on page | No source stated; data ends Aug 2023; CC0 disclaims responsibility for others' rights | True origin of prices (EGX? broker? Yahoo?) and its terms | ______ |
| KAGGLE:theahmedrmdan/latest-egx-ipos-ohlcv-data | "Apache 2.0" label | No source stated; Apache-2.0 is a software licence and covers only the uploader's own contribution; note says first-day numbers "may be unreliable" | True origin of prices and its terms; whether Apache-2.0 was chosen deliberately for data | ______ |

What would settle the open items fastest: (1) the owner opens `https://www.egx.com.eg` (and `beta.egx.com.eg`) in a normal
browser, finds the footer "Disclaimer"/terms and copies the wording on data use and automated access; (2) for Yahoo, the owner
decides whether to stay within "personal research only" (the current PROVENANCE.md position) given the ToS text above, or to
seek a licensed feed for anything used for recommendations; (3) for Kaggle, a message to each uploader asking for the original
source and terms, or treating them strictly as unverified cross-checks.
