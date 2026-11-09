# T-056 — Forward scorecard: frozen dated selections and as-of outcome evaluation (synthetic slice)

Status: IN_PROGRESS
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
- [ ] A frozen selection records frozen_at, model id + config hash, engine version, baseline, cost assumption (value,
  unit, basis label, optional profile id/version), anchor session, horizon, per-security direction or abstention with
  reason, and the anchor bar version + recorded_at each input was held at; origin FIXTURE/DEMO/REAL kept.
- [ ] A different second selection for the same slot raises IdempotencyConflict; a correction is an explicit new revision
  that names the prior one and a reason, keeps the prior record unchanged, and is itself judged from its own freeze time.
- [ ] Evaluation as of T uses only bars recorded at or before T (later revisions and late arrivals excluded); replay at
  the same T after new data arrives gives an identical result.
- [ ] Entry at the close of the first eligible session after the anchor and after the Cairo issue date
  (`fill_session_allowed`); exit `horizon` sessions after entry; missing bars → PENDING or UNAVAILABLE, never zero.
- [ ] Pending, matured and abstained are counted separately; abstentions are never scored as zero returns.
- [ ] Net return = gross − round-trip cost assumption, Decimal; baseline scored on the same matured slots.
- [ ] Each matured entry carries `forward-evidence/1` status; the report labels FIXTURE/DEMO as software verification
  only and never as forward performance.
- [ ] Proved by: verify.ps1 -Task T-056 -CommandLine "python -m pytest tests/unit/test_research_scorecard.py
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
- ID verification 2026-11-09: no docs/tasks/T-056-* on any local branch, no branch or worktree T-056, no
  outputs\tasks\T-056, no T-056 mention in the vault (writer's check).

## Bookkeeping-only paths
This file. Every other change needs a new stamp.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |

## Log (newest first)
- 2026-11-09 Claude Code / Opus 5.5: task created at base 869e88e; worktree task/T-056.

## Next action
Implement src/egxlab/research/scorecard.py and its tests, then run the acceptance command through verify.ps1.
