# T-035 — Independent verification of engine composition, the workbench registry and the quant API (DR-011, DR-014)

Status: DONE (verification; two Opus reviews, final director check ACCEPT at `a7d51e5`; DEFECT-1..6 reproduced as strict xfails, no `src/` change; repairs → T-043)
Writer: Claude Code / Sonnet 5.5 (verifier, sole writer of this worktree), since 2026-11-03 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-035   Branch: task/T-035   Base: eb2f681eecef76fa7f103166dee0abb968e857b9 (`eb2f681`, integration head)
Resources: test-home
Frontend checks: not needed (verification tests and API documentation only; no file under `web/` is touched)

## Goal
Verify with independent constructions (toy engines registered in a test-local registry, real engines on synthetic panels)
that the quant workbench keeps its software contracts: every engine of the T-028 scope is reachable through
`run_experiment` and refuses an incompatible panel intelligibly; `ParamSpec` bounds and types refuse with actionable
messages; every result carries version, origin label, limitations and `investment_validated: NO` and never calls a
simulated frequency a probability; saved experiments reopen reproducibly and are not reinterpreted when an engine's
version or source changes; presets and studies respect declared ports; members an engine refuses are recorded as REFUSED;
and the joint report does not count dependent outputs as independent evidence. Document the missing quant and ML routes
in `docs/API.md` (T-025 D-2). Nothing here is investment validation and no EGX data is used.

## Scope
Editable: `tests/unit/test_quant_composition_independent.py` (new); `docs/API.md` (documentation only); this file.
Read only: `src/**` (defects become strict xfails and a report; the director opens a repair task), the existing tests
`test_quant_study.py`, `test_quant_study_t006.py`, `test_quant_core.py`, `test_api_quant.py`, `test_quant_verification.py`,
`test_api_ml.py`, the paper library (not used: this is a software-contract verification, no paper defines it).
Out of scope: any change under `src/`; engine mathematics (each engine has its own verification task); real data; installs;
push; integration.

## Frozen specification (written before any comparison with engine output)
Registry (DR-011). `ENGINE_MODULES` names 18 modules; each registers one `EngineSpec` whose `name` equals the module
name; `load_engines()` leaves `ENGINE_LOAD_ERRORS` empty. `run_experiment(qhome, engine, panel_spec, params, seed, costs)`
refuses (ValueError, nothing recorded) an engine/panel pair outside `spec.panel_kinds`, and the message names the engine
and the accepted kinds. The ML workbench (`egxlab.research.ml`) has its own registry (`models.CATALOGUE`) and is reached
only through `/api/v1/ml*` and `/api/v1/actions/ml-*`, DEMO homes only; it is not in `ENGINES` (declared, not a defect).

Parameters. For each `ParamSpec` of kind int/float with `min`/`max`: a value strictly below `min` or above `max` is
refused with a ValueError naming the parameter and the interval; `min` and `max` themselves are accepted (closed
interval); a bool is not an int or float; a non-finite float is refused naming the parameter; a choice outside `choices`
is refused listing the choices; an unknown parameter is refused naming it. Every refusal reachable from a request is a
ValueError (the API turns a ValueError into a recorded-nothing refusal; any other exception class becomes a 500).

Presentation (rules 9 and 10 of `docs/WORKER_RULES.md`). Every saved experiment has `engine_version = <spec.version>+<12 hex of
the source digest>`, an origin in {SYNTHETIC, DEMO, STAGED_RESEARCH, HYPOTHETICAL_INPUTS}, a label beginning with that
origin's word (SYNTHETIC / DEMO / HYPOTHETICAL), at least one limitation, `capability["investment_validated"] == "NO"`.
No summary key contains "prob" or "edge"; a frequency from simulated paths is named `*_freq` and carries a note that it is
a simulated frequency. Engines that return a physical quantity state its unit (pricing engines `units_note`, execution and
market-making `*_units`, hawkes `unit`); annualised quantities carry the suffix `_ann`.

Reproducibility. experiment id = `"qx_" + sha256(canonical_json([EXPERIMENT_VERSION, engine, engine_version, panel_digest,
params, seed, costs]))[:24]` and `engine_version` embeds the first 12 hex characters of `implementation()["source_sha256"]`,
which I recompute independently as sha256 over `name \0 bytes(CRLF -> LF)` of the listed files that exist. Same inputs ->
the same id and byte-identical artifacts in a different home; a stored record reopens unchanged from a new `QuantHome`;
another engine version or source digest -> another id, the old record stays as it was; a modified artifact is refused on
read (sha256).

Composition (DR-014). A preset member is `{engine, params, seed, label}` and nothing else; a feed is exactly
`{from, to, port}` (+ `declared`); a feed is accepted only if `from` produces the port and `to` requires or optionally
requires it; a member cannot feed itself; feeds must be acyclic; producers run before consumers; the consumer receives
exactly the producer's stored artifact (I compare the consumer's checksum of what it received with the producer's saved
table); a consumer without its required upstream is NOT_RUN with a reason, never run on a guess; a member the engine
refuses (MethodRefused / CostRefused / ValueError) is in `members` with status REFUSED and its reason, and in
`joint.methods_not_run`.

Joint analysis (`joint-analysis/1`), hand specification. For a metric declared comparable by >= 2 distinct engines:
values are the declaring members' numbers. Directional metric (`DIRECTIONAL`): DISAGREE_SIGN if one value > 0 and one < 0;
NO_SIGNAL if all are exactly 0; otherwise AGREE_SIGN (a value of exactly 0 is not a sign: that mixed case is not asserted
either way, see the report). A non-directional metric is VALUES_ONLY. Evidence independence: two members are NOT
independent evidence if they share a family, if one consumes the other's output directly or transitively, or if they are
the same engine run twice on the same panel. A conclusion that reports agreement must not count dependent members as
separate families/methods. The joint report never averages and never emits a score. Pinned tags: `joint-analysis/1`,
`quant-study/1`, `quant-preset/1`, `quant-experiment/1` (T-025 C-5).

Independent oracles used (none taken from engine output): hand-built toy engines whose outputs are known constants; my own
recomputation of the experiment id and source digest; byte comparison of artifacts across two homes; planted-mutation
monkeypatches (a changed version, a changed source file, a tampered artifact, a registry with a deleted engine) that must
make the corresponding check fail.

Items and verdict vocabulary: CONFORMS_WITHIN_TESTED_SCOPE / DEFECT / UNRESOLVED / NOT APPLICABLE.
1 registry reachability, 2 parameters and refusals, 3 result presentation, 4 saved experiments, 5 composition,
6 joint analysis, 7 API documentation, 8 API write/read routes of the quant workbench.

## Acceptance
- [x] Pre-registration committed before the tests (this file).
- [x] `powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\verify.ps1 -Task T-035 -CommandLine "python -m pytest tests/unit/test_quant_composition_independent.py -p no:randomly -rfEsxX"` passes on a clean committed tree (defects are strict xfails).
- [x] Existing tests pass unchanged:
      `... -CommandLine "python -m pytest tests/unit/test_quant_study.py tests/unit/test_quant_study_t006.py tests/unit/test_quant_core.py tests/unit/test_api_quant.py tests/unit/test_quant_verification.py -p no:randomly -rfEsxX"`.
- [x] `... -CommandLine "python -m pytest tests/unit/test_default_suite_isolation.py -p no:randomly -rfEsxX"` PASSES at base `eb2f681`; the new test file must not appear.
- [x] Four artifact tags pinned by assertion: `quant-experiment/1`, `quant-preset/1`, `quant-study/1`, `joint-analysis/1`.
- [x] Planted-mutation checks show the version/source-change, tamper and sign-logic checks fail on a wrong implementation.
- [x] No passing test asserts an output that a strict xfail declares defective.
- [x] `docs/API.md` lists every route of `create_app` (method, path, purpose, whether it writes); a test fails if a route is missing from the document.
- [x] Conformance record and VERIFIER_LOG under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-035\conformance\`.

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
| 2026-11-03 16:20 | PASS (new file alone) | `4a045a2`, clean | `python -m pytest tests/unit/test_quant_composition_independent.py -p no:randomly -q` | `outputs\tasks\T-035\runs\20261103T162015344Z_4a0974_4a045a2e` |
| 2026-11-03 16:18 | PASS (polluting modules collected first) | `4a045a2`, clean | `python -m pytest tests/unit/test_quant_core.py tests/unit/test_staged_panel_pinning.py tests/unit/test_quant_composition_independent.py -p no:randomly -q` | `outputs\tasks\T-035\runs\20261103T161854728Z_ac5eb8_4a045a2e` |
| 2026-11-03 16:12 | **FAIL (post-integration, kept)** — `test_the_quant_routes_preset_study_and_reads` KeyError 'investment_validated': `test_quant_core.py:139` registers a toy engine at import, collected in the same session | `ce7d53b` detached (T-035-check) | seven-file selection incl. `test_quant_core.py` | `outputs\tasks\T-035\runs\20261103T161245732Z_d9dc17_ce7d53b7` |
| 2026-11-03 16:10 | PASS (see counts in Log; review-2 fixes) | `a7d51e5` | `python -m pytest tests/unit/test_quant_composition_independent.py -p no:randomly -rfEsxX` | `outputs	asks\T-035uns61103T160940730Z_39d84a_a7d51e56` |
| 2026-11-03 15:59 | PASS (22 passed) | `baf71bd` | `python -m pytest tests/unit/test_default_suite_isolation.py -p no:randomly -rfEsxX` | `outputs	asks\T-035uns61103T155950181Z_9fbc10_baf71bd8` |
| 2026-11-03 15:58 | PASS (93 passed) | `baf71bd` | `python -m pytest tests/unit/test_quant_study.py tests/unit/test_quant_study_t006.py tests/unit/test_quant_core.py tests/unit/test_api_quant.py tests/unit/test_quant_verification.py -p no:randomly -rfEsxX` | `outputs	asks\T-035uns61103T155810702Z_a000e5_baf71bd8` |
| 2026-11-03 15:56 | PASS (942 passed, 21 xfailed: DEFECT-1, 1b, 2; DEFECT-3 = 3 non-finite-int + 1 JSON Infinity + 3 huge-int + 8 API routes = 15; DEFECT-4; DEFECT-5 x2) | `baf71bd` | `python -m pytest tests/unit/test_quant_composition_independent.py -p no:randomly -rfEsxX` | `outputs	asks\T-035uns61103T155640339Z_d79957_baf71bd8` |
| 2026-11-03 15:38 | PASS (941 passed, 8 xfailed = DEFECT-1, 1b, 2, 3 x4, 3b, 4) | `634e89c` | `python -m pytest tests/unit/test_quant_composition_independent.py -p no:randomly -rfEsxX` | `outputs	asks\T-035uns61103T153834404Z_b6ac63_634e89c8` |
| 2026-11-03 15:40 | PASS (93 passed) | `634e89c` | `python -m pytest tests/unit/test_quant_study.py tests/unit/test_quant_study_t006.py tests/unit/test_quant_core.py tests/unit/test_api_quant.py tests/unit/test_quant_verification.py -p no:randomly -rfEsxX` | `outputs	asks\T-035uns61103T153925492Z_8a9f16_634e89c8` |
| 2026-11-03 15:41 | PASS (22 passed) | `634e89c` | `python -m pytest tests/unit/test_default_suite_isolation.py -p no:randomly -rfEsxX` | `outputs	asks\T-035uns61103T154035430Z_f9c1f3_634e89c8` |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| `634e89c` | Opus 5.5 egx-reviewer | REVIEW_1 ACCEPT_WITH_CHANGES (F1-F10) | applied at `baf71bd` |
| `baf71bd` | Opus 5.5 egx-reviewer | REVIEW_2 (small fixes R2-1..3) | applied at `a7d51e5`; director checks directly, no further cycle |
| `a7d51e5` (changed lines `baf71bd..a7d51e5`) | Claude Code / Opus 5.5 (T-028 director; verifier Sonnet 5.5). Reviews saved by the director: `outputs\tasks\T-035\review\REVIEW_1.md`, `REVIEW_2.md` (the reviewer's harness refuses report files) | **ACCEPT.** DEFECT-5 xfails now also assert the verdict is neither AGREE_SIGN nor DISAGREE_SIGN; two `n_sessions: Infinity` DEFECT-3 routes added; DEFECT-6 strict xfail for a declared engine that imports but never registers (listed as unavailable with a reason; not called "not a declared engine module"); API.md note names `n_sessions` and limits the NaN remark to integers. Stamp 942 passed / 24 xfailed. Rulings (a) one evidence unit per port-connected group or repeated engine run on one panel, (b) digest over the full `egxlab.quant` import closure, (c) an exact zero has no sign — are the repair specification. | DONE as a verification; integrated by the director; repairs → T-043. |

## Log (newest first)
- 2026-11-03 18:22 Cairo Claude Code / Opus 5.5 (T-028 director): the post-integration check at `ce7d53b` failed on a test-ordering dependency (a toy engine registered at import by `test_quant_core.py`); fixed in `4a045a2` by restricting the `investment_validated` assertion to the 18 production engines (one line, test only), proved with the polluting modules collected first; director ACCEPT of the one-line change.
- 2026-11-03 16:12 Claude Code / Sonnet 5.5: review-2 fixes at `a7d51e5`: DEFECT-5 xfails also assert the verdict is not AGREE_SIGN/DISAGREE_SIGN; DEFECT-3 gains n_sessions Infinity (quant-run, quant-preset-save) and the API.md note names n_sessions and limits the NaN remark to integer parameters; new DEFECT-6 strict xfail (declared engine that never registers is not listed unavailable and is called 'not a declared engine module'). Only the new file was re-stamped (existing files and isolation unchanged since baf71bd).
- 2026-11-03 16:05 Claude Code / Sonnet 5.5: REVIEW_1 amendments applied at `baf71bd` (F1 one-unit xfails, confirmed with r2_repair_sim: variants G and P pass, W1 and W2 fail; F2 subset checks; F3 every OverflowError route; F4 closure oracle handles Import and relative imports; F5 DEFECT-5 zero sign and independent sign oracle; F7 disclosed; F8 deleted-engine mutation; F9 counts corrected; F10 API.md note). Rulings (a), (b), (c) adopted as specification for the repairs.
- 2026-11-03 15:45 Claude Code / Sonnet 5.5: tests + docs/API.md committed (`634e89c`), three stamps PASS, status REVIEW. Versions are read from the SPEC, so the tests survive the T-036/T-038/T-039 version bumps.
- 2026-11-03 Claude Code / Sonnet 5.5: task file written and committed as pre-registration; exploratory probes under `outputs\tasks\T-035\` (outside the repo).

## Next action
None in this task. DEFECT-1/1b/2/3/4/5/6 are repaired in T-043; F6 (NOT_RUN reason wording) stays UNRESOLVED.
