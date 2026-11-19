# EGX Short-Selling Framework Review (Secondary Summaries, Unarchived — 2026-11-19)

Scope: Bounded read-only review of reported Egyptian regulatory (`fra.gov.eg`, `egx.com.eg`, MCDR rollout reporting) structure to determine what structural rules can be parameterized for **opt-in hypothetical competition shorting** (`T-101`) vs. what remains unverified or unarchived for real EGX execution.

> [!NOTE]
> Parameter rows in §1 below are explicitly tagged `REPORTED_UNARCHIVED`: they synthesize secondary market/regulatory summaries and owner memory (`2026-11-07`) and are **not** backed by archived official Egyptian Gazette / FRA Board Decision PDFs with local SHA-256 hashes in this repository. Consequently, real-market execution stays hard-blocked (`UNVERIFIED_EGX_SHORT_RULES`).

## 1. Reported Regulatory Structure (`FRA` / `EGX` / `MCDR` — `REPORTED_UNARCHIVED`)

| Item | Reported Parameter / Fact | Sources & Status |
|---|---|---|
| Core regulation | **FRA Board Decision No. 155 of 2026** (securities lending & borrowing for short selling) + **FRA Chairman Decision No. 3350 of 2026** (standard guiding contract) | `REPORTED_UNARCHIVED` (Oct–Nov 2026 secondary reporting; official Gazette/FRA PDFs not yet archived locally) |
| Market infrastructure | **MCDR Central Lending System** linking MCDR, EGX, licensed brokers, and custodians (plus registered broker-arranged direct lending contracts) | `REPORTED_UNARCHIVED` (MCDR / FRA / EGX rollout summaries) |
| Initial collateral & proceeds | **150% total initial coverage**: **100%** short-sale proceeds retained at MCDR (invested in approved fixed-income instruments) + **50%** minimum cash margin collateral from borrower prior to execution | `REPORTED_UNARCHIVED` (structural summary for FRA 155/2026) |
| Maintenance margin & forced cover | Intraday/daily mark-to-market; margin call triggered at **140%** total coverage requiring top-up to **150%** within **2 trading sessions**, else mandatory broker automatic buy-in / share return (`cure_days` counts trading sessions) | `REPORTED_UNARCHIVED` (structural summary for FRA 155/2026) |
| Position & pool caps | **40%** max of free-float shares lendable per listed issuer; **2%** max per single investor & related parties (**5%** for direct contracts) — **not modeled** in single-name synthetic simulator (`modelling_caveats`) | `REPORTED_UNARCHIVED` (structural summary for FRA 155/2026) |
| Execution price rule | **Uptick / tick test:** short-position increases are blocked unless the prior price tick was upward (`prior_tick_up == True`); position reductions and covers remain permitted regardless of tick direction | `REPORTED_UNARCHIVED` (structural summary for FRA 155/2026) |
| Corporate action obligation | Lenders retain cash/stock dividends, subscription rights, and voting rights; borrowers owe equivalent dividend-in-lieu compensation settled via MCDR | `REPORTED_UNARCHIVED` (structural summary for FRA 155/2026) |
| Broker qualification | Reported **EGP 5M** shareholders' equity (**EGP 10M** if combined with margin trading), **>= 15%** 6-month average net liquid capital ratio, certified real-time MCDR connectivity | `REPORTED_UNARCHIVED` (structural summary for FRA 155/2026) |
| Security selection criteria | Filtered by weighted methodology over **free float**, **liquidity** (volume & trading frequency), and **volatility** (distinct from ordinary margin list) | `REPORTED_UNARCHIVED` (EGX / FRA framework summaries) |
| Rollout phase (as of 19 Nov 2026) | Technical simulations, brokerage training (27 Oct), and MCDR central-lending system trials active; commercial launch not yet confirmed live via dated notice | `REPORTED_UNARCHIVED` (Owner 7 Nov check + Nov 2026 market reports) |

## 2. Unverified Real-Market Facts (Must Fail Closed)

The following items are **NOT established** from primary evidence as of `2026-11-19`:

1. **Archived primary Gazette / FRA PDFs:** No official PDF / HTML snapshot with verified URL and SHA-256 is stored in `AQR-EGX` for Decision 155/2026 or 3350/2026.
2. **Confirmed commercial effective date:** No dated official EGX effective-date notice confirming live commercial go-live.
3. **Official eligible ISIN list & live pool utilization:** No published machine-readable list of short-eligible EGX ISINs or daily MCDR lendable inventory.
4. **Broker-specific tariff & financing schedule:** No primary broker tariff specifying annual borrow fee rates (bps p.a.), MCDR proceeds yield-rebate split, locate/arrangement fees, or recall notice hours per broker/account.
5. **Historical borrowability & borrow-cost time series:** Historical point-in-time borrow availability and rates for past EGX sessions do not exist; any historical short simulation is **strictly hypothetical**.
6. **Account & Rule 7 authorization:** `docs/WORKER_RULES.md` Rule 7 remains unamended (`No shorting, leverage or derivatives`).

## 3. AQR Engineering Disposition (`T-101`)

- **Default application paths:** Strictly **long-only** (`enabled = False`); `docs/WORKER_RULES.md` untouched.
- **Real-market short execution / proposals:** Permanently blocked (`UNVERIFIED_EGX_SHORT_RULES`) unless primary broker tariff, official eligible ISIN list, commercial effective date, and Rule 7 amendment are explicitly supplied.
- **Hypothetical competition research (`HYPOTHETICAL_COMPETITION_SHORTING`):** Opt-in, explicitly labeled, versioned `ShortingProfile` / `UserShortingProfile` defaults modeled from structure as reported in secondary summaries for Decision 155/2026 (**50%** initial cash margin -> **150%** total coverage, **140%** maintenance margin call, **2-session** cure window / forced cover, explicit annual borrow bps + locate fee + dividend-in-lieu liability, `min(max_short_exposure_pct, max_single_position_pct)` single-name cap, strategy eligibility allowlist separating `pairs`/`factors`/`hedge`), compared side-by-side against an identical **no-short (flat cash, 0% return; no long equity leg modeled)** baseline (`baseline_kind: FLAT_CASH_NO_SHORT`).
