# T-147 — Phase 5: modern portfolio optimisation (skfolio + Riskfolio-Lib), CPCV/PBO, two-tier simulator

Status: DONE (on task/T-147; not integrated, not pushed)
Writer: Claude Code / claude-opus-5-5 (lead), since 2026-12-02 Cairo
Worktree: C:/Users/mofah/Desktop/AQR-EGX-wt/T-147 (side branch task/T-147b merged, 498ae71)
Branch: task/T-147
Base: task/T-145b 61a1d46 (econometrics library)
Resources: test-home; research venv for skfolio/Riskfolio/vectorbt tests (-Python); shared interpreter for replay.

## Goal (owner prompt v2, 2026-12-02, Phase 5)

Replace PyPortfolioOpt and the approximate HRP with skfolio + Riskfolio-Lib (exact HRP, HERC, NCO, Marchenko-Pastur
denoising, Mean-CVaR/CDaR, turnover-constrained max-Sharpe on the CBE rf, CPCV + PBO); two-tier simulation (vectorbt
surfaces; event-driven OMS with EGX limits, T+2, participation).

## Decision recorded (lead)

The app runs on the shared interpreter where skfolio/Riskfolio are not installed, and AGENTS.md forbids installing
there without the owner. So the new optimisers live in `quant/portfolio_lab.py` (research venv) and
`quant/frontier.py` is unchanged except one docstring line pointing to the exact HRP. Switching the app's own
optimiser needs the owner to approve installing the `research2` extra (declared in pyproject.toml) into the shared
interpreter. `nautilus_trader` was not installed: the existing event-driven `execution/replay.py` already enforced
limit locks, participation, T+2 and lots; it was extended instead (owner allowed "or equivalent").

## What was built

- B12 (Sonnet, cafbea4): `quant/portfolio_lab.py` (hrp, herc, nco, min_variance, max_sharpe with per-period rf,
  min_cvar, min_cdar via Riskfolio, L1 turnover via an explicit `norm1` constraint because skfolio's `max_turnover` is
  per-asset), covariance sample/Ledoit-Wolf/OAS/denoised; `research/cpcv.py` (CombinatorialPurgedCV paths, CPCV
  evaluation, PBO and DSR reusing `research/stats.py`). skfolio HRP = Riskfolio HRP (single linkage) within 1e-6.
- B13 (Sonnet, 24a5156; lead 4a74f86): `execution/egx_rules.py` (`egx-exec-rules/1`, OWNER_SUPPLIED, ±10% limit with
  per-security overrides, T+2, tick 0.001 EGP flagged TICK_ASSUMED, 10% participation, lot 1), tick rounding and
  queue notes in `execution/replay.py`; `research/stability_surface.py` (vectorbt grid + plateau score). Research venv
  pins plotly 6.9.0 for vectorbt 1.0.

## Checks

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-12-02 04:54 | PASS | `498ae71b` (research venv) | test_portfolio_lab, test_cpcv, test_egx_exec_rules_and_surface, test_asset_pricing | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-147/runs/20261202T045400606Z_5ee376_498ae71b/stamp.json>) |
| 2026-12-02 04:53 | PASS | `61a1d46c` + B12 files (shared interpreter) | test_quant_epo_independent + new files (skipped there) | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-147/runs/20261202T045312858Z_f17e6d_61a1d46c/stamp.json>) |
| 2026-12-02 04:46 | PASS | `61a1d46c` + B13 files | invariants execution replay, replay resume, research runner, quant execution, execution scenarios | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-147/runs/20261202T044611563Z_72e8b5_61a1d46c/stamp.json>) |

## Limitations

- The existing limit lock blocks both sides when the bar is locked at a limit (stricter than "buy at upper / sell at
  lower"); kept, since relaxing it would loosen a financial guard.
- Tick table and limit bands are owner-supplied assumptions, not verified EGX rules.

## Next action

Apply the portfolio lab and CPCV to the T-145 factor portfolios in T-148/T-150; owner decision on the shared
interpreter.
