# T-006 — Study composition: an upstream covariance fitted on a later window than its consumer (T-004 F-4)

Status: IN_PROGRESS
Writer: Claude Code / Opus 5.5 lead (task files only), since 2026-10-28 02:30 Cairo. Code and tests: a Sonnet implementer
subagent (`egx-implementer`), sole code writer while it works. Reviewer: a separate Sonnet subagent (`egx-code-reviewer`),
read only, author of nothing it reviews.
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-006   Branch: task/T-006   Base: `33ec10d7f2180d4efe37164521b0d4c2219b1af8`
(the integrated T-005 tip; it contains the T-004 independent tests and the T-005 EPO repair)
Resources: test-home
Frontend checks: not needed unless the implementer changes an API payload or `web/` (none planned; new summary fields
are rendered generically, T-005 `INVENTORY.md` §3–4)

## Investigation and decided repair
See `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-006\INVESTIGATION.md` (lead, 2026-10-28). In short:

- Only `covariance -> epo` composes today.
- The producer's estimation rows lie inside the consumer's training rows only if `int(N*tf_cov) <= int(N*tf_epo)` on
  the same panel. Otherwise the covariance includes the consumer's test rows.
- Nothing carries the producer's window today.

The repair has three parts:
1. Provenance travels with every upstream port from `run_study`: the producer's experiment id, engine, version, panel
   digest and estimation window.
2. `covariance` states its estimation window (first and last session, row count) in its summary (VERSION bump).
3. `epo` refuses (REFUSED) an upstream covariance unless that provenance proves the same panel and an estimation end at
   or before epo's own last training session. A run with no provenance is also refused. Accepted compositions record
   the provenance and `upstream_window_verified: true` (VERSION bump).

The computation itself must change: a warning or a label alone is not a repair (owner).

## Finding (T-004 F-4, Medium; `outputs\tasks\T-004\ASSESSMENT.md` §4, test `test_L3_*` in
`tests/unit/test_quant_epo_independent.py`)
In a study, the `covariance` member publishes `covariance_cleaned` estimated on ITS OWN first `train_fraction` of the
panel (`covariance.py` `run`, L339-417). The `epo` member consumes it (`epo.py` `_upstream_covariance`, `run` L469-470)
and evaluates out of sample on ITS OWN later split. With covariance `train_fraction` 0.9 (449 rows) and epo 0.6 (299
rows), the covariance contains returns from epo's test window, and epo still records SUCCEEDED with `oos_*` figures;
only `upstream_window_unknown: true` flags it. That is future information inside an out-of-sample result.

## Affected paths
- `src/egxlab/quant/study.py` (port wiring, `run_study` L255-300; `resolve_feeds`), the place to enforce timing.
- `src/egxlab/quant/covariance.py` (producer: the port carries no window metadata).
- `src/egxlab/quant/epo.py` (consumer: `_upstream_covariance`, summary `upstream_window_unknown`).
- `src/egxlab/quant/workbench.py` (`run_experiment` upstream digest in the experiment id), API study views if payloads
  change.

## Acceptance restriction (in force now)
Until T-006 is accepted, **any composed-study result in which a member consumed an upstream port (today:
`covariance_cleaned` -> `epo`) is NOT ACCEPTED** as out-of-sample evidence, whatever its status. Stored study records
are not edited (research homes are protected); this restriction is the record. Single-engine EPO runs
(`covariance_source: "own"`) are not affected by F-4.

## Acceptance (draft; finalised by the writer after the investigation)
- [ ] Investigation recorded: exactly which rows each producer and consumer use, on which panel, and whether any
      other port pair has the same timing defect.
- [ ] Regression that fails on the pre-repair code: the L3 configuration no longer yields `oos_*` computed with a
      covariance that saw the consumer's test rows.
- [ ] Future-data perturbation check: changing panel rows after the consumer's training window leaves the consumer's
      weights and in-sample figures unchanged when composed through the study.
- [ ] Legitimate composition (same panel, producer window inside the consumer's training window) still works, and the
      component/window provenance (producer experiment id, panel digest, training rows) is recorded in the consumer's
      summary.
- [ ] verify.ps1 selection PASS; independent review; blocking/high findings resolved.

## Owner decisions
- 2026-10-28 (owner, overnight instruction): "Also open a separate task for T-004 F-4 concerning study.py's
  later-window covariance. Record the affected paths and acceptance restriction, and mark any affected composed-study
  results as not accepted pending resolution. Do not repair study.py inside T-005." Later the same message: "Repair
  the study.py covariance-window finding … Investigate the actual information-timing defect before choosing the
  repair … Do not merely suppress a warning or relabel a result if the computation uses future information."

## Scope
Editable:
- `src/egxlab/quant/study.py`, `src/egxlab/quant/covariance.py` and `src/egxlab/quant/epo.py` (the upstream check
  only);
- `src/egxlab/quant/workbench.py` (only if provenance must pass through `run_experiment`);
- tests: a new `tests/unit/test_quant_study_t006.py`; in `test_quant_epo.py`, `test_quant_epo_independent.py`,
  `test_quant_covariance.py` and `test_quant_study.py`, only where the old leaking or provenance-free behaviour is
  pinned, each edit logged with its reason.
Read only: every other engine, API, `web/`.

Selection command (Acceptance):
`powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\verify.ps1 -Task T-006 -CommandLine "python -m pytest tests/unit/test_quant_study_t006.py tests/unit/test_quant_study.py tests/unit/test_quant_epo.py tests/unit/test_quant_epo_independent.py tests/unit/test_quant_epo_t005.py tests/unit/test_quant_covariance.py tests/unit/test_quant_frontier.py tests/unit/test_api_quant.py -rxX"`

## Bookkeeping-only paths
This file and `docs/tasks/T-005-epo-repair.md` (integration log only). Every other change needs a new stamp.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |

## Log (newest first)
- 2026-10-28 02:30 lead: worktree created from the integrated `33ec10d`; investigation recorded; repair design fixed.
- 2026-10-28 lead (Opus 5.5): task opened in `task/T-005` as bookkeeping; repair not started.

## Next action
The Sonnet implementer writes the regression and perturbation tests (RED stamp first), then implements the repair.
