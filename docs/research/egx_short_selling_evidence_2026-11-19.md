# EGX Short-Selling & Securities Lending Primary Evidence Review (as of 2026-11-19)

Scope: Bounded read-only review of public Egyptian regulatory (`fra.gov.eg`, `egx.com.eg`) and market-infrastructure (`MCDR`) disclosures to determine what rules can be modeled for **opt-in hypothetical competition shorting** (`T-101`) vs. what remains unverified for real EGX execution.

## 1. Confirmed Regulatory Framework (`FRA` / `EGX` / `MCDR`)

Prior project check (7 November 2026, `Owner Decisions and Memory Policy.md`) plus today's bounded public review (`2026-11-19`) confirm:

| Item | Reported Parameter / Fact | Sources & Status |
|---|---|---|
| Core regulation | **FRA Board Decision No. 155 of 2026** (securities lending & borrowing for short selling) + **FRA Chairman Decision No. 3350 of 2026** (standard guiding contract) | Published FRA regulatory announcements, Oct–Nov 2026 |
| Market infrastructure | **MCDR Central Lending System** linking MCDR, EGX, licensed brokers, and custodians (plus registered broker-arranged direct lending contracts) | FRA / EGX / MCDR rollout briefings |
| Initial collateral & proceeds | **150% total initial coverage**: **100%** short-sale proceeds retained at MCDR (invested in approved fixed-income instruments) + **50%** minimum cash margin collateral from borrower prior to execution | FRA Decision 155/2026 rule summaries |
| Maintenance margin & forced cover | Intraday/daily mark-to-market; margin call triggered at **140%** total coverage requiring top-up to **150%** within **2 working days**, else mandatory broker automatic buy-in / share return | FRA Decision 155/2026 rule summaries |
| Position & pool caps | **40%** max of free-float shares lendable per listed issuer; **2%** max per single investor & related parties (**5%** for direct contracts) | FRA Decision 155/2026 rule summaries |
| Execution price rule | Uptick / non-downtick pricing: borrowed shares must sell at `>=` last traded price when prior price movement was upward | FRA Decision 155/2026 rule summaries |
| Corporate action obligation | Lenders retain cash/stock dividends, subscription rights, and voting rights; borrowers owe equivalent dividend-in-lieu compensation settled via MCDR | FRA Decision 155/2026 rule summaries |
| Broker qualification | Minimum **EGP 5M** shareholders' equity (**EGP 10M** if combined with margin trading), **>= 15%** 6-month average net liquid capital ratio, certified real-time MCDR connectivity | FRA Decision 155/2026 rule summaries |
| Security selection criteria | Filtered by weighted methodology over **free float**, **liquidity** (volume & trading frequency), and **volatility** (distinct from ordinary margin list) | EGX / FRA framework announcements |
| Rollout phase (as of 19 Nov 2026) | Technical simulations, brokerage training (27 Oct), and MCDR central-lending system trials active; commercial launch described as imminent | Owner 7 Nov check + Nov 2026 market reports |

## 2. Unverified Real-Market Facts (Must Fail Closed)

The following items are **NOT established** from primary evidence as of `2026-11-19`:

1. **Confirmed commercial effective date:** No dated official EGX effective-date notice confirming live commercial go-live.
2. **Official eligible ISIN list & live pool utilization:** No published machine-readable list of short-eligible EGX ISINs or daily MCDR lendable inventory.
3. **Broker-specific tariff & financing schedule:** No primary broker tariff specifying annual borrow fee rates (bps p.a.), MCDR proceeds yield-rebate split, locate/arrangement fees, or recall notice hours per broker/account.
4. **Historical borrowability & borrow-cost time series:** Historical point-in-time borrow availability and rates for past EGX sessions do not exist; any historical short simulation is **strictly hypothetical**.
5. **Account & Rule 7 authorization:** `docs/WORKER_RULES.md` Rule 7 remains unamended (`No shorting, leverage or derivatives`).

## 3. AQR Engineering Disposition (`T-101`)

- **Default application paths:** Strictly **long-only** (`enabled = False`); `docs/WORKER_RULES.md` untouched.
- **Real-market short execution / proposals:** Permanently blocked (`UNVERIFIED_EGX_SHORT_RULES`) unless primary broker tariff, official eligible ISIN list, commercial effective date, and Rule 7 amendment are explicitly supplied.
- **Hypothetical competition research (`HYPOTHETICAL_COMPETITION_SHORTING`):** Opt-in, explicitly labeled, versioned `ShortingProfile` / `UserShortingProfile` defaults modeled from Decision 155/2026 structural parameters (**50%** initial cash margin -> **150%** total coverage, **140%** maintenance margin call, **2-day** cure / forced cover, explicit annual borrow bps + locate fee + dividend-in-lieu liability, strategy eligibility allowlist separating `pairs`/`factors`/`hedge` from long-only strategies), compared side-by-side against identical long-only baselines.
