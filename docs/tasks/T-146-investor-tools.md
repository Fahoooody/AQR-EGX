# T-146 — Phase 4: investor tools (statutory fee simulator, valuation lab v2, any-pair lab, nine checks)

Status: DONE (backend, on task/T-146; UI in T-149; not integrated, not pushed)
Writer: Claude Code / claude-opus-5-5 (lead), since 2026-12-02 Cairo
Worktree: C:/Users/mofah/Desktop/AQR-EGX-wt/T-146
Branch: task/T-146 (task/T-144 merged in, 2b6e9a6)
Base: task/T-143 6c8a6bb
Resources: test-home; shared interpreter (statsmodels, scipy).

## Goal (owner prompt v2, 2026-12-02, Phase 4)

Investor tools that match and go beyond esthmr.com's tools page: statutory + broker fee simulator (lump sum, DCA,
active cycling, portfolio drag), intrinsic valuation lab (DCF, DDM, bank residual income / justified P/B, sector
scatter, sensitivity grids), any-pair cointegration/Kalman lab, company record with nine checks and anomaly flags.
Nothing copies esthmr.com code, text or branding; definitions are public (Piotroski 2000, Engle-Granger, Johansen).

## What was built (worker B11, Sonnet, b856dc7; lead e3d8239)

- `config/egx_statutory_fees.json`, `execution/fee_simulator.py`, engine `quant/fee_simulator.py`: EGX 0.01% (cap
  5,000), MCDR 0.01% (cap 5,000), FRA 0.005% (min 1, max 250), Risk Insurance 0.005% (cap 5,000), Stamp Duty 0.025%
  T0 / 0.05% T1+ — status OWNER_SUPPLIED (owner prompt), not verified tariffs. Brokers Telda, Thndr, Beltone, EFG
  Hermes ONE, CI Capital, Bank Broker: commission UNKNOWN (refused unless the caller supplies one) except Thndr Trader
  EGP 245 / 30 days. Ledger fee model `owner-flat-egp2` unchanged (`ledger_fee_model_changed: False`).
- `quant/valuation.py` → `valuation-scenarios/2`: residual income, justified P/B, shared sensitivity grid,
  `fill_from_lakehouse`, `sector_scatter`; DCF/DDM/relative unchanged.
- `quant/pair_lab.py`: any two ISINs; Engle-Granger, Johansen, Kalman hedge ratio, half-life, ±2σ z-spread, valuation
  ratio and fundamentals scorecard (UNKNOWN when missing); tiers A/B/C only.
- `research/nine_checks.py`: Piotroski F-score with a bank variant; UNKNOWN signals counted, not zeroed; unusual-volume
  and filing-cadence flags (PIT).
- `lakehouse/pit.py`: PIT readers; maps the T-144 statement table (FY facts, consolidated first, EGP = value ×
  unit_multiplier, identity-failed facts excluded) — lead e3d8239.

## Checks

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-12-02 04:48 | PASS | `2b6e9a60` + PIT mapping (committed e3d8239) | valuation_v2, nine_checks, pair_lab, fee_simulator, lakehouse_core, statements, shariah, quant_composition_independent | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-146/runs/20261202T044805420Z_bec751_2b6e9a60/stamp.json>) |
| 2026-12-02 04:43 | PASS | `6c8a6bbc` + B11 files (committed b856dc7) | 4 new test files + factors_valuation, composition_independent, quant_core, api_quant (1,070 passed) | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-146/runs/20261202T044355939Z_854e39_6c8a6bbc/stamp.json>) |

## Limitations

- Broker commissions other than Thndr's plan are unknown: the simulator refuses rather than guesses.
- Simplifications recorded by B11: flat 21-session month in DCA, every DCA leg pays T1 stamp duty, Thndr periods =
  ceil(days/30); Piotroski year pairs are 320–410 days apart.
- With one company's statements in the lake (T-144), valuation fill, scatter and nine checks are mostly UNKNOWN on
  real data today.

## Next action

UI surfaces in T-149; owner integration after the T-143..T-150 review.
