# T-026 — Independent paper-based verification of the Avellaneda–Stoikov market-making engine (P023)

Status: IN_PROGRESS
Writer: OpenCode / DeepSeek V4.1 Flash Free (`opencode/deepseek-v4.1-flash-free`), since 2026-11-01 16:05 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-026   Branch: task/T-026   Base: b9be0d05ec85732fd96648eda8b201b33392139f
Resources: test-home
Frontend checks: not needed (no frontend change in scope)

## Goal

Independently verify, from the primary paper rather than from the module's own docstring or tests, that
`src/egxlab/quant/marketmaking.py` (`avellaneda-stoikov/1`) implements the finite-horizon Avellaneda–Stoikov
reservation price and optimal quotes, and that its seeded fill simulation uses the declared intensity. Engine code is
read only.

Why this item: the saved paper queue (`outputs\paper_based_engine_verification_20261028\COVERAGE_AND_SOURCE_PINS.csv`)
lists `marketmaking` as `FOLLOW_ON_NOT_DISPATCHED`, with P023 pinned to a local PDF whose SHA-256 matches the register.
No task file, branch, worktree or stamp directory for T-026 existed before this one; T-025 is a documentation audit
that declares `src\` and `tests\` out of scope, so there is no overlap.

## Source under test

| Field | Value |
| --- | --- |
| Paper | Avellaneda, M. & Stoikov, S. (2008), "High-frequency trading in a limit order book", *Quantitative Finance* 8(3), 217–224 |
| DOI | 10.1080/14697680701381228 |
| Local file | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\quant_paper_library_20261028\pdfs\P023.pdf` |
| SHA-256 | `71fa9268339ae82365171caa7416833b3a5d584f05e4f4c087c4ae72d7121a8d` (recomputed 2026-11-01; equals the queue register) |
| Engine identity | `marketmaking.py` VERSION `avellaneda-stoikov/1`, blob at the tested commit recorded below |

## Scope

Editable:
- `tests/unit/test_quant_marketmaking_paper.py` (new; written from P023, not from `test_quant_marketmaking.py`);
- this task file.

Read only: `src/egxlab/quant/marketmaking.py`, `tests/unit/test_quant_marketmaking.py`, `src/egxlab/quant/workbench.py`,
`src/egxlab/quant/costs.py`, P023.

Out of scope: editing engine code (a defect becomes a separate repair task), other engines, integration, push,
production data, dependencies, the collector.

## Acceptance

All checks use the AGENTS.md form from this worktree:
`powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\verify.ps1 -Task T-026 -CommandLine "python -m pytest tests/unit/test_quant_marketmaking_paper.py"`

- [ ] **P023 eq. (3).** The paper's value function is reproduced by an independent Gaussian-quadrature expectation
      (`test_p1_*`). Proves the derivation basis before any closed form is used as an oracle.
- [ ] **P023 eqs. (4)–(8).** Reservation bid/ask prices solved numerically from Definition 1 (root-finding on the
      validated value function), and their average equals the engine's `reservation_price` (`test_p2_*`).
- [ ] **P023 eqs. (18)–(19).** For the engine's quoted distances, the first-order optimality relation with
      `lambda(delta) = A exp(-kappa delta)` holds when solved numerically (`test_p3_*`).
- [ ] **P023 eq. (30) and published anchors.** The time-average of the engine's total spread returns the paper's own
      published average spreads, 1.49 / 1.35 / 3.02 for gamma = 0.1 / 0.01 / 1 (`test_p4_*`).
- [ ] **P023 eq. (25).** The spread is inventory-independent and the two quotes are symmetric about the reservation
      price (`test_p5_*`).
- [ ] **P023 p. 223 limit.** As gamma -> 0 the quotes and spread collapse to the symmetric `1/kappa` / `2/kappa`
      values (`test_p6_*`).
- [ ] **Engine simulation.** On the paper's parameters, every recorded quote satisfies the spread and centring
      identities, and a seeded Poisson-binomial count of symmetric-strategy fills is within 4 standard deviations of
      the declared intensity (`test_p7_*`, `test_p8_*`).
- [ ] **Declared variant.** The exact Poisson fill probability `1 - exp(-lambda dt)` is what the engine uses and is
      measurably different from the paper's first-order `lambda dt` at the paper's parameters (`test_p9_*`).
- [ ] **No silent repair.** `git diff b9be0d0 -- src` is empty; existing `tests/unit/test_quant_marketmaking.py`
      still passes.
- [ ] **Checks are meaningful.** A planted mutation of the quote split and of the spread in an isolated clone is
      killed by the new tests (stamps recorded; mutation not left in the delivery).
- [ ] **Independent review.** Required by AGENTS.md for a consequential numerical claim; a different client/model
      must review the tested commit. This worker's model is not a different model.

## Owner decisions

- 2026-11-01 "Historical EGX backtest-data acquisition is deferred. … Continue auditing and building the lab using
  synthetic/reference datasets. Missing historical EGX data must not block software or mathematical verification." —
  owner brief §2, quoted in T-025.
- 2026-11-01 "Do not perform a wholesale directory reshuffle." and "No production collection, database mutation,
  schedule change, installation, dependency upgrade, push or integration is authorised." — owner brief §11/§4,
  quoted in T-025.

## Bookkeeping-only paths

This file. The test file is a code change and needs its own stamp.

## Checks (stamps only, newest first)

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |

## Observations

| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-11-01 16:00 | Main checkout clean at `b9be0d0` on `claude/egx-quant-lab-build-xrej1s`; no `T-026` task file, branch, worktree or stamp directory existed. T-025 (whole-project audit) declares `src\`, `tests\` and `fixtures\` unchanged and out of scope. | OpenCode | this file |
| 2026-11-01 16:02 | `P023.pdf` SHA-256 equals the queue register (`71fa9268…`). Paper is the 2008 *Quantitative Finance* version, 8 pages. | OpenCode | this file |

## Review

| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |

## Log (newest first)

- 2026-11-01 16:05 OpenCode: worktree and branch created from `b9be0d0`; task opened; source pin re-verified.

## Next action

Write `tests/unit/test_quant_marketmaking_paper.py` from P023 eqs. (3), (4)–(8), (18)–(19), (25), (30), then run it
through `scripts\verify.ps1 -Task T-026`.
