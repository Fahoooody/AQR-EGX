# DR-005 — Qlib execution extension vs narrow EGX replay

Status: proposed. Evidence: `docs/evidence/qlib_comparison.md` (17 fixtures, reproducible via `experiments/qlib/reproduce.sh`),
`experiments/qlib/RESULTS.md`. Pinned: pyqlib 0.9.7 = microsoft/qlib tag v0.9.7, commit da920b7f954f48ab1bb64117c976710de198373e,
wheel sha256 f74d6344...ecae, lock `experiments/qlib/requirements-qlib.lock.txt`. Narrow engine: DR-003 (`execution/{rules,replay}.py`,
`ledger/book.py`, 851 lines, 12 invariant tests passing).

## Decision (unchanged by the reproducible re-run)
**The narrow replay + ledger remains the only execution/accounting engine.** Qlib is not adopted for execution. It may still be
used as a research library (factor expressions, models) behind the existing `qlib` optional extra; nothing in `src/egxlab` imports it.
We do not build or maintain two production engines.

## Why (measured: 17 fixtures with hand-calculated expectations, default vs adapted Qlib)
- Matches by default (4/17): next-open and close fills, cash-limited buys with component-equivalent costs (FX-01, 03, 13a/b).
- Default-engine limitations fixed by documented config, 1 line each: participation cap (`volume_threshold`), limit lock
  (`limit_threshold`), zero-volume bars (tradable by default). They still need a 54-line order loop (wait / carry / expire).
- After adaptation all 17 match, but only with code that replaces Qlib accounting: per-component fees with a commission minimum
  (`Exchange._calc_trade_info_by_order` re-cost, 12 LOC) **and** buy cash clipping (`_get_buy_amount_by_cash_limit`, 8 LOC; the cost
  override alone persisted: 90 sh, cash -0.45 in FX-16); T+n and unknown-lag cash queue (`Position._sell_stock`, 13 LOC; the documented
  `settle_start("cash")` persisted: same-step only); average cost / realized P&L (18 LOC); split, dividend receivable/payment, cash in
  lieu, fee events (34 LOC, Qlib has none); rule gate for unknown rules (6 LOC, Qlib silently applies its own cost defaults).
  Total 147 Qlib-side lines to match what the narrow tests assert, and the result is a parallel ledger (DR-003 condition for preferring narrow).
- Still unproven for Qlib: Decimal money (floats matched within 0.004), corrections / idempotency / hash chain, as-known-at views,
  rule provenance, one-tick lock tolerance. Dependencies: 191 packages, 1.4 GB, hard `gym` (unmaintained), unconstrained pandas 3.
- Nothing unbuilt was credited; every cell comes from a run recorded in `experiments/qlib/results.json`.

## Consequences
- `experiments/qlib/` stays as a reproducible probe, not imported by production code.
- Qlib outputs (signals, factors) enter only through the next-eligible-session replay, never as fills.

## Reversal criterion
Re-run `reproduce.sh` against a new pyqlib release. Reconsider Qlib for execution only if **all** hold: (a) FX-02, 07, 08, 09, 14, 16
match with documented config / extension points and no `Exchange` or `Position` method overrides; (b) per-component costs with a
commission minimum and a dated settlement calendar are supported; (c) cost basis, realized P&L and corporate-action / receivable
events are supported, or we accept dropping them from `ledger/book.py`; (d) Decimal money, or float error shown below the piastre on
the invariant fixtures. Also reopen if narrow-engine maintenance grows beyond 1,500 lines for behaviour Qlib covers natively.

## Open
Real EGX rules (DR-003 open questions) are unchanged; every number above is a FIXTURE value, not evidence of EGX terms.
