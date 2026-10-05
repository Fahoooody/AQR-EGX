# Qlib execution pilot vs narrow EGX replay (measured)

Harness: `experiments/qlib/reproduce.sh`; machine-readable output: `results.json`; pinned lock: `requirements-qlib.lock.txt`. Narrow replay: `pytest tests/invariants/test_execution_replay.py
tests/invariants/test_ledger_book.py` = 12 passed (run with the project `.venv`, untouched). Everything below was run unless
marked **(code-read)**. FIXTURE rule values from the tests (commission 0.1% min 2.00, exchange 0.05%, sell tax 0.1%, lot 10, cap 10%) --
not real EGX terms. Qlib money is float; narrow is Decimal.

## Environment
| Item | Measured |
|---|---|
| Package | `pyqlib==0.9.7` (PyPI wheel; qlib.__version__ 0.9.7). Upstream revision: tag `v0.9.7` = commit `da920b7f954f48ab1bb64117c976710de198373e` (git ls-remote); wheel sha256 `f74d6344...ecae`; the wheel itself has no VCS metadata, so tag-to-wheel is inferred |
| Python | 3.11 venv `/tmp/qlibenv` (outside the repo); pinned lock now in `requirements-qlib.lock.txt` |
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

## Scenario results, adaptation burden
Superseded by the reproducible harness: see `docs/evidence/qlib_comparison.md` (17 fixtures, default vs adapted, LOC per adaptation, intermediate
variants) and `experiments/qlib/results.json`. Re-run with `experiments/qlib/reproduce.sh`. The first pilot (`adapter_prototype.py`, 15 rows, 8 matching, 103 adapter
lines) was folded into that harness and removed; its findings are unchanged except that the later harness also attempted the three mismatches it had left open
(commission minimum, cost basis / realized P&L, split / dividend) and they matched after about 12, 18 and 34 lines respectively, plus an `Exchange` cash-clipping override found necessary in FX-16.
