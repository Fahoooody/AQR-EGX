# T-008 — Independent verification of the frontier engine and the shared out-of-sample accounting (proposed)

Status: PROPOSED (prepared 2026-10-28 by the T-007 lead; not started — see "Why not started")
Writer: none
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-008   Branch: task/T-008   Base: the integration commit current at start
Resources: test-home
Frontend checks: not needed (verification tests only)

## Goal
Verify `src/egxlab/quant/frontier.py` independently, with synthetic data, hand calculations and an external reference.
It is the shared estimator, optimiser and out-of-sample engine that `epo`, `covariance` and `frontier` itself rely on.
The parts in scope:
- `estimate`: annualised mean, sample/LW/OAS covariance, the row guard;
- `optimise`: min variance, target return, max Sharpe with its refusal, target volatility, HRP and the bounds;
- `baselines`;
- `sleeve_report`: risky-sleeve versus total-portfolio arithmetic;
- `oos` / `wealth_paths`: periodic rebalancing, costs after modeled fees, the cash sleeve, gaps;
- `perf`: return, volatility, Sharpe, drawdown conventions.

## Why this one first (evidence)
- T-004 left these unverified: "the out-of-sample engine `frontier.oos` and the costs; the frontier
  `min_variance`/`max_sharpe` comparators" (`outputs\tasks\T-004\ASSESSMENT.md` §5). Every EPO `oos_*` figure depends
  on them.
- Status per the T-007 gap inventory: frontier has no independent review (it is absent from Qoder's P2) and no
  independent test file. In the owner-prioritised backlog it is "Order: 2" (QRP-002), where the sleeve fix was
  delivered, not reviewed (vault `Quant Research Priorities.md` L22).
- Daily bars are enough (Qoder REMAINING_WORK L38), so EGX data availability does not block it.

## Why not started
The overnight instruction allows starting one bounded verification "only if no such task is already active and its
scope follows directly from the agreed lab audit". No recorded agreed lab-audit queue was found: the phrase appears
nowhere, and T-004 records that the owner did not authorise the full lab audit. The owner should confirm the queue
below, or name another engine.

## Proposed queue after T-008 (from the T-007 gap inventory; owner to confirm)
1. **T-008 frontier**, including `oos`, costs and sleeve. It is a shared dependency; QRP order 2.
2. **covariance** (MP cleaning, LW).
   - Its P2 review names no reviewer.
   - Its verdict text disagrees with FINDINGS_AND_FIXES: 2 defects and 6 labelling issues there, against 1 API and 4
     labelling issues in FINDINGS_AND_FIXES.
   - It feeds epo.
3. **factors**: QRP order 1, no review.
4. **pairs**: QRP order 3, no review.
5. **kalman** and **regression**: P2 validator reviews exist, but they have no T-task and no independent test.
6. Event-time and order-book engines (execution, marketmaking, orderbook, hawkes beyond T-002): their data limits
   are recorded in REMAINING_WORK A2.

## Acceptance (draft)
- [ ] Pre-registration of conventions, expected answers and tolerances before tests.
- [ ] An independent test file; external reference: PyPortfolioOpt/cvxpy for the optimisers, hand-computed wealth
      paths for `oos`.
- [ ] A separate reviewer and targeted re-review; a verdict recorded within explicit bounds.

## Next action
The owner confirms the queue, or names another engine. Then a lead creates `task/T-008` from the current integration
commit.
