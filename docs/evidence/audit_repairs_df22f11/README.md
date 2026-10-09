# Repairs of the independent audit of `df22f11` (2026-10-09): evidence

The audit (`independent_audit_df22f11_20261009/AUDIT.md`, outside the repository, read only) found seven code defects (F1-F7)
and one specification gap (F8). Each was reproduced on the current code, repaired with failing-before/passing-after
regressions, and checked by reversal. Synthetic FIXTURE/DEMO/REAL-labelled records in isolated stores only; no real record,
approval, portfolio, holding, ledger, collector or scheduler was touched. Software evidence, not investment validation.

## Dispositions

| Finding | Before (`df22f11`) | After (working tree) | Repair |
|---|---|---|---|
| F1 P1: unchanged quote bytes across captures block every import | `StagedSeriesConflict` (same quote id, different `fetched_at`/provenance); the real collector state could not be staged | 2 series staged; the later one carries `REPEATED_RAW_PAGE`; re-import adds nothing | `quote-derivation/1` (`staging/collection.py`): a quote series binds its capture, page fetch time, raw sha256, provenance/row/calendar/quality hashes and `repeats_capture`. Selection is keyed per capture (`staging/core.py` `raw_key`), so re-import adds no selection row and no capture supersedes another. History ids are unchanged (72/72 real ids identical); legacy quote series are never rewritten |
| F2 P1: pre-freeze issuance relabelled prospective by storing it later | PROSPECTIVE; malformed times also PROSPECTIVE | NOT_PROSPECTIVE (`ISSUED_BEFORE_FREEZE`); malformed times and flags WITHHELD (`INVALID_*`); `STORED_BEFORE_ISSUED` withholds | `research/prospective.py`: issuance is checked against the freeze independently of storage; order freeze < issue <= storage < outcome and issue < outcome, with equality cases tested. After the review: an unestablished target session (`outcome_session_verified` None, the default) withholds (`CALENDAR_UNKNOWN`), as False already did |
| F3 P1: a correction erases a declared model exposure | EXPOSED -> ESTABLISHED | EXPOSED -> EXPOSED (`MODEL_TRAINING_COVERS_WINDOW`, `MODEL_FACTS_CONFLICT`) | `research/provenance.py`: per provider/model the latest statement decides status, roles accumulate, and a documented boundary covering the window in any version stays exposure-bearing; a later documented boundary may still resolve an earlier UNKNOWN |
| F4 P2: inverted exposure dates accepted and ignored | ESTABLISHED | `record()` raises `ValueError`; a legacy stored inverted interval assesses UNKNOWN (`EXPOSURE_INTERVAL_INVALID`); draft subject/origin/version mismatch, an unsupported stored version and an inverted evaluation window assess UNKNOWN | `research/provenance.py` |
| F5 P1: selection provenance is a label, not a promotion boundary | a REAL packet without provenance APPROVED | REFUSED (`CONFIRMATION_NOT_ESTABLISHED`); status RESEARCH_CANDIDATE | `confirmation/1` (`strategy_binding.confirmation_decision`): the hypothesis's selection provenance over the trial's research window and, for each REAL campaign whose loop proposed it, the campaign's own statement over that window, its data access and model knowledge, and whether the hypothesis statement agrees that a loop proposed it (a campaign can only lower the decision). A REAL selection becomes PROMOTION_CANDIDATE only when ESTABLISHED (FIXTURE/DEMO: NOT_APPLICABLE). Approval re-derives it and refuses UNBOUND/MISMATCH/NOT_ESTABLISHED. `workflow.repromote` re-runs every approval check after the owner records provenance and appends a status, only for a RESEARCH_CANDIDATE whose packet's selection is still the family's latest trial. Cases: positive standalone (owner idea, coding-assistant-only help) and positive campaign-proposed, missing, exposed, mismatched subject/window, contradicting statement, campaign without a statement, campaign exposure, unresolved campaign, campaign data access, campaign model knowledge, re-promotion and its refusals |
| F6 P1: half-cost replay satisfies the "2x cost" gate | runner at 0.5x wrote `net_mean_2x_cost` and passed; packet APPROVED | runner at 0.5x records `net_mean_cost_stress` and `cost_stress_multiplier` 0.5 and no `net_mean_2x_cost` (gate fails "stress multiplier 0.5, not 2.0"); packet REFUSED (`COST_STRESS_POLICY_MISMATCH`) | `runner.py`, `registry.py` (`COST_STRESS_REQUIRED = 2.0`), `strategy_binding.verify_for_approval`: stored config, measured multiplier and policy must all be 2.0 with a finite metric. `owner-flat-egp2` unchanged |
| F7 P2: a selection names a candidate absent from its variant trials | APPROVED (top_k 87, never run) | REFUSED (`SUPPORTING_TRIAL_MISMATCH`); errored or unrecorded supporting trials refused | the runner records the selection's exact `variant_trial_ids`; binding and approval compare each (index, parameters, formula, execution assumptions, hypothesis/family/origin, data/code, research window, order; SUCCEEDED when picked) |
| F8 P2: DR-009 corporate-action boundaries | specification gap | specification only (no engine) | DR-009 section 4a: the at-risk set (held or ordered), pre-open order (cancel, apply, replace, then fills), replacement = new executed order ID (EGP 2 each), lifetime kept, unsupported adjustments refused; hand-checked Examples D (flat book acquires a split name mid-interval) and E (split with a partial remainder) |

## Files

- `before_after.json`: the audit's own 8 regression tests (8 failed at `df22f11`, 8 passed after), its reproductions and its
  actual-runner 0.5x experiment, each run on a `git archive` of `df22f11` and on the working tree from unchanged copies
  (sha256-verified) in an isolated scratch folder. The audit folder was byte-identical before and after (1,958 files).
- `replay_audit_reproductions.py`: the wrapper that records each reproduction's outcome, including an exception
  (`reproduce.main()` stops at the first one; the repaired tree rejects the inverted interval with `ValueError`).
- `reversal_checks.py`, `reversal_results.json`: each repaired guard undone in an isolated copy; its named regression must
  fail, and pass again when restored. Run 1 caught 26 of 28: the gate's own multiplier check and the binding's supporting-trial
  check were each backed by a second guard, so no test exercised them alone. Two assertions were added (run 2: 28 of 28).
  After the review fixes, 7 more guards were added; the final run caught 35 of 35.

## Independent review (read-only, requested as Opus; harness-reported usage 257,705 tokens, 48 tool uses, about 16 minutes)

The reviewer re-ran the audit's 8 tests on both trees, re-checked every DR-009 number and recomputed the v10 data claims.
- **Confirmed:** F1-F4 and F6-F7 as repaired; F5 partly; the DR-009 arithmetic; the data claims (and that the 888 -> 1,111
  home total of SESSION_LABEL_UNVERIFIED includes the 222 pilot quotes; 666 -> 889 is the collector subset).
- **Repaired, each with a failing-before regression and a reversal check:**
  - H1 HIGH: `repromote` ignored the current status and later trials, so a REJECTED or RETIRED hypothesis, or a packet
    whose search accounting a later family trial had outdated, could be promoted and approved again;
  - M1 MEDIUM: for a campaign-proposed hypothesis only the campaign's model knowledge was consulted (a provider-"none"
    loop plus an owner-sourced statement gave ESTABLISHED while the campaign itself was CANNOT_ESTABLISH);
  - INFO: `outcome_session_verified=None` did not withhold (it predates this milestone; now `CALENDAR_UNKNOWN`);
  - M2 MEDIUM (specification): the replacement order's lifetime contradicted DR-009 section 5; the DR-009 LOW ambiguities
    (factor, cash dividends, non-session ex-dates, simultaneous actions, sizing price, order forms, reason text, Example E's
    target, stress figures) are resolved in the text;
  - L3 LOW: the inverted-interval message no longer says a correction can fix it (exposures only accumulate).
- **Documented, not changed (LOW, fail closed or no effect on a freshly built home):** a home built before
  `quote-derivation/1` and re-imported keeps its legacy quote series current beside the re-derived ones (L1: build a fresh
  home, as v10 was); a later quote's id depends on which earlier captures are present at import, so a temporarily missing
  folder adds series and selection rows when it returns (L2, append-only, final state correct); `cost_stress: "2.0"` as a
  string is refused (L4); a PROMOTION_CANDIDATE status does not itself prove approval would pass (approval still checks);
  the confirmation window is the research period, not the holdout; every bound packet and approval made before this
  milestone is now refused (no confirmation decision bound).

## Data evidence of the same milestone

- `../collector_run_2026-10-08.json`: the collector's 8 Oct run inspected offline (no retry).
- `../session_evidence_2026-10-08.json`: snapshot `_46` (7 Oct) against `_70` (8 Oct).
- `../research_home_v10_vs_v9.json`, `../collection_e2e_2026-10-08_evening_v10.json`: research home v10 and its comparison
  with v9 at the same `now`.
