# T-006 — Study composition: an upstream covariance fitted on a later window than its consumer (T-004 F-4)

Status: ACCEPTED: repaired, independently reviewed (re-review of `d3fd6ff`: ACCEPT, no blocking/high findings). Local
integration under the owner's 2026-10-28 authorisation is recorded in the Log. Not pushed. The acceptance restriction below
still applies to composed-study records stored before `epo/4`.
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
- [x] Investigation recorded: exactly which rows each producer and consumer use, on which panel, and whether any
      other port pair has the same timing defect.
- [x] Regression that fails on the pre-repair code: the L3 configuration no longer yields `oos_*` computed with a
      covariance that saw the consumer's test rows.
- [x] Future-data perturbation check: changing panel rows after the consumer's training window leaves the consumer's
      weights and in-sample figures unchanged when composed through the study.
- [x] Legitimate composition (same panel, producer window inside the consumer's training window) still works, and the
      component/window provenance (producer experiment id, panel digest, training rows) is recorded in the consumer's
      summary.
- [x] verify.ps1 selection PASS; independent review; blocking/high findings resolved.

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
| 2026-10-28 00:39 | **PASS, 159 passed, 2 xfailed (A1/A2), 1 warning; clean** | HEAD `263ee08`, 0 changed paths | eight-file selection (Scope) | `runs\20261028T003927392Z_056aef_263ee083` |
| 2026-10-28 00:37 | PASS, 159 passed, 2 xfailed | 3800fa0 + dirty = 263ee08 content | same | `runs\20261028T003728132Z_94772c_3800fa09` |
| 2026-10-28 00:35 | FAIL, 3 failed | intermediate | same | `runs\20261028T003533318Z_b75183_3800fa09`: a test indexing bug and an API version pin; tests fixed |
| 2026-10-28 00:33 | **RED as intended: FAIL, 10 failed, 0 passed** | 3800fa0 engine + new tests | `python -m pytest tests/unit/test_quant_study_t006.py -rxX` | `runs\20261028T003300294Z_31442a_3800fa09`: epo SUCCEEDED instead of REFUSED; missing provenance/estimation keys; TypeError on the new keyword (e, g). Pre-repair leak measured here: perturbing only rows after epo's training window changed epo weights by max abs 0.2496 |
| 2026-10-28 00:31 | FAIL, 10 failed (invalid perturbation) | same | same | `runs\20261028T003156153Z_5413f7_3800fa09`: the test's perturbation started one row early (touched a training row); test corrected; its 0.2936 figure is void |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| 263ee08 | Claude Code / separate Sonnet subagent (`egx-code-reviewer`), read only; `outputs\tasks\T-006\REVIEW_1.md`, probe `review_probes\probe1.py` | **ACCEPT WITH CHANGES**, no blocking or high findings. Timing rule sufficient: digest-equal panels have unique sorted session dates, so the ISO comparison is exact. The covariance and epo's own estimates use `train` only. The boundary is exact to one row: 0.6 accepted, 0.6014 refused, 0.599 accepted, and a one-row leak moves the covariance by 0.0162. No bypass: missing, non-dict or malformed provenance is REFUSED; old records cannot be reused by id. The perturbation test touches only post-window closes, with an OOS control. REFUSED semantics are right and no test edit weakens anything. **Medium:** provenance not bound to the delivered matrix | Fixed in `d3fd6ff`: `artifact_digest` (existing `_upstream_digest`) in the provenance; epo refuses when it is missing or mismatched (new `test_h`) |
| d3fd6ff | same reviewer, targeted re-review (appended to REVIEW_1.md) | **ACCEPT.** The digest is computed on exactly the object used, before reindexing. Check order: panel digest, artifact digest, window. Probe rerun: boundary unchanged; A's provenance with B is REFUSED, A with A accepted. Residual Low (documented): a hand-built self-consistent provenance still asserts its own window; the digest is at 12 significant digits | Accepted; residuals recorded |

## Log (newest first)
- 2026-10-28 00:50 UTC lead: re-review ACCEPT; T-006 ACCEPTED. Clean stamp on the reviewed commit `d3fd6ff`:
  `runs\20261028T004611636Z_4d451e_d3fd6ff0`, 160 passed, 2 xfailed.
- 2026-10-28 00:40 UTC lead: implementer work (Sonnet `egx-implementer`) committed as `263ee08`.
  - What changed:
    - `covariance` (`mp-cleaning/3`) states `estimation_first_session`/`estimation_last_session`.
    - `run_experiment` gains an optional per-port `upstream_provenance`. It is part of the experiment identity only
      when given, so old ids are unchanged.
    - `study.run_study` builds the provenance from the producer's stored record.
    - `epo` (`epo/4`) refuses an upstream covariance unless the provenance proves the same panel digest and an
      estimation end at or before its last training session. Accepted runs record `upstream_provenance` and
      `upstream_window_verified: true`; `upstream_window_unknown` is removed.
  - Existing-test edits (reasons in `outputs\tasks\T-006\IMPLEMENTER_LOG.md`):
    - the covariance and epo version pins;
    - the epo composition test now supplies valid provenance and asserts `upstream_window_verified`;
    - independent L2 supplies provenance, so it still tests asset ordering only;
    - independent L3 changes from pinning "SUCCEEDED with leak" to asserting REFUSED, with no `oos_*` and 449-row
      producer evidence;
    - `test_quant_epo_t005.py` version pins only: outside the listed scope, accepted by the lead as forced by the
      required bump.
  - Independent review requested.
- 2026-10-28 02:30 lead: worktree created from the integrated `33ec10d`; investigation recorded; repair design fixed.
- 2026-10-28 lead (Opus 5.5): task opened in `task/T-005` as bookkeeping; repair not started.

## Next action
1. Integrate `task/T-006` locally by fast-forwarding `claude/egx-quant-lab-build-xrej1s` from `33ec10d`.
2. Run the eight-file selection in a detached `AQR-EGX-wt\T-006-check`.
3. Run the full repository suite under T-007.
