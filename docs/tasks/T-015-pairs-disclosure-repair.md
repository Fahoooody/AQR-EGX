# T-015 — Pairs engine disclosure repair (from T-012)

Status: PROPOSED (prepared 2026-10-28 by the T-012 lead as a file only; not started). Low severity only; no
computation is wrong. Needs the owner's go-ahead, and decision D-c.
Writer: none
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-015   Branch: task/T-015   Base: the integration commit current at start
Resources: test-home
Frontend checks: not needed unless an API payload changes

## Goal
Make `src/egxlab/quant/pairs.py`'s SPEC limitations and docstring state what T-012 measured, without changing any
computation (unless the owner chooses D-c (b)). Evidence: `outputs\tasks\T-012\conformance\CONFORMANCE_RECORDS.md`,
`verification\VERIFIER_LOG.md`, `REVIEW_1.md`; tests at T-012 `46c01ec`.

## Items
| Item | Change |
| --- | --- |
| Ticker order | State that the Engle-Granger test runs in one direction (A on B, A = the earlier ticker) and that the selection can change with column order (24.5 % of passing simulated pairs pass one way only). |
| β ≤ 0 | State the rule that a non-positive hedge ratio is rejected even for a cointegrated pair. |
| Stale pending entry | State that a failed fill retried later fills whatever z is by then. |
| Half-life band vs P044 | State that the band is in half-lives (ln2/θ), not P044's τ = 1/κ, and that P044's 30-session threshold corresponds to a half-life of 20.8. |
| Calendar conversion | State the mean-gap approximation (≈ +2.8 % on the measured case). |
| Paper claims | State that Engle-Granger (P004) conformance is not established (paper not in the library); statsmodels `coint` is used. |

## Owner decision needed
- **D-c (ticker order):** (a) disclose only (recommended now); (b) make the screen symmetric (e.g. test both directions
  and require both, or use a symmetric test such as Johansen) — a method change needing its own version and review.

## Acceptance (draft)
- [ ] A test reads `SPEC.limitations` / the docstring for each item.
- [ ] All T-012 tests and its Acceptance selection pass unchanged; a separate reviewer.

## Next action
Owner: approve or decline T-015; decide D-c.
