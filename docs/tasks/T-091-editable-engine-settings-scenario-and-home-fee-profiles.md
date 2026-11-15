# T-091 — Editable Engine Settings: SCENARIO & `home-*` Fee Profiles in Quant Panel Simulators

Status: DONE
Writer: Antigravity / Gemini 4 Argon + Gemini 4 Hydrogen, 2026-11-15 Cairo
Worktree: `C:\Users\mofah\Desktop\AQR-EGX-wt\T-091`   Branch: `task/T-091`   Base: `1f985cc` (`claude/egx-quant-lab-build-xrej1s`)
Resources: test-home SQLite fixtures (`Store`), unit tests only (zero network, zero live data mutation)
Frontend checks: inspect/update API contract behavior (`FeeProfileRow.usable_in.quant_panel` stays strict boolean + note; existing `web/` engine-settings UI already renders dynamic `usable_in.quant_panel.supported` + note)

## Goal
Close the remaining Editable Engine Settings item so `SCENARIO` fee profiles — both shipped (`scenario-flat-egp3`, `scenario-flat-egp4`, `scenario-pct-1.1`) and owner-saved per-home (`home-*`) versioned profiles — work end-to-end in the Quant Panel simulators and API while preserving:
1. Scalar `CostAssumptions.fee_per_order` refusal (`CostRefused`) for proportional/clamped scenario profiles (existing `tests/unit/test_fee_scenario_profiles.py` guarantee).
2. `CostAssumptions` dataclass field parity with `quant_view.COST_HELP` (`quant_view.py` inspects `dataclasses.fields(CostAssumptions)`).
3. Fail-closed `rule_schedule` refusal in quant simulators (`rulebook`, `egx-broker-schedule`), while `flat_per_order` and `scenario` (`home-*`) profiles resolve deterministically per order notional (plus optional `store` binding for `home-*` profiles and full `cost_identity` provenance in recorded workbench artifacts).
4. `ReadService.fee_profiles()` marks `usable_in["quant_panel"]["supported"] = True` for `scenario` and `home-*` profiles with accurate notes.

## Scope
Editable:
- `docs/tasks/T-091-editable-engine-settings-scenario-and-home-fee-profiles.md` (this file)
- `src/egxlab/quant/costs.py`
- `src/egxlab/quant/montecarlo.py`
- `src/egxlab/quant/study.py`
- `src/egxlab/quant/workbench.py`
- `src/egxlab/api/quant_view.py`
- `src/egxlab/api/service.py`
- `tests/unit/test_api_engine_settings.py`
- `tests/unit/test_quant_scenario_and_home_fee_profiles.py`

Read-only / Untouched:
- `src/egxlab/execution/fees.py`, `src/egxlab/execution/definition.py` (reused directly without changing pinned identities or replay rules)
- `newsdoc/*`, `T-037` (`N-01`), live `data/`

## Acceptance
- [x] `CostAssumptions` supports `with_store(store)`, `from_params(p, store=...)`, `order_fee(notional, side=..., store=...)`, `order_fee_fn(store=...)`, `supports_quant_panel(store=...)`, and `cost_identity(store=...)` WITHOUT adding a dataclass field to `CostAssumptions`, and keeping `fee_per_order` raising `CostRefused` for proportional/clamped `scenario` profiles.
- [x] `montecarlo.wealth_paths` and `pairs.simulate` price both shipped `scenario-*` (e.g. `scenario-pct-1.1`) and owner-saved `home-*` fee profiles via notional-aware order fee callbacks, failing fast for `rule_schedule` profiles.
- [x] `workbench.run_experiment` and `api/quant_view.py` bind `store` into `CostAssumptions.from_params` and persist full `cost_identity` & fee terms when running experiments/studies with `home-*` profiles.
- [x] `ReadService.fee_profiles()` advertises `usable_in["quant_panel"]["supported"] = True` for `scenario` and `home-*` profiles, and both `test_api_engine_settings.py`, `test_fee_scenario_profiles.py`, and `test_quant_scenario_and_home_fee_profiles.py` pass cleanly via `scripts\verify.ps1 -Task T-091`.

## Checks (stamps only, newest first)
All stamps under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-091\runs\<stamp>\stamp.json`.
Independent read-only review (`aaf5696e`, `research`, `pro`) at `3a98831`: `APPROVE` (`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-091\REVIEW_3a98831.md`).

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-15T09:05:10Z | PASS | `3a988319` | `python -m pytest tests/unit/test_quant_core.py tests/unit/test_quant_montecarlo.py tests/unit/test_quant_montecarlo_independent.py tests/unit/test_quant_pairs.py tests/unit/test_quant_pairs_independent.py tests/unit/test_quant_study.py tests/unit/test_api_quant.py` (155 passed) | `20261115T090510656Z_fa60fd_3a988319` |
| 2026-11-15T09:04:13Z | PASS | `3a988319` | `python -m pytest tests/unit/test_quant_scenario_and_home_fee_profiles.py tests/unit/test_api_engine_settings.py tests/unit/test_fee_scenario_profiles.py` (48 passed) | `20261115T090413534Z_f2f48d_3a988319` |
| 2026-11-15T08:58:11Z | PASS | `3a988319` | `python -m pytest tests/unit/test_quant_scenario_and_home_fee_profiles.py tests/unit/test_api_engine_settings.py tests/unit/test_fee_scenario_profiles.py tests/unit/test_home_fee_profiles.py tests/unit/test_api_quant.py tests/unit/test_quant_montecarlo.py tests/unit/test_quant_pairs.py tests/unit/test_quant_core.py tests/unit/test_quant_study.py --tb=short` (158 passed) | `20261115T085811129Z_52adf9_3a988319` |
| 2026-11-15T08:40:06Z | FAIL | `1f985ccc` | `RED baseline before T-091 edits` | `20261115T084006643Z_a80a78_1f985ccc` |
