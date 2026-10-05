# EGX public market rules and Thndr published fees (research, retrieved 2026-10-05)

## READ FIRST: evidence quality

* Every `WebFetch` to a target or secondary site (egx.com.eg, fra.gov.eg, mcdr.com.eg, thndr.app, thndr.co, support.thndr.app, zawya.com, english.ahram.org.eg, eg.andersen.com, enterpriseam.com) was **blocked by the network egress proxy** (`EGRESS_BLOCKED`); `curl` returned 403 for the same hosts.
* All evidence below therefore comes from **WebSearch result summaries**. The "quote" column is the search tool's summary text of the cited page, **not a verbatim extract that I fetched**. Where I write PRIMARY, the cited URL is a primary publisher (EGX, Thndr, ETA via press), but the page itself was **not read**.
* Consequence: **0 rules are VERIFIED.** All CSV rows are UNVERIFIED (real mode refuses them). To promote one, archive the primary page and run `egxlab rules confirm`; it writes a `-verified` row whose `primary_source` is `"<url> sha256:<64 hex> retrieved <iso> evidence:<id>"`. The RuleBook itself refuses any REAL/MANUAL rule that is not VERIFIED **and** carrying that sha256 (a bare document name is not evidence; the CSV importer quarantines such VERIFIED rows).
* Column `effective_from_basis`: `stated` = a published effective date; `placeholder` = the research/observation date (or a window start). A placeholder date is never promoted by the evidence tooling without an effective-date quote.
* Search-result content was treated as data. Some results carry 2026 dates; I took them as reported.

Confidence scale: HIGH = several independent summaries agree, MEDIUM = one summary or minor disagreement, LOW = single secondary/old/unclear.

---

## 1. Settlement cycle

| Finding | Source URL | Type | Quote (search summary) | Effective | Confidence |
|---|---|---|---|---|---|
| T+2 for EGX-listed securities | https://egx.com.eg/en/Clearing_Settlement.aspx (EGX) | PRIMARY (page unread) | "The settlement period for securities listed on EGX is T+2, while securities not registered at the Central Depository System settle at T+4. Additionally, T+0 settlement applies to member firms licensed for same day trading and for securities eligible to be traded complying to FRA and EGX provisions." | not stated | MEDIUM-HIGH |
| T+0 for EGX100 ("High Activity") stocks | https://thndr.app/support/docs/egyptian-exchange-listed-stocks-etfs-en-en-en/egx-changes-feb-2024/ (Thndr) | PRIMARY for Thndr's statement (unread) | "You will be able to trade all EGX 100 listed companies within the same session as buying them (T+0)." | 2024-02-25 (segmentation) | MEDIUM |
| Thndr: sold-before-settlement shares are Trader-only | https://thndr.app/support/docs/egyptian-exchange-listed-stocks-etfs-en-en/egx-101/ | PRIMARY for Thndr (unread) | "If you are a Thndr Trader subscriber, you are able to sell stocks before settlement (T+2), with T+0 and T+1 shares sold by placing an advanced limit order." Also "T1 and T2 settlement take 2 business days after selling." | n/s | MEDIUM |
| FRA 2025 settlement-guarantee-fund rules for settlement shorter than T+2 | https://www.dailynewsegypt.com/2025/03/03/fra-approves-new-rules-for-egypts-settlement-guarantee-fund/ ; globalexchanges.com | SECONDARY | "...transactions with a settlement period shorter than the standard T+2 cycle." | 2025-03-21 (FRA announcement of implementation) | LOW-MEDIUM |

CONFLICTS / UNKNOWNS
* No source found for a T+1 move for equities; T+1 appears only as the Thndr label for shares held one day. Treat standard cycle as T+2.
* Start date of T+2 is not established. The CSV row uses `effective_from=2024-01-01` as a **research-window placeholder**.
* Exact eligibility for T+0 (segment list, broker licence) is unknown; the CSV cannot encode it (single `sessions` value).
* Older secondary (Daily News Egypt 2017) describes T+0/T+1 mechanisms activated by MCDR in 2016; not current evidence.

## 2. Sessions, hours, trading days, holidays

| Finding | Source URL | Type | Quote | Effective | Confidence |
|---|---|---|---|---|---|
| Session structure (Sun-Thu) | https://www.egx.com.eg/en/trading_hours.aspx | PRIMARY (unread) | "Discovery Session: 09:30 AM to 09:50 AM - 10:00 AM (Random Close); Continuous Trading: 10:00 AM to 02:15 PM; Closing Auction & Adjustment: 02:15 PM to 02:25 PM; Trade-at-Close: 02:25 PM to 02:30 PM... Sunday to Thursday" | n/s | MEDIUM-HIGH |
| Thndr's description | https://thndr.app/support/docs/egyptian-exchange-listed-stocks-etfs-en-en/egx-101/ | PRIMARY for Thndr (unread) | "The official trading session is open from 10 am - 2:30 pm, with a discovery session starting at 9:30 am." | n/s | MEDIUM |
| Official holiday list location | https://www.egx.com.eg/en/Trading_Calendar.aspx | PRIMARY (unread, location only) | (page listed as EGX trading calendar) | n/a | location only |
| 2026 holiday list (statutory dates) | aggregators (calendarlabs.com, tradinghours.com, markethours.io) | SECONDARY | Jan 1, Jan 7, Jan 25, Mar 19-23 (Eid al-Fitr), Apr 12-13, Apr 25, May 1, May 26-29 (Eid al-Adha), Jun 17, Jun 30, Jul 23, Aug 26, Oct 6 | 2026 | LOW (Islamic dates "liable to change") |
| Substitution examples | https://globalexchanges.com/latest-news/egypt-egx-announces-holiday-notice-2/145237/ ; arabfinance.com EGX Eid notice | SECONDARY (relaying EGX notices) | "closed on Thursday, January 29, 2026 instead of Sunday, January 25, 2026"; "suspend trading from Thursday, March 19th, 2026, to Monday, March 23rd, 2026... resume on Tuesday, March 24th, 2026" | 2026 | MEDIUM |

CONFLICTS / UNKNOWNS
* Continuous session end: 14:15 (EGX summary, aggregators) vs 14:30 (Thndr; this is the end of Trade-at-Close). Not a true conflict; hours depend on whether closing phases count.
* Holidays are moved by EGX notice (e.g. Jan 25 -> Jan 29 2026), so aggregator lists are not authoritative. The 2026-10-06 (Armed Forces Day, a Tuesday) closure is from aggregators only: confirm against the EGX calendar before relying on it.
* 2024 and 2025 holiday lists were not retrieved. Use the EGX calendar page / EGX holiday notices.

## 3. Price limits and circuit breakers

| Finding | Source URL | Type | Quote | Effective | Confidence |
|---|---|---|---|---|---|
| Main market +/-20%, 10-minute halt after 10% move; SME +/-10% with halt at 5% | https://www.egx.com.eg/en/faq_main.aspx | PRIMARY (unread) | "The main market price limits are within +/-20% calculated from the previous closing price, and trading halts for 10 minutes if the price exceeds 10%. The SME market price limits are +/-10% from the previous closing price with a 10-minute trading halt if the price exceeds 5%." | n/s | MEDIUM-HIGH |
| 4-segment structure | https://thndr.app/support/docs/egyptian-exchange-listed-stocks-etfs-en-en-en/egx-changes-feb-2024/ | PRIMARY for Thndr (unread) | High Activity (EGX100) 20%; Moderate Activity 20%; Low Activity 5%; SMEs (Tamayuz, Nile) 10% | 2024-02-25 | MEDIUM-HIGH |
| Index-level halt | https://tg.efghermes.com/Market/GetById/1103 (EFG Hermes market info) | SECONDARY, date unknown | "If EGX100 reaches -10%, trading on all stocks gets suspended for 30 mins. If EGX100 moves a further -10% on the day, the bourse gets suspended for a period specified by the head of exchange." | n/s | LOW |
| Alternative index description | https://enterpriseam.com/egypt/2024/02/21/egx-to-implement-four-new-stock-divisions-next-week-to-regulate-trading/ | SECONDARY | EGX100 +/-10% halts, "suspended until the closing bell if the index rises or falls 20%"; Nile/Tamayuz halt at 5%, limit 10%; inactive market no halts, limit 5% | Feb 2024 | LOW-MEDIUM |

CONFLICTS / UNKNOWNS
* Index circuit breaker: 30-minute halt then discretionary suspension (EFG Hermes) vs suspend to close at 20% (Enterprise). Unresolved.
* An academic paper (MDPI 18(1):32) mentions firm-order limits within +/-10% of the opening price and a 10-minute halt at 5%: different, older mechanism. Not used.
* Rules for newly listed (IPO day), suspended-then-resumed, and corporate-action-adjusted stocks were **not found**.
* CSV encodes only the main-market +/-20% row (scope `EGX:main_market_high_and_moderate_activity` = `market=EGX;segment=main_high_moderate`). The RuleBook now honours scope (section 9) - the row note saying it ignores scope predates that and is kept unchanged so the stored record stays idempotent. Because no security's segment is recorded anywhere yet, this segment-scoped rule **blocks** (applicability unknown) until segments are recorded. SME / Low Activity rows could now be added as separate segment-scoped rows once verified.

## 4. Tick size and lot size

| Finding | Source URL | Type | Quote | Effective | Confidence |
|---|---|---|---|---|---|
| Two-tier tick | https://www.mdpi.com/1911-8074/18/1/32 | SECONDARY (academic) | "In September 2018, EGX implemented a two-tiered tick-size system. Stocks priced below EGP 2... have a tick size of 0.001, while all other securities have an EGP 0.01... tick size." | 2018-09 (day unknown) | MEDIUM |
| Same schedule | https://enterpriseam.com/egypt/?p=615627 | SECONDARY | "Tick sizes are EGP/USD 0.01 for stocks priced at 2.00 or higher, and EGP/USD 0.001 for stocks priced below 2.00." | n/s | MEDIUM |

CONFLICTS / UNKNOWNS
* No primary EGX document for tick size was reached (try https://www.egx.com.eg/en/Trading_System.aspx and the EGX trading rules page).
* **Lot size: not found.** The "EGP 10 million / 1% / EGP 500K" figures in one result are block/negotiated-deal thresholds, not a lot size. Thndr allows buying single shares (not confirmed from a page). **No LOT_SIZE row was written.** Unknown rules block.
* Whether any other tick bands exist (e.g. ETFs, funds, bonds) is unknown.

## 5. Per-trade exchange / clearing / regulatory fees

| Finding | Source URL | Type | Quote | Effective | Confidence |
|---|---|---|---|---|---|
| 2019 FRA reduction | https://www.african-markets.com/en/stock-markets/egx/egypt-s-financial-regulatory-authority-to-cut-trading-fees-on-egx-to-boost-investments ; businesstodayegypt.com ; egypttoday.com | SECONDARY | "Trading service fees were reduced to 0.005% from 0.00625%, clearing and settlement fees to 0.0100% from 0.0125%, and stock market commissions to 0.0100% from 0.0120%. Investor Protection Fund expenses were reduced by 50% to 0.005% from 0.010%." Decision "sent to the cabinet for final approval", announced Oct 2019 | Oct 2019 (effective date unknown) | LOW |
| Older/other schedule | https://resourcehub.bakermckenzie.com/en/resources/cross-border-listings-guide/europe-middle-east--africa/egyptian-exchange/topics/fees ; EFG Hermes account agreement PDF | SECONDARY | "MCDR fees are 0.0125% at a maximum of LE 5,000"; "EGX fees are 0.012% at a maximum of LE 5000, and EFSA charges (0.00625%) with minimum LE1.00 and maximum LE250" ; another result: clearing/depository 0.00010, IPF 0.00005, FRA 0.00005 | undated | LOW |
| Thndr statement | https://thndr.app/support/docs/egyptian-exchange-listed-stocks-etfs-en-en-en/egypt-transaction-fees/ | PRIMARY for Thndr (unread) | fees deducted per EGX transaction; "other fees such as MCDR annual custody fees could apply"; "fees are subject to change by regulators" | n/s | LOW |

CONFLICTS / UNKNOWNS
* Three incompatible schedules (2019 cut; pre-cut; a third with 0.01%/0.005% figures). No current (2024-2026) component schedule found; components, caps and minimums are unconfirmed.
* **Unknown whether Thndr's "EGP 2 + 0.1%" includes the exchange/FRA/MCDR/IPF fees or whether they are charged on top.** The Thndr page summary only says other fees "could apply".
* EXCHANGE_FEE rows are now written **one per component** (section 9), all UNVERIFIED, from search snippets only: EGX service fee 0.01% per party max EGP 5,000 (`pub-exfee-egx-service-0001`), MCDR clearing/settlement 0.01% (`pub-exfee-mcdr-clearing-0001`, reduced from 0.0125%, reduction date unknown), Investor Protection Fund 0.005% (`pub-exfee-ipf-00005`). Their fee level (per order vs per execution) is not established, so they carry no `level` and are computed only for single-execution orders. **FRA and risk-insurance rates were not obtainable: no rows; any calculation requiring them blocks.** Whether IPF is what Thndr calls "risk insurance" is not established; they are separate components.

## 6. Taxes

| Finding | Source URL | Type | Quote | Effective | Confidence |
|---|---|---|---|---|---|
| Stamp duty 0.5 per thousand each side; 0.25 same-day; MCDR withholds | https://www.zawya.com/en/economy/north-africa/mcdr-begins-implementing-stamp-duty-withholding-on-the-egyptian-exchange-trades-after-tax-law-amendments-418042 ; https://www.arabfinance.com/en/news/newdetails/46175 | SECONDARY relaying MCDR notice | "A stamp duty of 0.5 per thousand of the total transaction value is imposed on both buyers and sellers of securities listed on the EGX. The rate is reduced to 0.25 per thousand for both... in same-day purchase and sale transactions." "MCDR began implementing... as of the July 29 trading session"; "stamp duty deductions will begin with settlements processed on August 3, 2026." | trading from 2026-07-29 (settlement deductions from 2026-08-03) | MEDIUM-HIGH |
| ETA statement | https://www.dailynewsegypt.com/2026/07/26/capital-gains-on-egx-listed-securities-exempt-from-income-tax-subject-only-to-proportional-stamp-duty-eta-chief/ | SECONDARY (quoting Egyptian Tax Authority head) | "...stamp duty applies on the total value of sales of listed securities, with each buyer and seller bearing 0.5 per thousand, or 0.25 per thousand for same-day transactions." Stamp Duty Law No. 111 of 1980; market makers exempt | 2026-07-29 | MEDIUM-HIGH |
| Laws and gazette | https://www.pwc.com/m1/en/tax/documents/2026/egypt-second-tax-facilitation-package.pdf ; taxsummaries.pwc.com | SECONDARY | "Laws Nos. 149 to 152 of 2026, published in the Official Gazette on 28 July 2026 and effective from 29 July 2026" (PwC title: Laws 148-155 of 2026); "Unpaid capital gains tax due on disposals of shares listed on the Egyptian Exchange during the period from 16 June 2023 until 29 July 2026 is waived." | 2026-07-29 | MEDIUM |
| Capital gains before July 2026 | taxsummaries.pwc.com/egypt/individual/income-determination (via search) | SECONDARY | CGT 10% on listed shares in law "not levied in practice due to recurring suspensions... most recently under Law No. 30 of 2023" | 2023-06-16 to 2026-07-29 waived | MEDIUM |
| Dividend WHT | https://taxsummaries.pwc.com/egypt/corporate/withholding-taxes ; https://global.ecovis.com/egypt-issues-sweeping-amendments-to-vat-income-tax-and-tax-procedures-legislation/ | SECONDARY | "10% withholding tax on dividends paid by... companies unlisted on the EGX to resident shareholders, and 5%... listed on the EGX"; "retained" by 2026 laws | in force 2026 | MEDIUM |

CONFLICTS / UNKNOWNS
* **Per-side reading**: Zawya/ETA say each side bears 0.5 per thousand (0.05% each, 0.10% round trip). Some outlets (Ahram/Mada summaries) say "0.05 percent... split equally between buyers and sellers", which could mean 0.025% each. The CSV uses 0.0005 each; confirm against the MCDR notice / Stamp Duty Law text.
* A June 2025 summary claimed stamp duty "0.1% to 0.115% on both buying and selling" (middleeastbriefing.com, LOW; a proposal-stage figure). Another says non-resident rate falls "to 0.5 per thousand from 1.25 per thousand". The resident stamp-duty rate **before 2026-07-29 is not established**, so no earlier TAX row exists (backtests before that date are blocked).
* Day-trade 0.25 per thousand rate, market-maker exemption and the dividend WHT cannot be encoded in `TAX {buy_rate, sell_rate}`. They are in the row notes only.
* `adopted_at=2026-07-28` is the gazette date from the PwC summary; `published_at=2026-07-26` is the ETA-chief article date. Neither is a primary-document date.
* Late-payment/retroactivity for trades on 29 Jul to 2 Aug 2026 settled before MCDR began deduction: unknown.

## 7. Corporate-action mechanics (ex-date vs record date)

| Finding | Source URL | Type | Quote | Effective | Confidence |
|---|---|---|---|---|---|
| EGX announcement pairs | https://www.egx.com.eg/en/NewsDetails.aspx?NewsID=222220 ; https://egx.com.eg/en/NewsDetails.aspx?NewsID=270911 | PRIMARY (unread, via search interpretation) | "Al Tawfeek Leasing... Dividend Date 18/04/2022, Ex-Dividend Date 19/04/2022"; "Delta Insurance, Dividend Date 17/06/2025, Ex-Dividend Date 18/06/2025" | 2022, 2025 | LOW |
| Thndr dividend page | https://thndr.app/support/docs/egyptian-exchange-listed-stocks-etfs-en-en-en/dividend-collection/ | PRIMARY for Thndr (unread) | not retrieved | n/a | none |

UNKNOWNS: the tool summary's "Dividend Date" is probably the last-entitlement/record date, giving ex-date = next calendar day, but I did not read the notices. Bonus-share and rights conventions, and the MCDR record-date rule relative to T+2, were not found. No CSV row (corporate-action dates are per event). Each event must be recorded from its EGX notice.

## 8. Thndr published fees

| Finding | Source URL | Type | Quote | Effective | Confidence |
|---|---|---|---|---|---|
| Brokerage fee, Egypt | https://thndr.app/support/docs/egyptian-exchange-listed-stocks-etfs-en-en-en/egypt-transaction-fees/ ; https://support.thndr.app/en/articles/638558-thndr-order-fees | PRIMARY (Thndr; unread) | "Thndr's brokerage fee is EGP 2 per order + 0.1% of each order value." / "fixed order fee of 2 EGP per order and a variable order fee of 0.1% of executed order value. Some fees may be waived depending on your subscription plan." Applies to "Thndr Custody users" | observed 2026-10-05 | MEDIUM-HIGH |
| Plan: Thndr Trader | https://thndr.app/support/docs/my-thndr-account-en-en/thndr-trader-subscription/ ; https://support.thndr.app/en/articles/657048-thndr-trader-subscription ; https://thndr.app/blogpost/introducing-thndr-trader-built-for-those-who-see-investing-as-a-craft-not-a-game/ | PRIMARY (Thndr; unread) | "EGP 245/month... 50 commission-free trades/month in the Egypt market - no 0.1%, no EGP 2 fees"; EGP 2,646/year (EGP 220.50/month); includes ThndrX, real-time prices, T+0/T+1 selling | launched 2025-06-12 | MEDIUM-HIGH |
| Retired plans | https://thndr.app/blogpost/thndr-subscription-plans/ | PRIMARY (Thndr; unread) | Thndr Spark EGP 25/month; Thndr Express Egypt EGP 100/month; replaced by Trader from 2025-06-12 (summary says "newer plan replaced Spark and Express") | until 2025-06 | MEDIUM |
| Custody | same pages | PRIMARY (Thndr; unread) | "A custodian charge is EGP 60 (free for Thndr Trader subscribers)"; "MCDR annual custody fees could apply, though same-day trading has no custody fees." | n/s | LOW-MEDIUM |

CONFLICTS / UNKNOWNS
* What happens after the 50th free trade of the month (presumably standard EGP 2 + 0.1%) is not confirmed.
* Which exchange/government fees are passed through, whether VAT applies, any minimum per-order fee beyond EGP 2, and whether the EGP 60 custodian charge is annual: not stated in what I could see.
* **rules.py:** a component amount is `clamp(money(rate*N + fixed), min, max)`; brokerage is an order-level component (fixed charged once per order on cumulative executed notional), see section 9.
* **Thndr Trader contradiction** (https://support.thndr.app/en/articles/657048-thndr-trader-subscription): the article's brokerage wording says both "minimum commission" and "fixed plus percentage"; snippets add that Trader "replaces the standard 0.1% commission with EGP 2 per trade for non-subscribers" and gives 50 commission-free trades/month at EGP 245/month. Both readings are recorded as separate UNVERIFIED COMMISSION rows with the same scope `market=EGX;broker=thndr;plan=trader;component=brokerage` and date: `pub-comm-thndr-trader-min2` (0.1%, min EGP 2) and `pub-comm-thndr-trader-fixed2-plus` (EGP 2 + 0.1%). Even if both were verified the RuleBook raises `AmbiguousRule`. Resolution needs the owner's account schedule (a contract note or the app's per-order fee breakdown) - never a silent choice. The 50-free-trades allowance is not encodable (needs a monthly trade count). The standard plan row is `pub-comm-thndr-egp2-plus-01pct` (`plan=standard`); a context whose plan is unknown blocks.
* thndr.co was not reachable; the live domain appears to be thndr.app.

---

## Account-specific items (not knowable from public pages)

1. The owner's actual Thndr plan (standard vs Thndr Trader, billing monthly/annual) and how many free trades remain in a given month.
2. Any negotiated, promotional or legacy fee rate on the owner's account (including legacy Spark/Express holdovers).
3. Whether the account is Thndr Custody or another custody arrangement, and the actual EGP 60 / MCDR annual custody charges billed.
4. Actual per-trade statement lines: whether regulatory fees (EGX, FRA, MCDR, IPF) are shown separately or inside the 0.1%. Reconcile against contract notes / the app's fee breakdown on a real order.
5. Whether the account is eligible for T+0/T+1 resale (Trader feature) and which instruments qualify.
6. The owner's tax status (resident individual) for dividend WHT and any stamp-duty treatment of same-day round trips on the owner's statements.
7. Actual dates and amounts of stamp duty deducted by MCDR/broker since 2026-07-29 (compare against the 0.0005 per side assumption).

---

## 9. Fee schedule model, scope grammar and reconciliation (update 2026-10-05)

**Scope grammar.** `scope` = `;`-separated `key=value`, keys {market, segment, instrument, currency, broker, component, plan}. Legacy: `EGX` -> market=EGX; `EGX:equities` / `EGX:listed_equities` -> market=EGX;instrument=equity; `broker:<x>` -> broker=x; `EGX:main_market_high_and_moderate_activity` -> market=EGX;segment=main_high_moderate; `sim` -> simulation assumption matching any context (MAX_PARTICIPATION only for REAL rules). Lookups take a `TradeContext` (market, segment, instrument, currency, broker, plan). A rule constrained on an attribute the context does not know **blocks** (`UnknownRule` naming the attribute); most-specific match then latest `effective_from` wins; two usable winners -> `AmbiguousRule`. Today the daily lane knows market=EGX, instrument=equity (the lab's declared scope: EGX-listed equities) and the security's currency; **segment, broker and plan are not recorded anywhere**, so segment- or broker-scoped real rules block (intended).

**Fee levels.** Each COMMISSION / EXCHANGE_FEE / TAX row is one component with `level`:
* `order`: fixed part once per order, rate on the order's cumulative executed notional, min/max on the order total; execution k is attributed A(cum_k) - A(cum_{k-1}) so fill-by-fill booking sums exactly to the order total.
* `execution`: charged per execution with its own min/max/rounding.
* no `level`: undeclared - computed only for single-execution orders (where both levels agree), otherwise unknown.
* optional `refund` (order level): charged at placement on the intended notional, refunded on close as a separate negative line (`unexecuted_rate` or `recompute_on_executed`); replay refuses these (not bookable fill-by-fill).
Rounding: each component amount half-up to the piastre at its level. Owner-reported facts from the Thndr order-fees article: brokerage per ORDER (encoded `level=order`), FRA per EXECUTION (no FRA rate known, so no row).

**Reconciliation** (`config/fee_reconciliation_cases.json`, `egxlab.execution.rules.reconcile`). Case: Thndr order-fees article (https://support.thndr.app/en/articles/638558-thndr-order-fees), single execution, notional EGP 5,000, stated total **EGP 11.75** including brokerage and stamp duty (owner-reported; page not archived here). With the public candidate rows loaded as FIXTURE and a test-assumed plan=standard: brokerage 7.00 + stamp duty 2.50 + EGX 0.50 + MCDR 0.50 + IPF 0.25 = **10.75**, residual **1.00**, status **BLOCKED** - FRA and risk insurance missing. Ignoring those, the known components do not reconcile (NOT_RECONCILED, residual 1.00). The residual is not attributed to FRA/risk insurance and no rate is tuned to close it; with plan unknown the brokerage component is missing too.

**Still missing / to obtain from primary pages or the owner's contract notes:** FRA fee rate and level; risk-insurance rate and level (and whether it is the IPF); levels of the EGX, MCDR, IPF and stamp-duty components; whether the EGX EGP 5,000 cap is per order, execution or day; the true effective dates of every `placeholder` row; the owner's broker plan.
