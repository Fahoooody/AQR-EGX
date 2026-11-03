# T-034 — Independent verification of the order-book simulation engine (`lob-sim/1`)

Status: DONE (verification; two Opus reviews, final director check ACCEPT at `32cbf16`; DEFECT-1..4 open → T-041)
Writer: Claude Code / Sonnet 5.5, since 2026-11-03 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-034   Branch: task/T-034   Base: e111403583cf64c190f76b166b05cd29d1f23d21
Resources: test-home
Frontend checks: not needed (no frontend change in scope)

## Goal
Verify independently, against a reference matcher written for this task (not the engine as its own oracle), that
`src/egxlab/quant/orderbook.py` (`lob-sim/1`, QR-B10) matches orders by price-then-time priority exactly as its docstring
states, conserves lots, refuses what it says it refuses, and that its seeded synthetic generator draws what it declares.

## Source position (frozen before comparing with engine output)
- The engine docstring, SPEC and limitations cite no paper. `QR-B10` occurs only in `orderbook.py`. P025
  (Cont–Stoikov–Talreja 2010) is link-only in `PAPER_REGISTER.csv` (register note: "Does not certify a particular
  exchange matching implementation"); P026 (Cont–Kukanov–Stoikov, order-flow imbalance) is on disk. Neither defines FIFO
  matching, and the engine computes no order-flow imbalance or queueing-model intensities. **Paper conformance: NOT
  APPLICABLE.** The generator is a declared AQR construction (Poisson arrivals, `1 + Poisson(1.5)` tick offsets, 0.25
  crossing probability, fair side); it is verified for what it declares, not against a paper. P026 hash recorded in the
  conformance record for completeness only.

## Frozen specification (from the docstring)
1. Priority: best price first, then smaller arrival `seq`. A crossing limit walks levels while the limit is met, rests the
   remainder; at most `max_levels` (0 = unlimited) distinct levels are touched. Fill price = passive order's price.
2. Market remainder is never rested: counted in `total_cancelled` and separately in `total_unfilled_market_lots`.
3. Expiry inclusive: an order with `expiry <= t` is removed before event `t` is matched, reported EXPIRED, never filled.
4. Refusals (all `ValueError`): duplicate id; event time earlier than last; unknown id cancel; cancel before arrival; cancel of
   a non-resting order; expiry not after arrival; off-tick price (Decimal, `100.005` at 0.01); off-lot or non-positive quantity.
5. Conservation `submitted == filled + cancelled + expired + resting`, `filled` counts both sides; `conservation()` reads the book.
6. Generator: `numpy.random.default_rng(seed)`; arrivals Poisson(`arrival_rate`)/session; limit offset `1 + Poisson(1.5)` ticks
   from the last traded price (session anchor at session start), crossing side with probability 0.25; stated
   `initial_price` must be on the tick grid, a derived one is snapped (half-even) and reported; the stream of session `t`
   uses only closes at sessions `<= t`.

## Scope
Editable: `tests/unit/test_quant_orderbook_independent.py` (new), this file.
Read only: `src/egxlab/quant/orderbook.py`, `tests/unit/test_quant_orderbook.py`, `src/egxlab/quant/workbench.py`.
Out of scope: any `src/` change (a defect gets a strict xfail and a repair task), other engines, push, real data.

## Acceptance
- [x] Randomised differential test against an independent list-based reference matcher: identical fills, resting book,
      cancels, expiries, refusals over declared seeds — proved by:
      `verify.ps1 -Task T-034 -CommandLine "python -m pytest tests/unit/test_quant_orderbook_independent.py -p no:randomly -rfEsxX"`
- [x] Planted mutations (LIFO tie order, worse-price-first, dropped partial remainder, counter-based conservation) are caught.
- [x] Rule checks, refusals, Decimal tick, conservation identity; generator checks with declared bands; registry/labels.
- [x] Existing `tests/unit/test_quant_orderbook.py` and `tests/unit/test_default_suite_isolation.py` PASS on the committed tree.

## Owner decisions
- 2026-11-03 "Local integration of accepted engine work is authorised by this assignment, subject to existing
  repository gates. Pushing is not authorised." — owner assignment (chat), Phase 2.
- 2026-11-03 "Historical EGX data acquisition is deferred … Verify mathematics and software using suitable synthetic
  data, independent examples and permitted reference datasets." — owner assignment (chat).
- 2026-11-01 "Missing historical EGX data must not block software or mathematical verification. Keep real-market and
  investment validation explicitly pending." — owner brief §2 (quoted in T-025).
- 2026-10-28 "yes do that" — approving paper-based independent verification of existing engines (vault
  `Paper-Based Method Verification`).

## Bookkeeping-only paths
This file. Every other change needs a new stamp.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-03 | PASS 25 passed | 32cbf16 | `python -m pytest tests/unit/test_quant_orderbook.py -p no:randomly -rfEsxX` | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-034\runs\20261103T155435597Z_e63f42_32cbf164\stamp.json` |
| 2026-11-03 | PASS 51 passed, 4 xfailed | 32cbf16 | `python -m pytest tests/unit/test_quant_orderbook_independent.py -p no:randomly -rfEsxX` | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-034\runs\20261103T154802287Z_83f290_32cbf164\stamp.json` |
| 2026-11-03 | PASS 22 passed | 57b61e4 | `python -m pytest tests/unit/test_default_suite_isolation.py -p no:randomly -rfEsxX` | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-034\runs\20261103T044356331Z_fc29d5_57b61e40\stamp.json` |
| 2026-11-03 | PASS 25 passed | 57b61e4 | `python -m pytest tests/unit/test_quant_orderbook.py -p no:randomly -rfEsxX` | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-034\runs\20261103T044336069Z_6ffee1_57b61e40\stamp.json` |
| 2026-11-03 | PASS 49 passed, 4 xfailed (DEFECT-1..4) | 57b61e4 | `python -m pytest tests/unit/test_quant_orderbook_independent.py -p no:randomly -rfEsxX` | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-034\runs\20261103T043718024Z_9dd135_57b61e40\stamp.json` |
| 2026-11-03 | PASS 22 passed | 935a141 | `python -m pytest tests/unit/test_default_suite_isolation.py -p no:randomly -rfEsxX` | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-034\runs\\20261103T041858625Z_c09101_935a1412\stamp.json` |
| 2026-11-03 | PASS 25 passed | 935a141 | `python -m pytest tests/unit/test_quant_orderbook.py -p no:randomly -rfEsxX` | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-034\runs\\20261103T041843012Z_aa7125_935a1412\stamp.json` |
| 2026-11-03 | PASS 48 passed, 1 xfailed (DEFECT-1) | 935a141 | `python -m pytest tests/unit/test_quant_orderbook_independent.py -p no:randomly -rfEsxX` | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-034\runs\\20261103T041307903Z_8bb946_935a1412\stamp.json` |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| `935a141` (head `6df43e0`) | Claude Code / Opus 5.5 (`egx-reviewer`, read only; verifier Sonnet 5.5) — `outputs\tasks\T-034\review\REVIEW_1.md` | ACCEPT_WITH_CHANGES: (1) MEDIUM causality row wrong — `_reference_path` picks a security whose closes may start after t (probe P3: events ≤ t 152 → 0); (2) DEFECT-1 confirmed; (3) LOW refused non-resting cancel mutates clock/expiries, mirrored by RefBook; (4)(5) LOW docstring wording, unit-less lot/share keys; (6)(7) INFO alpha count, bins, mutant no-op | Director: (1) DEFECT-2 MEDIUM, (3) DEFECT-3 LOW (a refused event must not change state), (4)(5) DEFECT-4 LOW; applied in `57b61e4` |
| `57b61e4` (head `379b765`) | same reviewer, re-review of changed scope — `review\REVIEW_2.md` | ACCEPT_WITH_CHANGES: each strict xfail XPASSes under its own simulated repair only. A LOW: the DEFECT-3 skip in `differential()` hid a wrongly accepted cancel (two mutants 0/60). B MEDIUM (repair planning): `test_quant_orderbook.py::test_the_run_refuses_and_records_the_events_it_cannot_honour` relies on DEFECT-1's refusals and fails under a correct repair. DEFECT-4 passes cleanly only with a units artifact (renaming keys breaks `test_quant_orderbook.py:303`) | A fixed in `32cbf16`. B: the director authorises T-041 to replace that test with one that triggers genuine refusals; T-041 implements DEFECT-4 as a units artifact |
| `32cbf16` (changed lines `57b61e4..32cbf16`) | Claude Code / Opus 5.5 (T-028 director) | **ACCEPT.** The skip branch and the conservation skip now require a deep copy of the engine to REFUSE each flagged cancel; both planted mutants (`_CancelBeforeExpire`, `_CancelFilledOK`) are caught. Stamps 51 passed / 4 xfailed and 25 passed | DONE as a verification; integrated by the director; repairs → T-041 |

## Log (newest first)
- 2026-11-03 Claude Code / Sonnet 5.5: REVIEW_2 finding A applied (skip asserts refusal; two cancel mutants); stamps at 32cbf16 (isolation stamp at 57b61e4 unchanged: no src change).
- 2026-11-03 Claude Code / Sonnet 5.5: amended after REVIEW_1 (ACCEPT_WITH_CHANGES): DEFECT-2 (MEDIUM causality), DEFECT-3, DEFECT-4 added as strict xfails; RefBook cancel rule now from the docstring; pooled chi-square bins; stamps at 57b61e4.
- 2026-11-03 Claude Code / Sonnet 5.5: verification complete; DEFECT-1 (Low) reproduced as strict xfail, passing pin removed; status REVIEW.
- 2026-11-03 Claude Code / Sonnet 5.5: task file created as pre-registration (spec and acceptance) before any test.

## Next action
None in this task. DEFECT-1..4 are repaired in T-041.
