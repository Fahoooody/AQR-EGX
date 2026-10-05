# Independent review of the latest Claude milestone

**Owner update:** Read `USER_COST_MODEL_OVERRIDE.md` first. The owner has selected a simplified EGP 2 per executed order profile. Completing the actual broker fee schedule is no longer a prerequisite for that selected model. The findings below remain the record of the previous, complete-cost requirement.

Reviewed code: `a66c26a8b50c6ec8cb957094afc673db314053fd`. Evidence commit: `d299f32`.

The GitHub comparison confirms that the latter commit changes documentation and adds the self-check record. The recorded Linux evidence reports 435 tests and 126 invariants. Codex has not rerun that suite, installed the entire application or exercised real Windows Task Scheduler.

The seven requested safeguards now have implementations. An independent, isolated check of the actual contracts and rule-engine module identifies two remaining integration defects. All probe inputs are synthetic and explicitly FIXTURE; no rules or data were admitted for investment use.

## 1. A missing fee component can silently disappear

`RuleBook.costs()` and `ReplayParams` default to requiring rule types, rather than an applicable inventory of fee obligations. If the FRA row is absent entirely, the engine computes the other components and returns `unknown=()` in strict mode. The independent probe reproduced this with a total of 10.75 instead of 11.75. The special reconciliation case requests named components, but the ordinary daily and replay callers do not.

Fix: define a sourced, versioned fee profile identifying mandatory components for the market, broker, plan and instrument. Require it in real mode, and pass its obligation list through sizing, forecasts, replay and reconciliation. Unknown profile or absent mandatory component must block. An exemption must be an evidenced explicit zero, not an absent row. Add a regression that removes FRA entirely and expects strict calculation to fail.

Source code: https://github.com/Fahoooody/AQR-EGX/blob/d299f32/src/egxlab/execution/rules.py

## 2. The daily report loses the owner's broker and plan

`pipeline.py` constructs its indicative round-trip context with `LAB_SCOPE.with_(currency=...)`, discarding configured broker and broker_plan. This calls the rule engine with missing applicability attributes even if the owner configured them. The isolated probe reproduced the resulting `UnknownRule` with a complete synthetic schedule.

Fix: calculate costs with each security's complete `trade_context(..., settings)` and preserve broker, plan, currency and applicable segment. Do not apply a shared generic round-trip estimate across securities with different applicability. Add a positive-path integration check with complete synthetic evidence and an explicitly configured account, proving the cost is known without weakening any gate.

Source code: https://github.com/Fahoooody/AQR-EGX/blob/d299f32/src/egxlab/pipeline.py

## 3. Resolve the published fee example from primary evidence

Both broker pages were successfully fetched on the owner's Windows PC. Their URL, retrieval time, HTTP status and payload hash are in `source_capture_manifest.json`; original pages are retained locally in `source_captures/`. `published_fee_facts.csv` records facts, not admitted rule versions.

The order-fees page supplies the missing FRA minimum and identifies risk insurance as the investor protection fund. Adding FRA reconciles the published single-execution example. IPF and risk_insurance must not become two independent charges in that same schedule; the probe shows that duplicate labels add an extra charge.

Keep a documented alias for this schedule and reject duplicate obligations. Preserve the contradiction between the two articles' brokerage formulas and the stamp-duty effective-date question. Page publication dates do not establish legal effective dates.

Sources: [Thndr order fees](https://support.thndr.app/en/articles/638558-thndr-order-fees), [Trader subscription](https://support.thndr.app/en/articles/657048-thndr-trader-subscription).

## Verification evidence

`isolated_fee_probe.json` records the actual module hashes, input scope and results. A complete synthetic schedule returns 11.75 for one execution and 12.75 for two equal executions of the same order; the fixed brokerage remains charged once. No personal account schedule is asserted.

The full suite and real Windows Task Scheduler remain separate checks. Keep current market captures RESEARCH_ONLY and recommendations at ABSTAIN until their relevant admission conditions pass.

## Focused instruction for Claude

Fix the missing-obligation gate and the dropped report context. Reconcile the public fee example using the saved primary evidence, without duplicating the investor protection charge or inventing effective dates. Run targeted regressions and then the complete verification once. Return the tested commit and evidence. Continue to a controlled Windows/data pilot; keep investment validation separate.
