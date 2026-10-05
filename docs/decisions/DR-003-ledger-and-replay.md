# DR-003 — Accounting ledger and execution replay

Status: proposed. Code: `src/egxlab/ledger/`, `src/egxlab/execution/{rules,replay}.py`.
## Semantics chosen
- **Append-only, hash-chained.** `LedgerWriter.append` is idempotent on `event_id` (identical payload = no-op,
  different payload = `IdempotencyConflict`). `chain_hash = sha256(prev_hash + payload_hash)`; `verify_chain` also
  checks indexed columns against the payload. Tamper-evident only against checkpoints kept elsewhere.
- **Corrections = reversal.** A `CORRECTION` (same lane/account, referenced event must exist) removes its target from
  the rebuilt book whatever its date ("restated" view); correcting a correction restores the original. Replacements
  are ordinary new events. An as-known-at view = filter inputs by `recorded_at` before `rebuild`.
- **Book** (`rebuild`, pure, Decimal, average cost). Same-date order: opening positions, corporate-action events
  (holders at the ex-date *open* are entitled), then input order. Fill fees enter buy basis / reduce sell proceeds.
- **Cash.** Fill cash moves on explicit `settlement_date`, else `SettlementPolicy` (SETTLEMENT_LAG_SESSIONS rule +
  explicit session calendar, `{"sessions": N}`), else SETTLEMENT_UNKNOWN (flagged; never assume T+2).
  `available_cash = settled cash − dated and unknown purchase obligations`; unsettled/unknown sale proceeds and
  dividend receivables never fund a buy. Overselling raises (no shorting); negative cash / unfunded buys go to `errors`.
- **Dividends:** entitlement → receivable (held × cash/share unless `amount` given; expected pay date in
  `settlement_date`); payment moves receivable → cash; partial payment leaves the residual receivable and warns.
  `derive_corporate_action_events` never derives payments (cash receipt must be confirmed).
- **Share adjustments:** factor in `price`, cash-in-lieu in `amount`; else fractions kept + `FRACTIONAL_SHARES_UNRESOLVED`.
- **RuleBook:** REAL-only by default; FIXTURE/DEMO only when allowed; REJECTED/SUPERSEDED/QUARANTINED ignored; two
  versions with the same latest `effective_from` → `AmbiguousRule`. Each cost item rounded half-up to the piastre
  (declared convention, not a sourced rule).
- **Replay:** fills only on calendar sessions strictly after `signal_session`, at next eligible open (or close).
  Eligible = bar, volume > 0, price present, not limit-locked (high == low at ≥ PRICE_LIMIT move, one-tick
  tolerance; both sides blocked). Qty ≤ lot-floor(cap × volume), ≤ affordable (binary search incl. costs), ≤ held for
  sells. `max_wait_sessions` (default 5) for a first eligible bar; remainder carries `carry_sessions` calendar sessions
  then expires. Strict mode rejects with `unknown rule: <TYPE>` (cost rules, lot, cap); non-strict costs unknown items
  at zero and flags them. Orders are processed per session in input order.
## What daily OHLCV cannot prove
Whether an order would have filled at the open/close, queue position, intraday limit-lock duration, auction vs
continuous price, market impact beyond the participation cap, or that volume was accessible to us. Replay fills are
modelled, never evidence of executable prices. high == low with PRICE_LIMIT unknown is flagged, not blocked.
## Open questions (owner/broker input needed)
1. Real commission (rate, min, VAT?), EGX/MCDR/FRA fees, stamp/capital-gains tax, dividend withholding — with sources.
2. Actual settlement cycle per instrument/date range and broker's rule for using unsettled sale proceeds.
3. Lot size, tick bands and daily price limits (and whether limits differ by index membership / session type).
4. Broker rounding of fees and of cash-in-lieu; how dividend payments are reported (gross vs net).
5. Contract change: dedicated `LedgerEvent.factor` for SHARE_ADJUSTMENT (currently carried in `price`).
