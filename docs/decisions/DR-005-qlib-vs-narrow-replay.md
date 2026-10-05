# DR-005 — Qlib execution extension vs narrow EGX replay

Status: proposed. Evidence: `experiments/qlib/RESULTS.md`, `experiments/qlib/adapter_prototype.py` (pyqlib 0.9.7; upstream git
revision not determinable from the PyPI wheel). Narrow engine: DR-003 (`execution/{rules,replay}.py`, `ledger/book.py`, 851 lines,
12 invariant tests passing).

## Decision
**The narrow replay + ledger remains the only execution/accounting engine.** Qlib is not adopted for execution. It may still be
used as a research library (factor expressions, models) behind the existing `qlib` optional extra; nothing in `src/egxlab` imports it.
We do not build or maintain two production engines.

## Why (measured, 6 scenario families, 15 comparison rows, hand-calculated expectations)
- Native and matching: next-open / close deal price, `trade_unit` lot floor, `volume_threshold` participation cap, NaN-close
  suspension, float or expression limit lock (rows 1a, 1c, 2a, 2b, 3). These needed a 45-line driver for wait/carry/expire.
- Not matching without replacing Qlib accounting: (1b) commission minimum applies to one combined rate, so commission + exchange fee
  + tax cannot be expressed (needs a copy of the 94-line `_calc_trade_info_by_order`); (4) cash settlement is same-step only, no
  T+n or calendar (needs a `Position._sell_stock` subclass + dated queue); (3b, 5b) `Position` has no cost basis, realized P&L,
  receivables or fee totals; no dividend entitlement/payment or split event exists at all (hand-coded in the prototype).
- Zero-volume bars fill in full unless `volume_threshold` is always set (2c). Defaults for costs (0.0015/0.0025/5.0) are applied silently
  and a NaN deal price falls back to close (code-read), both conflicting with "unknown rules block" and "no silent fallback".
- Qlib money is float; our canonical records are Decimal to the piastre. Dependencies: 191 packages, 1.4 GB, hard `gym` (unmaintained,
  warns about NumPy 2), unconstrained pandas resolved to 3.0.6 versus our `pandas<3` (prototype re-run clean on pandas 2.3.3).
- Matching rows with Qlib-side custom accounting still required a parallel ledger (basis, realized P&L, receivables), i.e. the
  DR-003 "maintaining a parallel ledger anyway" condition. Correctness scores only count what ran; no unbuilt component was credited.

## Consequences
- Keep `experiments/qlib/` as a reproducible probe; it is not imported by production code and is excluded from invariants.
- Anything Qlib produces (signals, expression factors) enters through the same next-eligible-session replay, never as fills.

## Reversal criterion
Re-run `adapter_prototype.py` against a new pyqlib release (or a new fixture set). Reconsider adopting Qlib for execution only if
**all** hold: (a) rows 1b, 3b, 4, 5b pass without subclassing `Exchange._calc_trade_info_by_order` or `Position`, through documented
config/extension points; (b) per-component costs with a commission minimum and a dated settlement calendar are supported;
(c) cost basis / realized P&L / corporate-action and dividend-receivable events are supported or we can drop `ledger/book.py`
scope for them; (d) money is Decimal or the float/Decimal difference is shown to be below the piastre on the invariant fixtures.
Also reopen if narrow-engine maintenance (`replay.py` + `rules.py` + `book.py`) grows beyond 1,500 lines for behaviour Qlib covers natively.

## Open
Real EGX rules (DR-003 open questions) are unchanged; every number above is a FIXTURE value, not evidence of EGX terms.
