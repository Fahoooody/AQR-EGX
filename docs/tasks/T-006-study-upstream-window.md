# T-006 — Study composition: an upstream covariance fitted on a later window than its consumer (T-004 F-4)

Status: READY (opened 2026-10-28 on the owner's instruction; repair queued after T-005, in its own branch/worktree)
Writer: none yet
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-006   Branch: task/T-006   Base: the accepted `task/T-005` tip (so it keeps
the T-004 independent tests and the T-005 EPO repair), recorded here when created
Resources: test-home
Frontend checks: decided when the repair is chosen (only if API/UI payloads change)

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

## Bookkeeping-only paths
This file. Every other change needs a new stamp.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |

## Log (newest first)
- 2026-10-28 lead (Opus 5.5): task opened in `task/T-005` as bookkeeping; repair not started.

## Next action
After T-005 is accepted: create `task/T-006` from the accepted `task/T-005` tip and investigate the window timing.
