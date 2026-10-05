# Qlib execution pilot vs narrow EGX replay (measured)

Script: `experiments/qlib/adapter_prototype.py` (run: `/tmp/qlibenv/bin/python experiments/qlib/adapter_prototype.py`),
machine-readable output: `results.json`. Narrow replay: `pytest tests/invariants/test_execution_replay.py
tests/invariants/test_ledger_book.py` = 12 passed (run with the project `.venv`, untouched). Everything below was run unless
marked **(code-read)**. FIXTURE rule values from the tests (commission 0.1% min 2.00, exchange 0.05%, sell tax 0.1%, lot 10, cap 10%) --
not real EGX terms. Qlib money is float; narrow is Decimal.

## Environment
| Item | Measured |
|---|---|
| Package | `pyqlib==0.9.7` (PyPI wheel; qlib.__version__ 0.9.7). Upstream git revision: **not determinable** (wheel has no VCS metadata / direct_url.json) |
| Python | 3.11 venv `/tmp/qlibenv` (outside the repo) |
| Install wall time | about 122 s first install (venv create 11:12:43 -> pip log last write 11:14:45); 115 s for a second venv (`/tmp/qlibenv_p2`, pip cache possibly warm) |
| Size / deps | 1.4 GB venv, 1.2 GB site-packages; 191 installed packages (`pip list`, incl. pip); pyqlib declares 43 `Requires-Dist` (incl. mlflow, redis, pymongo, cvxpy, lightgbm, jupyter, gym, matplotlib). No torch pulled in |
| Conflicts | `pip check` clean. Unconstrained resolution picked **pandas 3.0.6 + numpy 2.4.6**; the project pins `pandas<3`. Re-ran the whole prototype with pandas 2.3.3 / numpy 2.4.6 (`/tmp/qlibenv_p2`): identical match/diff pattern in all 15 rows. `import qlib` prints a gym "unmaintained / no NumPy 2" warning; gym 0.26.2 is a hard dependency |

## Seams (read in `qlib/backtest/{exchange,position,account,decision,executor}.py`)
| Need | Seam in Qlib 0.9.7 | Status |
|---|---|---|
| Deal price = next open | `Exchange(deal_price="open" or (buy,sell))`; decisions execute in the step they are generated, so "signal after t close" is strategy/driver discipline | ran (1a, 1c, 6). NaN deal price silently falls back to close with a warning **(code-read)** |
| Lot rounding | `trade_unit` + `$factor`; floor via `(amt*factor+0.1)//unit`; disabled if any `$factor` is NaN where `$close` exists **(code-read)** | ran (2a, 5a with None) |
| Participation cap | `volume_threshold=("current","0.1*$volume")` (qlib expression), clipped before lot rounding | ran (2a, 2b) |
| Suspension | NaN `$close` = suspended; order deals 0 | ran (2a). A zero-volume bar with a close is **tradable** by default (2c) |
| Limit-locked | `limit_threshold` float (`$change >=/<= +-thr`, direction-specific, no tick tolerance) or expression tuple | ran (3); `$change` must be supplied by the data provider |
| Costs | single `open_cost`/`close_cost` rate + `min_cost` on the total; `impact_cost`; floats, no rounding. Defaults 0.0015/0.0025/5.0 are applied if unset **(code-read)** | ran (1b: diff) |
| Cash settlement lag | only `Position.settle_start("cash")`: sale proceeds held until the end of the same step; no T+n, no calendar | ran (4: diff; custom subclass: match) |
| Dividend entitlement/payment | none (grep for dividend/split/corporate in backtest package: no hits) | ran (5a manual) |
| Split/bonus shares | none; `$factor` only adjusts price/unit conversion, `Position.amount` is never rescaled **(code-read)** | ran (5a manual `amount *= 2`) |
| Partial fills | `Order.deal_amount` set per call; no remainder, carry or expiry | ran (2a/2b need driver) |
| Cost basis, realized P&L, receivables, fees total | `Position` holds amount/price(last close)/weight/count and cash only | ran (3b, 5b: absent) |

## Scenario results
Narrow expectations are the hand-calculated numbers in the tests. "Qlib" = Exchange + Account (direct `deal_order`, rows 1-5; real
`SimulatorExecutor`/`backtest_loop` in row 6) over an in-memory-built qlib bin provider (2 securities x 10 sessions per scenario).

| # | Scenario | Narrow replay | Qlib | Match | Adaptation needed |
|---|---|---|---|---|---|
| 1a | Same-session impossible, fill at next open | 03-02, 11.00, 100 | same | yes | Caller must enforce signal < step (Exchange has no signal time) |
| 1b | Commission 0.1% min 2.00 + exchange fee 0.05% | fees 2.55, cash 98,897.45 | fees 2.00, cash 98,898.00 | **no** | Min applies to the combined rate. Needs override of `Exchange._calc_trade_info_by_order` (94-line parent method; override not written) |
| 1c | Fill at close basis | 11.20 | 11.20 | yes | none |
| 2a | Suspended day skip + 10% cap + lot floor + expiry | 500 @ 20.00 on 03-04, fees 15.00, cash 89,985.00, remainder 300 expired | same | yes | Skip/wait/carry/expire driver (`run_orders`, 45 lines); native: NaN-close suspension, `volume_threshold`, `trade_unit` |
| 2b | Carry 1 session | 500 + 200 (fees 15.00 + 6.30), cash 85,778.70, 100 expired | same | yes | same driver |
| 2c | Zero-volume bar | skipped | 800 filled on the zero-volume bar when no `volume_threshold` is set | **no** | Must always configure the threshold (or map volume 0 to NaN in the provider) |
| 3 | Limit-locked sell blocked, then 400 @ 16.50 fee 16.50 | as left | same, both float `0.2` and expression variants | yes | Expression variant hard-codes a 0.1999 constant; one-tick tolerance / dated PRICE_LIMIT rules not expressible (tolerance cases not run) |
| 3b | Basis 9,000.00, realized 583.50, proceeds pending to 03-05, available 1,000.00 | as left | cash 7,583.50 at once; no basis/realized fields | **no** | Parallel ledger required |
| 4 | Buy funded only by settled cash (T+2) | buy_early rejected, buy_late 03-04, cash 6,962.50 | default: buy_early fills, cash 1,955.00; `settle_start("cash")`: same wrong result | **no** | -- |
| 4' | same, with `LaggedCashPosition` | as above | exact match | yes | Subclass overriding `Position._sell_stock` + dated queue + release hook (19 lines); unknown-lag state and purchase-obligation netting not modelled |
| 5a | Split 2:1 + dividend + fees: shares / final cash | 150 sh, cash 9,220.20 | same | yes (adapter-written) | Split, entitlement, receivable and payment all hand-coded in `corp_actions` (12 lines); rates contrived (0.00104/0.00105, min 0) to isolate accounting |
| 5b | Avg cost 75.078, realized 241.90, receivable held back, equity | as left | fields absent | **no** | Parallel ledger required |
| 6 | Full `BaseStrategy` + `SimulatorExecutor` loop | cash 98,897.45 | cash 98,898.00, loop runs unpatched on pandas 3 and 2.3.3 | no (1b) | Calendar needs one row beyond `end_time`; benchmark required when portfolio metrics on |

Totals: 8 of 15 rows match; the 8 include only 2 (4', 5a) that needed Qlib-side custom accounting code.

## Adaptation burden (lines in this prototype, counted by `ast`)
Driver `run_orders` 45; `LaggedCashPosition` 19; corporate actions 12; provider writer 27 = 103 lines for the matching rows, **plus**
a cost override (about 94 lines to copy), **plus** a ledger for basis/realized P&L/receivables/fee totals/errors (not written; the narrow
`ledger/book.py` is 431 lines of which most is exactly this). Narrow replay: `replay.py` 252 + `rules.py` 168 + `book.py` 431 = 851 lines.
Not tested here and therefore not scored: Decimal-exact money, strict "unknown rule blocks" behaviour, ledger corrections / idempotency / hash
chain, as-known-at views, point-in-time rules. No Qlib number above is an estimate for an unbuilt component.

## Limits of this pilot
One fixture set, FIXTURE rule values, float vs Decimal compared at 1e-6 only. Qlib's backtest features not related to execution
accounting (strategies, analysis, models) were not evaluated. Cases marked (code-read) were not executed.
