# Qlib vs narrow replay: reproducible comparison evidence

Status: evidence for DR-005 (decision unchanged). All numbers below are read from `experiments/qlib/results.json`, produced by
`experiments/qlib/reproduce.sh`. FIXTURE values only (commission 0.1% min 2.00, exchange fee 0.05%, sell tax 0.1%, lot 10, cap 10%,
limit 20%, T+2 sessions) taken from the narrow replay's tests: not evidence of real EGX or broker terms.

## Pinned revisions
| Item | Value |
|---|---|
| Package | `pyqlib==0.9.7`, wheel `pyqlib-0.9.7-cp311-cp311-manylinux2014_x86_64.manylinux_2_17_x86_64.whl` |
| Wheel sha256 | `f74d6344984dce6e774a90dc0b8ef7ff78d85036aba81b4bdc7bfa9e9184ecae` (PyPI JSON; `reproduce.sh` re-downloads and refuses on mismatch) |
| Upstream | `microsoft/qlib` tag `v0.9.7` = commit `da920b7f954f48ab1bb64117c976710de198373e` (`git ls-remote https://github.com/microsoft/qlib 'refs/tags/v0.9.7*'`, lightweight tag). That the wheel was built from this commit is inferred from the tag and the 2025-08-15 upload date, not verifiable from the wheel (no VCS metadata) |
| Runtime in results.json | Python 3.11.15, pandas 2.3.3, numpy 2.4.6 (the project's `pandas<3` pin; an earlier run of the first prototype on pandas 3.0.6 gave the same match pattern as on 2.3.3; this harness itself was run on 2.3.3 only) |
| Lock | `experiments/qlib/requirements-qlib.lock.txt` = `pip freeze` of the venv (190 pins), sha256 `f025b42a0464d7eec0a645161628abab0f39163ebe419a1eca275a7faa84e601`. Versions only, not hashes, except pyqlib's wheel hash which `reproduce.sh` checks |
| Narrow replay | project `.venv`, `pytest tests/invariants/test_execution_replay.py tests/invariants/test_ledger_book.py`: 12 passed in 0.91s |

Reproduce: `experiments/qlib/reproduce.sh` (venv at `/tmp/qlibenv_repro`, about 2.5 minutes incl. install, outside the repo; verified end to end
from a fresh venv). Layout: `fixtures/*.json` (FIXTURE-labelled inputs, expected values, cited narrow test), `reproduce.py` (provider writer, adaptations,
driver, comparison), `narrow_probe.py` (runs the narrow replay for the one derived fixture), `results.json`.

## Method and definitions
- **Fixture**: 2 securities x 10 sessions written as a Qlib file-provider dataset per run. Expected values are the Decimal hand-calculated
  assertions of the cited test (FX-16 is derived, hand-calculated and then cross-checked by running the narrow replay itself: it returned 80 sh, fee 2.40, cash 99.60).
  Qlib floats are compared to them within 0.004 EGP; `None` in an expectation is a wildcard.
- **Qlib default**: `Exchange(deal_price, trade_unit=lot, open_cost/close_cost = commission+exchange fee(+tax), min_cost = commission minimum)`, `Account`/`Position` as shipped, each
  order submitted once at the first session after its signal session (what a Qlib strategy does). FX-07 additionally carries the FX-06 execution adaptations as a declared `base` so
  that the ledger gap is isolated.
- **Qlib adapted**: the smallest tried variant that matched; every other variant that was run is in `results.json` (`variants`) and listed below. LOC = non-blank, non-comment,
  non-docstring lines of the adaptation (`reproduce.py: loc()`). Shared fixture/provider code (27 lines) is not counted.
- **Classification**: `matches by default`; `default-engine limitation (resolved by documented config)` (config arguments only); `matches after adaptation` (custom code);
  `persisted after adaptation` (the adapted variant still differs). No designated adapted variant persisted; persistence at an intermediate adaptation is in the next section.

## Scenario table
| ID | Expected (narrow, hand-calculated) | Qlib default | Qlib adapted (change; LOC) | Narrow replay | Classification |
|---|---|---|---|---|---|
| FX-01 | fill 03-02 open 11.00 x100, never 03-01 | 03-02 @ 11.00 x100 (matches) | none; LOC: 0 | pass (pytest) | **matches by default** |
| FX-02 | fee 2.55 (commission min 2.00 + exch 0.55), cash 98,897.45 | fee 2.00 (one combined rate, one minimum), cash 98,898.00 | `cost_components`: Exchange subclass re-costs per component; LOC: cost_components 12 | pass (pytest) | **matches after adaptation** |
| FX-03 | close basis: 11.20 on 03-02 | 11.20 on 03-02 (matches) | none; LOC: 0 | pass (pytest) | **matches by default** |
| FX-04 | 500 @ 20.00 on 03-04, fee 15.00, remainder 300 expires, cash 89,985.00 | one submission at 03-02 (suspended): no fill, cash 100,000.00 | `driver_basic` order loop + `volume_threshold` config; LOC: driver_basic 54 + volume_threshold 1 | pass (pytest) | **matches after adaptation** |
| FX-05 | 500 + 200 (03-04, 03-05), fees 15.00 + 6.30, remainder 100 expires, cash 85,778.70 | same: no fill | same as FX-04 (carry=1); LOC: driver_basic 54 + volume_threshold 1 | pass (pytest) | **matches after adaptation** |
| FX-06 | locked 03-02 skipped; 400 @ 16.50 on 03-03, fee 16.50; 200 expires; cash 7,583.50 | sells 600 @ 16.00 on the locked 03-02 session, fee 24.00 | `driver_basic` + `volume_threshold` + `limit_threshold=0.2` (config); LOC: driver_basic 54 + volume_threshold 1 + limit_threshold 1 | pass (pytest) | **matches after adaptation** |
| FX-07 | 03-04: basis 9,000.00, realized 583.50, pending 6,583.50, available 1,000.00 | available 7,583.50 at once; no basis / realized / pending fields | `lagged_cash` Position subclass + `basis_ledger` mixin (base: FX-06 adaptations); LOC: lagged_cash 13 + basis_ledger 18 | pass (pytest) | **matches after adaptation** |
| FX-08 | buy_early gets nothing; buy_late fills 03-04; cash 6,962.50 | buy_early fills 03-03; 200 SEC_B, cash 1,955.00 | `lagged_cash` Position subclass (default one-shot driver suffices); LOC: lagged_cash 13 | pass (pytest) | **matches after adaptation** |
| FX-09 | 03-08: 200 sh, basis 15,015.60, avg 75.078, receivable 250.00; 03-09 realized 241.90; 03-10 cash 5,224.40, dividend 250.00, fees 29.80; 03-11 cash 9,220.20, equity 21,520.20 | 03-08: 100 sh (split not applied); no basis, receivable or dividend | `lagged_cash` + `basis_ledger` + `event_wrapper` (split, dividend receivable/payment, custody fee); LOC: lagged_cash 13 + basis_ledger 18 + event_wrapper 34 | pass (pytest) | **matches after adaptation** |
| FX-10 | 2 sh, basis 64.00, avg 32.00, realized 2.00, cash 18.00 | 10 sh unchanged; no basis / realized | `basis_ledger` + `event_wrapper` (cash in lieu); LOC: basis_ledger 18 + event_wrapper 34 | pass (pytest) | **matches after adaptation** |
| FX-11 | 2.5 sh, basis 80.00, FRACTIONAL_SHARES_UNRESOLVED flagged | 10 sh unchanged; no warning | `basis_ledger` + `event_wrapper` (fraction flag); LOC: basis_ledger 18 + event_wrapper 34 | pass (pytest) | **matches after adaptation** |
| FX-12 | no fill; rejected 'unknown rule: COMMISSION' | fills 100 @ 10.00 with Qlib's own default costs (fee 5.00) | `rule_gate` pre-check; LOC: rule_gate 6 | pass (pytest) | **matches after adaptation** |
| FX-13a | 990 sh, fee 14.85, cash 85.15 | 990 sh, fee 14.85, cash 85.15 (matches) | none; LOC: 0 | pass (pytest) | **matches by default** |
| FX-13b | 980 sh, fee 102.90, cash 97.10 | 980 sh, fee 102.90, cash 97.10 (matches) | none; LOC: 0 | pass (pytest) | **matches by default** |
| FX-14 | fill fee 3.50; proceeds 996.50 unknown-settlement, available 0.00 | fee 2.50; 997.50 available at once | `lagged_cash` (lag=None never releases) + `cost_components`; LOC: lagged_cash 13 + cost_components 12 | pass (pytest) | **matches after adaptation** |
| FX-15 | no fill; rejected 'unknown rule: MAX_PARTICIPATION' | fills 100 (no cap configured), fee 2.00 | `rule_gate` pre-check; LOC: rule_gate 6 | pass (pytest) | **matches after adaptation** |
| FX-16 | 80 sh, fee 2.40, cash 99.60 (90 sh would cost 902.45 > 902.00) | 90 sh, fee 2.00, cash 0.00 | `cost_components` + `cash_clip` (override of `_get_buy_amount_by_cash_limit`); LOC: cost_components 12 + cash_clip 8 | pass (narrow_probe.py) | **matches after adaptation** |

Totals (17 fixtures): 4 match by default (FX-01, 03, 13a, 13b); 13 match after adaptation (all of them need custom code; none is resolved by config alone); 0 persist at the designated adapted variant.
Executor-loop smoke (`SimulatorExecutor` + `BaseStrategy`, FX-01 default config): ran unpatched, 100 sh, cash 98,898.00, equal to the direct-driver run.

## Where a lesser adaptation persisted (all run, in `results.json` variants)
| Fixture | Variant | Result |
|---|---|---|
| FX-02, FX-14 | default composite rate | fee 2.00 / 2.50 instead of 2.55 / 3.50: minimum applies to the sum of components |
| FX-04/05 | `driver_basic` only | fills 800 @ 19.50 on the zero-volume 03-03 bar (fee 23.40): zero volume is tradable by default |
| FX-04/05 | `driver_eligibility` only | fills 800 @ 20.00 on 03-04: no participation cap without `volume_threshold` |
| FX-06 | `driver_basic`+`volume_threshold` | sells 500 @ 16.00 on the locked 03-02 session: lock not detected without `limit_threshold` |
| FX-07 | `lagged_cash` only | cash and pending match; cost basis and realized P&L absent |
| FX-08 | `settle_start('cash')` (documented) | buy_early still fills 03-03; cash 1,955.00: lag is the same step only |
| FX-08 | `lagged_cash` + driver with max_wait=5 | buy_early waits and fills 03-04 (cash 1,955.00): an unfunded zero fill is not an "attempt" unless the driver checks eligibility (`driver_eligibility` matches) |
| FX-09 | `lagged_cash`+`basis_ledger` (no events) | 14 failing checks: no split, receivable, dividend or custody fee |
| FX-14 | `lagged_cash` only | unknown-lag proceeds held back correctly (available 0.00) but fee 2.50 not 3.50 |
| FX-16 | `cost_components` only | **persisted**: buys 90 sh, fee 2.45, cash -0.45. The parent's cash clipping uses the combined rate; fixed only by overriding `_get_buy_amount_by_cash_limit` (+8 LOC) |

## Adaptation registry (LOC measured by `loc()`)
| Name | Kind | LOC | What |
|---|---|---|---|
| `driver_basic` | code | 54 | order driver: wait / carry / expire; attempt = something dealt |
| `driver_eligibility` | code | 54 | order driver with Exchange.check_order + volume>0 eligibility |
| `volume_threshold` | config | 1 | Exchange(volume_threshold=('current', 'cap * $volume')) |
| `limit_threshold` | config | 1 | Exchange(limit_threshold=<PRICE_LIMIT fraction>) |
| `settle_start_cash` | config | 11 | documented Position.settle_start('cash') around every session |
| `lagged_cash` | code | 13 | Position subclass: T+n dated cash queue |
| `cost_components` | code | 12 | Exchange subclass: per-component fees with commission minimum, piastre rounding |
| `cash_clip` | code | 8 | Exchange subclass: buy cash clipping with per-component fees (extends cost_components) |
| `basis_ledger` | code | 18 | Position mixin: average cost, realized P&L, fee totals |
| `event_wrapper` | code | 34 | wrapper applying split / dividend / fee events (receivable -> cash) |
| `rule_gate` | code | 6 | refuse to trade when a required rule is unknown |

Distinct code needed for every row to match: driver 54 + lagged_cash 13 + cost_components 12 + cash_clip 8 + basis_ledger 18 + event_wrapper 34 + rule_gate 6 + 2 config lines = 147 lines,
spanning an Exchange cost override, an Exchange cash-clipping override, a Position sell-path override, a Position mixin and an event wrapper. For comparison the narrow engine
(`replay.py` 252 + `rules.py` 168 + `book.py` 431) is 851 lines and also covers what no fixture here tests.

## Interpretation
- **Default-engine limitations fixable by config**: participation cap, limit lock, zero-volume handling (FX-04..06): `volume_threshold` / `limit_threshold`, 1 line each. These FX rows still classify as `matches after adaptation` because the order loop (wait / carry / expire, 54 LOC) is custom code.
- **Matches after adaptation but only by writing our own accounting**: FX-07/09/10/11/14/16. The Qlib side holds a dated cash queue, average cost, realized P&L, receivables, fee totals and per-component
  costs: the parallel ledger DR-003 warns about. What Qlib still supplies is deal-price lookup, lot rounding, volume clipping and suspension flags.
- **Persisted until a second override** (FX-16): affordability inside `Exchange` has to be replaced as well as the cost.

## Not tested (no claim made)
Decimal-exact money (Qlib values are floats; matches are within 0.004); one-tick limit-lock tolerance and dated PRICE_LIMIT rules (the narrow code has tolerance logic but no fixture exercises it here);
FIXTURE-origin refusal and rule provenance; ledger corrections, idempotent event ids, hash chain and as-known-at views; SETTLEMENT_CONFIRMATION; partial dividend payments; rights issues;
adjusted-price mode (`$factor` with split-adjusted prices; all fixtures use factor 1.0 and raw prices); multi-security netting and executor-loop behaviour of the adapted classes (only the default FX-01 was run through `backtest_loop`).
Participation-monotonicity and commission-monotonicity sweeps of `test_monotonic_in_commission_and_participation` were reduced to FX-13a/b.
Expected values for tests other than FX-16 are transcribed from the tests' hand calculations; the narrow engine's actual output for them is evidenced by the cited test passing, not re-run here.
