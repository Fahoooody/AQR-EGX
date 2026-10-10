# Backtrader isolated comparison plan (10 October 2026)

Status: **PLAN ONLY. NOTHING WAS RUN.** Backtrader was not installed, imported or executed. No toy data, harness or
result exists yet. The expectations below are written first so that a later run can be judged against them.

Purpose: find where Backtrader's broker and ledger behaviour matches ours, needs an adapter, or cannot represent an EGX
rule. Agreement between two engines is a **cross-check, not proof**: neither engine is shown to model the exchange
correctly, and our replay stays the authoritative source for portfolio results (DR-003, DR-009). This plan does not
promote Backtrader to any role.

## 1. Source and licence

- Backtrader `mementum/backtrader` at `b853d7c90b6721476eb5a5ea3135224e33db1f14`. Source headers say GPLv3-or-later; the
  handoff reports a last commit dated 19 April 2023 (`TAURIC_AND_BACKTRADER.md`, not re-read).
- **Lead-verified facts** (snapshot `...\lse_reuse_handoff_20261009\additional_sources\`, 20 of 20 hashes match):
  - `setup.py:87-93`: classifiers list Python 3 up to 3.7 only. Compatibility with Python 3.12 is **unestablished**.
  - `backtrader/comminfo.py:229-237`: fixed commission = `abs(size) x commission`. It scales with size and takes no order id.
  - `backtrader/brokers/bbroker.py:228,690-700`: the default `filler=None` fills the whole remaining size regardless of volume.
  - `backtrader/fillers.py`: offers `FixedSize`, `FixedBarPerc` and `BarPointPerc`.
- **Handoff claims, not re-read:** normal market orders fill on a later bar, and cheat-on-close / cheat-on-open modes exist;
  the broker releases cash when a position closes (no settlement delay); there is no verified equivalent for EGX action
  timing, lots, exchange restrictions or pending-order treatment.
- The snapshot holds only 7 Backtrader files (`LICENSE`, `README.rst`, `setup.py`, `bbroker.py`, `comminfo.py`,
  `fillers.py`, `cerebro.py`). Indicators, analysers and feeds were never read.
- **Licence consequence is a separate decision.** GPLv3-or-later is a strong copyleft licence. Decide before any
  Backtrader code, or code derived from it, enters this repository. This plan keeps all Backtrader code and the harness out of
  the repository.

## 2. Our side: what the replay does

From `src/egxlab/execution/replay.py`, `execution/fees.py` and DR-009:

- A decision after the close of `signal_session` fills only on a later session of the bar calendar. Price basis is `open`
  by default, or `close`.
- A session is eligible only with a bar, volume above 0, a usable price and no limit lock. Up to `max_wait_sessions` (5)
  ineligible sessions are skipped, then the order is rejected.
- Fill quantity is at most `participation_cap x bar volume`, rounded down to the lot size. A remainder carries for
  `carry_sessions` further sessions, then expires.
- Buys are limited to available cash (settled cash minus purchase obligations), costs included. Sells are limited to shares
  held.
- `owner-flat-egp2`: EGP 2 once per executed order id, however many fills, attributed to the first execution. An order with
  no execution costs 0. A replacement order with a new id is a new order.
- Sale proceeds are receivables until settlement (T+2). They do not fund buys before then.
- Corporate actions: holders at the ex-date open are entitled (DR-003, DR-009 section 4).

## 3. Cases

Every case uses tiny synthetic bars with round numbers, so the expected result can be worked by hand. DEMO origin, no
real data. "Basis" says where the Backtrader expectation comes from: **L** lead-verified source line, **H** handoff claim,
**U** unverified expectation to be tested.

| # | Case | Expected under our replay | Expected Backtrader result | Basis | Class |
|---|---|---|---|---|---|
| 1 | **Next-session timing.** Signal on the close of session t. | Fill on t+1 at the open. No fill on t. | Market order fills on the next bar's open. Same-bar cheat modes stay off. | H | **Match** (with cheat modes off) |
| 2 | **Insufficient cash.** Buy larger than settled cash. | Quantity reduced to what cash and costs allow, rounded to the lot; nothing fills at zero cost. | Order likely rejected as a whole (margin/cash check), not reduced. | U | **Adapt**: a sizing adapter (`AffordableSizer`) computes our affordable quantity before the order, so both sides get the same order. |
| 3 | **Partial fills with a participation cap.** Order larger than cap x volume. | Fill up to cap x volume, lot-rounded; remainder carries `carry_sessions`, then expires and is reported. | `FixedBarPerc` limits each fill to a share of the bar volume; the remainder stays live. No lot rounding. Carry expiry by order validity. | L (fillers exist), U (behaviour) | **Adapt**: `LotRoundedBarPercFiller` (lot rounding, and a per-security per-bar volume budget shared across orders) plus order validity for expiry. |
| 4 | **EGP 2 once per executed order id**, including partial fills and a cancelled remainder. | EGP 2 on the first execution only; none for later partial fills; none if the order never executes; a replacement order costs EGP 2 again. | The commission hook receives size and price, not an order id, and a fixed commission scales with size (`comminfo.py:229-237`). | L | **Adapt**: `PerOrderFeeAdapter` sets broker commission to 0 and charges EGP 2 on the first execution of each order reference (from the order notification) as a cash deduction. The fee then does not pass through the commission hook, so agreement on fees would partly test the adapter. |
| 5 | **Zero volume.** A bar with volume 0 (and a later normal bar). | Ineligible; skipped; fills on the next eligible session if within 5 sessions, else rejected. | With the default filler the whole size fills regardless of volume (`bbroker.py:228,690-700`), a **mismatch**. With a volume filler a zero-volume bar fills 0 and the order stays live. | L, U | **Adapt**: use the volume filler of case 3 plus a 5-session validity. Record the default-filler mismatch as a finding. |
| 6 | **Unsettled proceeds, T+2.** Sell, then try to buy with the proceeds before settlement. | The buy is limited to settled cash; the proceeds are a receivable until T+2. | Cash is released when the position closes, so the buy would be funded at once. | H | **Unsupported** natively. An adapter (`SettlementHoldBroker`) can hold proceeds back, but that re-implements our rule, so agreement proves little. Record as unsupported. |
| 7 | **A split and a dividend.** Holder across an ex-date. | Holder at the ex-date open is entitled; share count or cash follows the action events. | No corporate-action event handling was seen in the saved files; Backtrader usually relies on adjusted prices. Not established. | U | **Unsupported or adapt, undecided.** Settle it by reading the unsaved feed code first. An adapter would apply our events to the BT account, again re-implementing our rule. |
| 8 | **Differing session calendars.** Two securities, one missing a session the other has. | Missing session is ineligible for that security only; the calendar is the sessions observed in the bars. | Several feeds are aligned by Backtrader's clock; how a missing bar is handled was not established. | U | **Adapt, undecided**: pass an explicit union calendar with missing bars marked, or run each security separately. Do not invent prices to fill the gap. |
| 9 | **Close-only data, no fabricated OHLC.** | Works with `price_basis=close`: fills at a later session's close. | A feed expects open, high, low, close and volume. Standard market orders fill at the next open. A close-only series would need open/high/low supplied. | H, U | **Unsupported without fabrication.** Do not copy the close into open/high/low to make it run. Record it as not compared. |

Optional, later, if the table above is promising: compare Backtrader's indicator values with ours on one synthetic price
series (a pure calculation; no broker). It is not part of the first run.

## 4. How to run it (when the owner approves)

Backtrader is GPLv3-or-later and old. **Never install it into the project environment**
(`C:\Users\mofah\AppData\Local\egx-py312`), and keep the harness outside this repository until the licence decision is made.

1. **Network.** The snapshot has only 7 of Backtrader's files, so the full source at the pinned commit must be fetched. That
   is a network request and needs the owner's explicit yes (state: the repository `mementum/backtrader`, one commit, a
   few MB). No market or provider request is involved.
2. **Scratch folder** outside the repository, in the existing reuse area, for example
   `C:\Users\mofah\egx-reuse\bt-compare\`. Nothing there is committed.
3. **Isolated environment:** `py -3.12 -m venv C:\Users\mofah\egx-reuse\bt-compare\venv`. If Python 3.12 fails to import
   Backtrader, record the error and stop. Whether to obtain an older Python is the owner's decision (the classifiers stop at
   3.7).
4. **Source:** `git clone https://github.com/mementum/backtrader`, then `git checkout b853d7c90b6721476eb5a5ea3135224e33db1f14`.
   Before use, hash the 7 saved files in the clone and compare them with `additional_sources\source_manifest.json`.
5. **Install:** `venv\Scripts\python -m pip install --no-deps <clone folder>`. No plotting package. Feed bars from CSV
   with Backtrader's own CSV feed, so pandas is not needed in that environment. Save `pip freeze` with the results.
6. **Fixtures:** one small script in the project environment writes the toy bars (CSV) and orders (JSON), runs our
   `execution.replay.simulate` on them and writes its fills as JSON (using the DEMO origin and a scratch home).
7. **Backtrader run:** a second script, in the isolated environment, reads the same CSV and JSON, applies the adapters named
   above and writes its fills as JSON.
8. **Compare:** a third script using only the standard library diffs the two JSON files case by case.
9. **Record:** a dated note with the Backtrader commit, Python version, `pip freeze`, the scripts' hashes and, per case, the
   expected class from the table above, what happened, and which engine matched a hand calculation of the stated rule.

## 5. Reading the outcome

- A case counts as **match** only if fills, fees and cash agree to the cent on the hand-worked example. Otherwise it is
  **adapt** (list the adapter) or **unsupported**.
- A disagreement is settled by the written rule, not by either engine. Our replay is changed only through a bug
  reproduction, never to agree with Backtrader.
- A case that needs an adapter that re-implements our rule (4, 6, 7) is weak evidence either way.
- Whatever the result, official EGX portfolio results continue to use our replay. A signals-only Backtrader prototype, or
  reuse of its indicators, may save more work than a second broker; that is decided from this evidence and the licence
  decision.
