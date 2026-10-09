# DR-009 continuous portfolio replay and the shared execution definition (2026-10-09): evidence

Software evidence on synthetic FIXTURE and DEMO data in isolated stores. No real record, approval, portfolio, holding,
ledger, collector, scheduler or data home was touched, and nothing was requested live. It is not investment
validation: no strategy is shown to have an edge, and none was approved.

## Files

- `legacy_equivalence.py`, `legacy_equivalence.json`: the committed runner (`git show HEAD:src/egxlab/research/runner.py`,
  loaded as its own module) against the working tree on one DEMO store.
  - 12 `simulate_variant` cases: both knowledge clocks, three parameter sets, cost x1 and x2;
  - one whole `run_hypothesis` without `continuous`: trial stages, statuses, config hashes and metrics.
  - All 13 are identical: the legacy research path is unchanged by the shared definition.
- `reversal_checks.py`, `reversal_results.json`: each guard undone in an isolated copy; the named test must fail and the
  unmutated copy must pass. The guards are the DR-009 rules and the repairs of the independent review.

## Acceptance (tests in `tests/`)

| What | Where |
|---|---|
| Examples A to F of DR-009 section 11, base and stress, with the literal hand-calculated figures | `tests/invariants/test_continuous_replay.py` |
| Causality: future values, a revision after a decision, stress on the frozen schedule, one book equal to the rebuild of its events every session | `test_continuous_replay.py` |
| Causality of selection: later candidate errors (frozen set), revisions after a fold cutoff | `tests/invariants/test_continuous_runner.py` |
| Runner stage: comparable basis, D1, withheld books, supporting trials | `test_continuous_runner.py` |
| Resumable replay: carried orders, clocks, fee attribution, `process_from`, fee-inclusive sizing | `tests/unit/test_replay_resume.py` |
| daily-lane/2 run by run against `run_continuous` (T+2, partial fills, dividend), deployment check, adaptive refusal, legacy refusal control | `tests/invariants/test_continuous_daily_lane.py` |
| Regressions for every repaired review finding | `tests/invariants/test_continuous_review_regressions.py` |

## Independent review (read-only; requested as Opus)

The reviewer's probes and report stay in this session's scratchpad (`review/`) and are not committed.

**Confirmed:**
- Examples A to F, with D, E and F recomputed by hand, base and stress;
- the replay defaults: identical on 400 random cases against the committed replay;
- the evidence binding;
- that nothing here places an order or changes the fee labelling.

**Repaired, each with a regression test and a reversal check:**
- **H1:** daily-lane/2 stopped for good in forward use with T+n settlement. Re-derived fills got a settlement date the
  stored ones lacked, and storing them raised `IdempotencyConflict`.
- **M1:** a corporate action recorded late split or double-booked the paper account.
- **M2:** fractional shares from a bonus were kept.
- **M3:** diagnostics were not stored with the trials.
- **M4:** a split while the held security had no bar was marked at the pre-split close (a phantom +100%/-50%).
- **L1:** undated rights issues and delistings were ignored.
- **L2:** a chained replacement subtracted the elapsed wait twice.
- **L3:** a boundary split lost the interval's limit-lock context.
- **L4:** fills read bar revisions recorded after the next decision.
- **L6:** the cost profile was compared by name only.
- **L7:** approval did not recompute the comparable Sharpe spread.
- **L8:** REJECTED and SUPERSEDED actions acted as boundaries.
- **I2:** an unbound demonstration specification could select daily-lane/2.
- **I3:** catch-up decisions skipped the deployment check.

**Documented, not changed:**
- **L5 (inherited):** decision windows use the evaluation calendar, and universe, rules and actions are selected by
  effective date.
- **I1:** a daily run issued before 23:59:59 Cairo decides on what was recorded by then.

Two mutations listed during development (rejecting remainders inside an interval, and sizing order lifetimes from the
sessions seen so far) became equivalent once the paper account re-derived itself every run. They are recorded as such
in `reversal_checks.py`, not counted.
