# T-043 — Repair of the composition, registry and parameter defects found by T-035 (DEFECT-1, 1b, 2, 3, 4, 5, 6)

Status: DONE (joint-analysis/2; Opus `egx-reviewer` ACCEPT_WITH_CHANGES at `4eb9f7a`, fixes accepted by the Opus director at `87d3397`)
Writer: Claude Code / Sonnet 5.5 (implementer, sole writer of this worktree), since 2026-11-03 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-043   Branch: task/T-043   Base: 0ad076216f0b500a8c888a0c7610644f18ee16f8 (`0ad0762`, integration head incl. T-035)
Resources: test-home
Frontend checks: not needed (no file under `web/` is touched)

## Goal
Repair the seven defects that T-035 reproduced as 24 strict xfails in `tests/unit/test_quant_composition_independent.py`,
following the director's rulings, without touching engine mathematics, and remove the xfail markers (never an assertion).
Nothing here is investment validation; no EGX data is used.

## Scope
Editable: `src/egxlab/quant/workbench.py`, `src/egxlab/quant/study.py`, `src/egxlab/quant/experiments.py`,
`src/egxlab/api/quant_view.py` (quant routes only), `docs/API.md` (remove the DEFECT-3 "not yet repaired" note), the strict
`xfail` decorators in `tests/unit/test_quant_composition_independent.py` (decorators removed; no assertion edited; the only
other edit there is the version pin literals `joint-analysis/1` -> `/2`, which the director's version bump requires), the
existing quant test files (new regressions, version pins), this file.
Read only: everything else. Not touched: T-037 (another worker), `src/egxlab/research/ml` and the ML handlers of
`api/app.py` (T-042).
Out of scope: engine mathematics, new engines, real data, installs, push, integration.

## Repair specification (director rulings on T-035)
- (a) DEFECT-1/1b/2: in `joint_report`, members connected through ports (transitively) and repeated runs of the same
  engine on the same panel form ONE evidence unit. `supported_conclusions` counts independent units/families, never counts
  the members of one unit separately, and says "one line of evidence" for a single unit; `correlated_evidence` lists the groups.
- (b) DEFECT-4: `implementation()` covers the full import closure within `egxlab.quant` (`from egxlab.quant.x import`,
  `import egxlab.quant.x`, relative imports), so editing any transitively imported quant module changes the experiment id.
- (c) DEFECT-5: an exact zero has no sign: neither AGREE_SIGN nor DISAGREE_SIGN, excluded from agreement counts, never
  "consistent evidence". NaN is treated distinctly from zero.
- DEFECT-3: OverflowError and non-finite values (inf, -inf, nan, huge integers) in `ParamSpec.check` (int, float,
  list_float) and `build_panel` (`n_assets`, `n_sessions`) become a ValueError naming the field, so `quant-run` and
  `quant-preset-save` refuse instead of returning HTTP 500.
- DEFECT-6: a declared engine module that imports but never registers is listed by `unavailable_engines()` and
  `/quant/engines` as unavailable with a reason, and `run_experiment` does not call it "not a declared engine module".
- Versions: `joint-analysis/1` -> `/2` (conclusions change). `quant-study/1` and `quant-experiment/1` stay (record shapes
  unchanged; the study id already embeds the joint version). The digest change alters the experiment id of every engine
  whose quant import closure grows; stored records are not rewritten.

## Acceptance
- [ ] Reproduction first: the independent file alone shows 24 xfailed on the committed base tree.
- [ ] After the repairs the 24 strict xfail decorators are removed and those tests pass.
- [ ] Stamps PASS on a committed clean tree, polluting modules collected first:
      `python -m pytest tests/unit/test_quant_core.py tests/unit/test_staged_panel_pinning.py tests/unit/test_quant_composition_independent.py tests/unit/test_quant_study.py tests/unit/test_quant_study_t006.py tests/unit/test_api_quant.py tests/unit/test_quant_verification.py tests/unit/test_default_suite_isolation.py -p no:randomly -q`
- [ ] Every engine test file whose engine_version / experiment id pin changes because of the wider digest passes.
- [ ] No passing test pins a defective output.

## Owner decisions
Quoted verbatim from `git show task/T-028:docs/tasks/T-028-engine-completion-scope.md`:
- 2026-11-03 "Local integration of accepted engine work is authorised by this assignment, subject to existing
  repository gates. Pushing is not authorised." — owner assignment (chat), Phase 2.
- 2026-11-03 "Historical EGX data acquisition is deferred … Verify mathematics and software using suitable synthetic
  data, independent examples and permitted reference datasets." — owner assignment (chat).
- 2026-11-01 "Missing historical EGX data must not block software or mathematical verification. Keep real-market and
  investment validation explicitly pending." — owner brief §2 (quoted in T-025).
- 2026-10-28 "yes do that" — approving paper-based independent verification of existing engines (vault
  `Paper-Based Method Verification`).

## Bookkeeping-only paths
This file. Every other change needs a new stamp.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-03 21:19 | PASS (tests=1102, failures=0; polluting modules first) | `87d3397`, clean | `python -m pytest tests/unit/test_quant_core.py tests/unit/test_staged_panel_pinning.py tests/unit/test_quant_composition_independent.py tests/unit/test_quant_study.py tests/unit/test_quant_study_t006.py tests/unit/test_api_quant.py tests/unit/test_quant_verification.py tests/unit/test_default_suite_isolation.py -p no:randomly -q` | `outputs\tasks\T-043\runs\20261103T211923096Z_aa83d3_87d33972` |
| 2026-11-03 20:41 | PASS (1138 tests, 0 failed, 10 skipped) | `4eb9f7a`, clean | `python -m pytest <every other tests/unit/test_quant_*.py engine file> -p no:randomly -q` | `outputs\tasks\T-043\runs\20261103T204120279Z_086625_4eb9f7a5` |
| 2026-11-03 20:37 | PASS (1101 passed, 0 failed, 0 skipped/xfailed; polluting modules first) | `4eb9f7a`, clean | `python -m pytest tests/unit/test_quant_core.py tests/unit/test_staged_panel_pinning.py tests/unit/test_quant_composition_independent.py tests/unit/test_quant_study.py tests/unit/test_quant_study_t006.py tests/unit/test_api_quant.py tests/unit/test_quant_verification.py tests/unit/test_default_suite_isolation.py -p no:randomly -q` | `outputs\tasks\T-043\runs\20261103T203713965Z_c068df_4eb9f7a5` |
| 2026-11-03 16:27 | Reproduction: PASS with 942 passed + 24 xfailed (966 tests, 24 skipped in junit) | `5fa0042` (base + this file), clean | `python -m pytest tests/unit/test_quant_composition_independent.py -p no:randomly -q` | `outputs\tasks\T-043\runs\20261103T162715721Z_c15ebb_5fa0042d` |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| `4eb9f7a` | Claude Code / Opus 5.5 (independent reviewer) | ACCEPT_WITH_CHANGES, two small items: (1) pin the bridging case and state the conservative union rule; (2) LOW: quant-run refusal repeated "declared but not available" | Director ruling (a'): same-family merging and the transitive union of port and family links into one evidence unit are ACCEPTED (they can only under-count, never overclaim). Both items applied; the director checks directly, no further review cycle. |
| `87d3397` (changed lines `4eb9f7a..87d3397`) | Claude Code / Opus 5.5 (T-028 director; implementer Sonnet 5.5). Review text saved by the director: `outputs\tasks\T-043\review\REVIEW_1.md` | **ACCEPT.** quant-run refusal now reads once (`unknown engine 'x'{note}.`); the rule comment at `_evidence_units` states the transitive union and its conservative direction; the new test pins P→C plus D-in-C's-family as one evidence unit saying "one line of evidence". No other line changed. Stamp `runs\20261103T211923096Z_aa83d3_87d33972` PASS (1102 tests, polluting modules first). | DONE; integrated by the director. |

## Log (newest first)
- 2026-11-03 Claude Code / Sonnet 5.5: review items applied. Rule (a'): evidence-unit links (port edges, same engine and panel, same family) are unioned transitively, so a member related to another only through a bridge is in the same unit; this is conservative (it can only under-count independent evidence, never overclaim); stated in a comment at `_evidence_units` and pinned by `test_a_member_related_to_the_producer_only_through_a_bridge_is_one_unit` in `tests/unit/test_quant_study.py`. The quant-run refusal now reads `unknown engine 'x' - <reason>.` (the reason appears once). Stash slip recorded: a stray `git stash` was run once during a digest probe and `git stash pop` followed at once; the reviewer confirmed nothing was lost (reflog; stash 47c953c had the same src as 4eb9f7a).
- 2026-11-03 Claude Code / Sonnet 5.5: repairs done. joint_report: evidence units (union of port edges, same engine+panel, same family), `correlated_evidence` one entry per group (+`members`), new `evidence_units`; `_classify`: exact zero has no sign (new verdict NO_SIGN_COMPARISON when one signed value), non-finite values not compared and listed as unanswered; `ParamSpec.check`/`build_panel` refuse OverflowError/inf/nan naming the field (API routes also catch OverflowError as a backstop); `implementation()` hashes the full quant import closure (new files appended after the existing order); `load_engines()` records declared-but-unregistered modules in `ENGINE_LOAD_ERRORS` (shown by `unavailable_engines()`); `joint-analysis/2`; `quant-study/1` and `quant-experiment/1` kept (record shapes unchanged). The 24 xfail decorators removed; the only other edits in the independent file are the `joint-analysis/1`->`/2` pin literals (the `/3` in the monkeypatch of the study-id test). Because workbench.py itself changed, EVERY engine's source digest and so experiment id changes (old records are not rewritten). Slip: one `git stash` was run and popped immediately (tree restored, nothing lost).
- 2026-11-03 Claude Code / Sonnet 5.5: task file written and committed as pre-registration.

## Next action
None in this task (integrated by the T-028 director). F6 (NOT_RUN reason wording) stays UNRESOLVED from T-035; the web panel does not yet display `evidence_units` (frontend follow-up).
