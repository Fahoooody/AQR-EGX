# Non-negotiable rules (condensed from START_HERE.md, owner's handoff v6)

Applies to every module and every development worker.

1. **Manual execution only.** The app never places orders or holds trading credentials.
2. **Point-in-time.** Two clocks: `available_at` (public availability, retrospective research only when
   source-certified) and `recorded_at` (when this system first held it; the only clock for decisions the
   system actually issued). Later revisions / late-discovered data must not change an earlier feature,
   forecast or report. Revisions are new versions, never overwrites.
3. **Identity** resolves through dated `SecurityVersion` + Arabic/English aliases, never today's ticker list.
   Renamed/delisted securities keep their history. Ambiguous identity/time/unit → quarantine.
4. **Fixtures/demo** are labelled `Origin.FIXTURE`/`DEMO` and never mixed into real evidence. Real mode has
   no synthetic fallback.
5. **Execution:** signals use info up to session t close; fills only at a later eligible session.
   Model suspension/no-trade, stale/missing bars, partial fills, volume participation, price/lot/tick,
   costs, available (settled) cash, settlement. Daily OHLCV cannot prove intraday fills.
   Dividends: entitlement, receivable and payment cash are separate. Splits/bonus/rights applied consistently.
6. **Unknown rules block.** No invented Egyptian fee, tax, tick or settlement numbers. Rules come from
   `MarketRuleVersion` with primary-source evidence; FIXTURE rules are allowed only in demo/tests and are
   labelled. Missing rule → affected claim/proposal is blocked with a reason.
7. **No shorting, leverage or derivatives.**
8. **Forecasts:** record issue time, info cutoff, anchor, target, horizon, model id/config, evidence status.
   Separate price vs total return; forecast evaluation vs next-eligible-fill trading evaluation.
   q05/q95 = central 90% *predictive* interval; never invent unsupported quantiles. Abstain when unsupported.
9. **Research:** chronological splits across the panel; preprocessing/tuning/calibration inside training;
   purge overlapping label intervals, embargo, label maturity; log every variant and failure; holdout access
   is recorded and consumes independence; dependence-aware (synchronized block) resampling; multiple-search
   diagnostics (DSR etc.) with credible trial counts. Simulated frequencies ≠ real probabilities.
10. **Numbers belong to software.** Reports reproduce stored records exactly; AI prose cannot alter numbers.
    No forced Buy/Sell when coverage is missing.
11. **Audit:** append-only, corrections link to prior events, idempotent event/run IDs, coherent backups.
    Candidate/research code: no secrets, no canonical write access, no network. Arbitrary generated-code
    execution stays disabled; prefer a declarative factor interface.
12. Use `Decimal` for money/quantities in canonical records. Timezone-aware datetimes (Africa/Cairo sessions).

Tests: hand-calculated expectations for financial rules; do not substitute many shallow tests for invariants.
Mark required shared checks with `@pytest.mark.invariant`.

Agents never run `egxlab staging ca-notice verify-transcript` or `revoke-verification`: transcript verification is the owner's interactive attestation (DR-013A).
