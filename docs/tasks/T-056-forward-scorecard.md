# T-056 — Forward scorecard: frozen dated selections and as-of outcome evaluation (synthetic slice)

Status: DONE (integrated locally 2026-11-09 at 3288ff7 on the owner's "Yes, integrate both"; detached acceptance PASS; not pushed)
Writer: Claude Code / Opus 5.5, since 2026-11-09 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-056   Branch: task/T-056   Base: 869e88e035517d29470a70f764ab0ee31bba93cc
Resources: test-home
Frontend checks: not needed (library module and tests only; no web/ or API change in this slice)

## Goal
The smallest useful forward-scorecard workflow: freeze a dated selection with its inputs, model, settings, baseline and
cost assumption as an append-only record, then evaluate it as of a given time, keeping pending, matured and abstained
entries apart, excluding data recorded after the evaluation time, and attaching the `forward-evidence/1` eligibility of
each matured entry. Software verification, historical evaluation and live forward performance are reported separately.

## Scope
Editable:
- docs/tasks/T-056-forward-scorecard.md (this file)
- src/egxlab/research/scorecard.py (new)
- tests/unit/test_research_scorecard.py (new)
Read only: everything else, including research/prospective.py (reused, not changed), contracts.py, db/store.py,
marketdata.py, staging/core.py, docs/evidence/, the main checkout, its data\ and the collector output.
Out of scope: API/UI exposure; scheduled issuance or live collection; real inputs; Engine Settings cost profiles (T-057
will supply them; this slice records a caller-supplied, labelled cost assumption and an optional profile reference);
short positions (WORKER_RULES rule 7 is unamended; directions here are LONG / FLAT / ABSTAIN only).

## Acceptance
- [x] A frozen selection records frozen_at, model id + config hash, engine version, baseline, cost assumption (value,
  unit, basis label, optional profile id/version), anchor session, horizon, per-security direction or abstention with
  reason, and the anchor bar version + recorded_at each input was held at; origin FIXTURE/DEMO/REAL kept.
- [x] A different second selection for the same slot raises IdempotencyConflict; a correction is an explicit new revision
  that names the prior one and a reason, keeps the prior record unchanged, and is itself judged from its own freeze time.
- [x] Evaluation as of T uses only bars recorded at or before T (later revisions and late arrivals excluded); replay at
  the same T after new data arrives gives an identical result.
- [x] Entry at the close of the first eligible session after the anchor and after the Cairo issue date
  (`fill_session_allowed`); exit `horizon` sessions after entry; missing bars → PENDING or UNAVAILABLE, never zero.
- [x] Pending, matured and abstained are counted separately; abstentions are never scored as zero returns.
- [x] Net return = gross − round-trip cost assumption, Decimal; baseline scored on the same matured slots.
- [x] Each matured entry carries `forward-evidence/1` status; the report labels FIXTURE/DEMO as software verification
  only and never as forward performance.
- [x] Proved by: verify.ps1 -Task T-056 -CommandLine "python -m pytest tests/unit/test_research_scorecard.py
  tests/invariants/test_forward_evidence_contract.py"

## Owner decisions
- 2026-11-09 "Start the forward scorecard early. Reuse AQR's forecast, experiment and evidence contracts. Deliver the
  smallest useful workflow that freezes a dated selection with its inputs, model, settings, baseline and cost
  assumptions. Separate pending outcomes from matured outcomes. Test replay, later-data exclusion, abstentions and
  protection against quietly rewriting a prior selection. Report software verification, historical evaluation and live
  forward performance separately. If admitted inputs or actual competition rules are missing, complete the synthetic
  slice and record what unlocks the first real forward run." — owner campaign brief, Claude Code session 2026-11-09
- 2026-11-07 founder direction (vault, Owner Decisions and Memory Policy): competition permits shorting; editable cost
  profiles; save engine version and effective settings with each result. Not applied to shorting here: repo rule 7
  unamended.
- 2026-11-09 "Yes, integrate both" — owner, Claude Code session, answering "Shall I integrate T-055 and T-056
  locally as the named integrator?" (names Claude Code / Opus 5.5 integrator; local integration only, no push)
- ID verification 2026-11-09: no docs/tasks/T-056-* on any local branch, no branch or worktree T-056, no
  outputs\tasks\T-056, no T-056 mention in the vault (writer's check).

## Bookkeeping-only paths
This file. Every other change needs a new stamp.

## Checks (stamps only, newest first)
All stamps: shared interpreter, test-home resources, under
C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-056\runs\<stamp>\stamp.json. Counts are from each run's junit.xml.
The FINAL row binds clean HEAD f43942b (0 changed paths, no protected-state, external or evidence warnings). It runs
the acceptance selection plus all of tests/invariants and the quant registry tests, for a broader regression check.

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-09 13:40 | PASS POST-INTEGRATION (650 tests: 647 passed, 3 skipped) | DETACHED merge 3288ff79, 0 changed paths (contains T-055 merge ff8b1df) | verify.ps1 -Task T-056 -ExpectBranch DETACHED -CommandLine "python -m pytest tests/unit/test_research_scorecard.py tests/invariants tests/unit/test_quant_core.py -q" (worktree T-056-check) | runs/20261109T134019975Z_7c5106_3288ff79 |
| 2026-11-09 13:27 | PASS FINAL (650 tests, 647 passed, 3 skipped, 0 failed) | CLEAN HEAD f43942ba | verify.ps1 -Task T-056 -CommandLine "python -m pytest tests/unit/test_research_scorecard.py tests/invariants tests/unit/test_quant_core.py -q" | runs/20261109T132740172Z_21f72b_f43942ba |
| 2026-11-09 13:27 | PASS (29 passed) | HEAD 3f4f5d1 + re-review fixes (committed as f43942b) | verify.ps1 -Task T-056 -CommandLine "python -m pytest tests/unit/test_research_scorecard.py -q" | runs/20261109T132712369Z_265fd3_3f4f5d1a |
| 2026-11-09 13:21 | PASS (634 tests, 631 passed, 3 skipped) | CLEAN HEAD 3f4f5d1a | verify.ps1 -Task T-056 -CommandLine "python -m pytest tests/unit/test_research_scorecard.py tests/invariants -q" | runs/20261109T132103892Z_1c2e62_3f4f5d1a |
| 2026-11-09 13:20 | PASS (27 passed) | HEAD 705fe04 + review fixes (committed as 3f4f5d1) | verify.ps1 -Task T-056 -CommandLine "python -m pytest tests/unit/test_research_scorecard.py -q" | runs/20261109T132032002Z_92017b_705fe041 |
| 2026-11-09 13:11 | PASS (625 tests, 622 passed, 3 skipped) | CLEAN HEAD 705fe041 | verify.ps1 -Task T-056 -CommandLine "python -m pytest tests/unit/test_research_scorecard.py tests/invariants -q" | runs/20261109T131145363Z_05ded8_705fe041 |
| 2026-11-09 13:11 | PASS (53 passed) | HEAD f5e3b2b + implementation (committed as 705fe04) | verify.ps1 -Task T-056 -CommandLine "python -m pytest tests/unit/test_research_scorecard.py tests/invariants/test_forward_evidence_contract.py -q" | runs/20261109T131110844Z_7fe2e3_f5e3b2b4 |
| 2026-11-09 13:10 | FAIL (1 of 53: a test assumption treated a FLAT entry as unscoreable; FLAT is cash and matures at 0. The test was corrected; the engine was unchanged) | HEAD f5e3b2b + implementation | same as 13:11 | runs/20261109T131046368Z_3cc575_f5e3b2b4 |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-11-09 | `put_bars` quarantines non-positive and missing closes (`marketdata.validate_bar`). The scorecard's non-positive close guard is therefore defensive and cannot be reached through the normal writer, so no test covers it | Claude Code / Opus 5.5 (source reading) | src/egxlab/marketdata.py:54-70 |

## Review
Reviewer: Claude Code subagent, Sonnet 5.5 (claude-sonnet-5-5), read-only by instruction. The client is the same as
the writer's, but the model is different (writer: Opus 5.5). Three rounds were run on exact commits.

| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| 705fe04 | Claude Code / Sonnet 5.5 | REWORK (narrow). MAJOR-1: bar origin and verification ignored, so a REAL selection on FIXTURE bars was labelled forward evidence, and MANUAL fell through. MAJOR-2: UNAVAILABLE entries were ignored, allowing a mean over survivors only. MAJOR-3: no REAL test that a late correction cannot count, and no test for a backdated issue time. MINOR-4: exit close not guarded. MINOR-5: no superseded marker. MINOR-6: slot id not bound to content. MINOR-7: unclear stale-correction error. NIT-8: loose `raises`, no UNAVAILABLE-baseline test | All fixed in 3f4f5d1 with regression tests. MAJOR-3 was closed differently: the fill now starts from max(issued_at, stored_at), so a backdating gains no earlier fill. The test asserts a 14 Oct entry rather than STORED_AFTER_OUTCOME. MINOR-4 is defensive and untested (see Observations) |
| 3f4f5d1 | same | ACCEPT_WITH_MINOR. M1: STALE check broke the idempotent re-freeze of a correction. M2: FLAT ignored exit-bar provenance. Nit: an all-abstained selection gave no reason. Residual: a baseline slot outside the matured set can withhold the result | M1, M2 and the nit fixed in f43942b with tests. Residual kept on purpose (conservative) |
| f43942b (final code) | same | ACCEPT. No new defects | — |

The owner may require a separate cross-client review before integration (precedent: T-055's Codex pass).

## What unlocks the first real forward run
1. A VERIFIED EGX calendar that covers the run. `config/egx_calendar.csv` is not VERIFIED today, so every REAL
   result is FORWARD_WITHHELD (CALENDAR_UNVERIFIED).
2. Admitted REAL, VERIFIED price bars for the selected securities, recorded by this system before issue.
3. A frozen decision process (its `process_frozen_at`) and an owner-approved model or engine to issue selections from.
4. A cost assumption from an Engine Settings profile (T-057, planned) instead of a free-text scenario.
5. The actual competition rules (dates, universe, constraints, scoring). A decision on shorting: WORKER_RULES rule 7
   still forbids it.
6. Elapsed sessions: results only mature after the horizon has passed. Wiring the scorecard into the API, UI or a
   schedule is a separate, authorised step.

## Log (newest first)
- 2026-11-09 Claude Code / Opus 5.5 (integrator): owner said "Yes, integrate both". Merged --no-ff after T-055 as
  3288ff7 (scorecard files identical to f43942b); detached T-056-check acceptance PASS (647 passed, 3 skipped).
- 2026-11-09 Claude Code / Opus 5.5: final code f43942b. FINAL clean stamp 21f72b PASS (647 passed, 3 skipped).
  Review ACCEPT after two fix rounds. Status REVIEW.
- 2026-11-09 Claude Code / Opus 5.5: implementation 705fe04, review fixes 3f4f5d1, re-review fixes f43942b.
- 2026-11-09 Claude Code / Opus 5.5: task created at base 869e88e; worktree task/T-056.

## Next action
Owner decisions only: whether to push the integration branch (D5) and whether worktrees T-056 and T-056-check are
removed. Product follow-ups are separate tasks: API/UI exposure of the scorecard, and a T-057 cost profile to replace
the free-text cost assumption. The first real forward run stays gated by the list above.
