# T-028 — Research and ML engine completion: scope, dependency order and acceptance

Status: DONE (accepted by the owner 2026-11-04; every unit below is integrated after its own independent review; final full-suite acceptance PASS at `d6a94a7`; not pushed; the open owner items below stay open)
Writer: Claude Code / Opus 5.5 (director: scope, dependency order, integration, adjudication), since 2026-11-03 01:20 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-028   Branch: task/T-028   Base: 9ce59643 (integration head after the T-027 and T-012 merges)
Resources: test-home
Frontend checks: not needed — no `web/` path changed between `b9be0d0` and `d6a94a7` (`git diff --stat b9be0d0 d6a94a7 -- web` empty); the API changes are additive and the web zod schemas pass unknown fields through (T-043 review)

## Goal

Finish the existing quantitative research and ML engine as a dependable component: integrate reviewed work, repair
reproduced defects, add the missing independent (paper-pinned) verification for the in-scope engines, check that the
engines are reachable and honestly labelled through the registry/API, and close with a full-suite acceptance run.
This file is the coordination record only; every unit of work has its own task file and worktree.

## Scope (finite; derived from the records, not from a wish list)

Sources used to fix the scope: the owner's 2026-11-03 assignment (engine areas named in it), the owner-approved
paper-verification direction of 2026-10-28 (vault `Paper-Based Method Verification`; `outputs\paper_based_engine_
verification_20261028\COVERAGE_AND_SOURCE_PINS.csv` routing), and T-025's `FINDINGS_REGISTER.md` / `ROADMAP.md`.

| # | Unit | Task | State (final) |
| --- | --- | --- | --- |
| A1 | Integrate T-026 (A–S paper verification) + T-027 (reservation repair) | T-027 | **Integrated** `0a1f799` (`avellaneda-stoikov/2`); post-integration PASS 68 `outputs\tasks\T-027\runs\20261102T231858453Z_ef9c5f_0a1f7990` |
| A2 | Integrate T-012 (stranded pairs independent tests, T-025 C-1) | T-012 | **Integrated** `9ce5964`; pairs files pass (the then-failure was E-10) |
| B1 | E-10 default suite red (P010 path) | T-029 | **Integrated** `ee42998` (+ `44d3514`); Sonnet review ACCEPT; PASS `outputs\tasks\T-029\runs\20261102T233620278Z_66d448_ee42998b` |
| B2 | Pairs disclosures (computation unchanged) | T-015 | **Integrated** `e111403` (`pairs-backtester/3`); Opus review ACCEPT; PASS 74 |
| C1 | Hill/EVT tail risk verification | T-030 | **Integrated** `ca79303` (+ `539f479`); two Opus reviews; PASS 86 / 7 xfailed |
| C2 | Monte Carlo verification | T-031 | **Integrated** `2bd866b`; two Opus reviews; PASS 87 / 4 xfailed |
| C3 | ML workbench verification (leakage, holdout, alignment, seeds, identity) | T-032 | **Integrated** `eb2f681`; two Opus reviews + director check; PASS 110 / 5 xfailed |
| C4 | Almgren–Chriss verification | T-033 | **Integrated** `d2d3bcc`; Opus review ACCEPT_WITHIN_STATED_SCOPE; PASS 75 / 1 xfailed |
| C5 | Order-book verification | T-034 | **Integrated** `5025861`; two Opus reviews + director check; PASS 98 / 4 xfailed |
| C6 | Composition, joint analysis, registry, saved runs, refusals, labels; docs/API.md | T-035 | **Integrated** `ce7d53b` + ordering fix `0ad0762`; two Opus reviews + director checks; PASS `outputs\tasks\T-035\runs\20261103T162228498Z_cc1316_0ad07621` |
| R1 | Almgren–Chriss repair (refuse η̃ ≤ 0, no panel) | T-036 | **Integrated** `0d2ee1a` (`almgren-chriss/2`); Opus ACCEPT_WITH_CHANGES + director; PASS 105 |
| R2 | Monte Carlo repair (ES ties, disclosures, no t-mean) | T-038 | **Integrated** `fbff9be` (`montecarlo-risk/2`); Opus + director (one R3 correction); PASS 134 |
| R3 | ML repair (non-finite inputs, overlap-aware holdout looks, calibration wording) | T-039 | **Integrated** `b8411e8` (`ml-dataset/2`, `ml-run/2`); Opus ACCEPT_WITH_CHANGES; PASS 138 |
| R4 | Tail-risk repair (domain, non-finite, unconditional EVT disclosure) | T-040 | **Integrated** `8fdc8db` (`tail-risk/2`); Opus + director; PASS 128 |
| R5 | Order-book repair (cancel/expiry, look-ahead, refused-cancel state, units) | T-041 | **Integrated** `84884ef` (`lob-sim/2`); Opus ACCEPT; PASS `outputs\tasks\T-041\runs\20261103T203509832Z_bd3089_84884ef7` |
| R6 | ML research-exposure warning, messages, labels, DR-010 amendment (backend) | T-042 | **Integrated** `0dc0127`; Opus ACCEPT_WITH_CHANGES + director; PASS `outputs\tasks\T-042\runs\20261103T205527709Z_160bd6_0dc0127a` |
| R7 | Composition/registry repair (evidence units, zero sign, refusals, closure digest, unavailable engines) | T-043 | **Integrated** `d6a94a7` (`joint-analysis/2`); Opus ACCEPT_WITH_CHANGES + director; PASS 1102 `outputs\tasks\T-043\runs\20261103T211923096Z_aa83d3_87d33972` |
| F | Final acceptance: full backend suite on the integrated head, compared test by test with the T-025 baseline | T-028 | **PASS** at `d6a94a7` (Checks below) |

Method for every C-unit (owner-approved 2026-10-28; brief `outputs\tasks\T-028\VERIFIER_BRIEF.md`): pinned primary
source or recorded gap; frozen specification separating paper, library adaptation and AQR convention; independent
oracles; planted-mutation checks; verdict per sub-method; software, statistical-calibration, real-data and investment
claims kept separate; defects reproduced as strict xfails and repaired in their own task; no passing test may pin output
a strict xfail declares defective; independent review by a different model (Opus reviewed Sonnet work; Sonnet reviewed
the director's T-029).

Already verified at HEAD and not reopened: frontier, EPO, covariance/MP, factors, Kalman, regression, Hawkes, pairs,
Avellaneda–Stoikov. Their declared variants (OAS, EPO's AQR anchored construction, frontier M5) and strict xfails keep
their recorded labels — the six baseline xfails are unchanged, ID for ID.

Out of scope, recorded rather than done: options, fixed income, valuation, derivatives lab, momentum (not named in the
assignment); `verify.ps1` hardening (T-025 E-1…E-11); `uv.lock` regeneration (D-4); collector, news (T-037 is another
worker's task, untouched), OCR, product redesign; historical EGX data.

## Director rulings (recorded for review; none is an owner decision)

- T-029: the P010 path goes into a `LIVE_*` constant read only by a `live_data` test — compliance with the T-021 rule
  as written (the hash check now runs only with `--live-data`).
- T-030/T-040: at exactly p = 1 − n_u/n the GPD VaR reports the threshold u (eq. (10) reduces to it); strictly below →
  "not estimable" with the bound named; whole-run refusal when no requested level is valid.
- T-031/T-038: DEFECT-2 (run-end bootstrap non-uniformity) disclosed, sampling scheme unchanged (a scheme change is a
  method change); parametric_t reports no mean (it does not exist).
- T-034/T-041: a refused event must not change book state.
- T-035/T-043: (a) port-connected members and repeated runs of one engine on one panel are one evidence unit; (a′) the
  implementer's transitive union with same-family links is accepted — it can only under-count, never overclaim;
  (b) the source digest covers the full `egxlab.quant` import closure; (c) an exact zero has no sign.
- Authorised test edits outside xfail markers: version-pin literals forced by mandated bumps (T-038, T-040, T-041,
  T-043's `/3` monkeypatch); the T-041 replacement of a test that relied on DEFECT-1's spurious refusals.

## Owner decisions

- 2026-11-04 "Accept it" — owner (chat), in reply to "Do you accept the engine-completion workstream as recorded in
  T-028?" Accepts the workstream as recorded at `bf39a33`; decides none of the open items below and does not authorise
  a push.
- 2026-11-03 "Local integration of accepted engine work is authorised by this assignment, subject to existing
  repository gates. Pushing is not authorised." — owner assignment (chat), Phase 2.
- 2026-11-03 "Historical EGX data acquisition is deferred … Verify mathematics and software using suitable synthetic
  data, independent examples and permitted reference datasets." — owner assignment (chat).
- 2026-11-01 "Missing historical EGX data must not block software or mathematical verification. Keep real-market and
  investment validation explicitly pending." — owner brief §2 (quoted in T-025).
- 2026-10-28 "yes do that" — approving paper-based independent verification of existing engines (vault
  `Paper-Based Method Verification`).

Open, not decided here (each remains disclosed in code and records): B-1 HAC calibration (the J9 xfail), B-2 headline
selection, B-3 embargo default (ML purge is a disclosed declared variant), D-c pairs ticker-order symmetry, G-1
AI-analysis claim, the T-025 review-independence judgement, and whether to fetch the link-only primary sources P019
(Hill 1975), P024 (Almgren–Chriss 2000), P025 (Cont–Stoikov–Talreja 2010) — until then those paper-conformance verdicts
stay UNRESOLVED.

## Remaining limitations (must stay visible)

- Everything is synthetic or reference-data verification: no EGX data, no real-data operation, investment validity NOT
  VALIDATED.
- Statistical calibration is established only where a declared study ran: Hawkes (bounded, T-002/T-003), EVT GOF
  p-values consistent with nominal on exact-tail nulls only (one study, R_eff = 181, T-030); factors HAC is
  anti-conservative (J9, open B-1). Elsewhere calibration is NOT ESTABLISHED.
- Paper conformance UNRESOLVED: Hill 1975, Almgren–Chriss 2000, Cont–Stoikov–Talreja 2010, the P020 ES equation
  (blank page in the library copy), Engle–Granger direction rule; order book has no paper model (NOT APPLICABLE).
  Avellaneda–Stoikov profit tables not reproduced; fill-count check one seeded configuration; floored rows excluded
  from quote identities (floor checked separately) — T-026/T-027 limits carried.
- Declared variants: unconditional EVT (no GARCH filter); Monte Carlo log-drift convention and run-restricted bootstrap
  (non-uniform near gaps, disclosed); Almgren–Chriss reports the continuous sinh schedule (first-order error in τ when
  γ > 0, disclosed); ML availability-based purge with embargo 0.
- UNRESOLVED / follow-ups: T-035 F6 NOT_RUN reason wording; frontend display of ML warnings/research exposure and of
  `evidence_units` (needs `npm ci`); `validate_bar` accepts ±Infinity and raises on NaN (market-data code, outside
  engine scope); T-029 LOW `live_data` marker description wording; T-041 LOW comment/units-map wording.
- Every quant experiment id changed with T-043 (the digest now covers the import closure and `workbench.py` changed);
  versions bumped where saved artifacts changed; old records are not rewritten (append-only store; structural
  statement, research homes not enumerated).

## Bookkeeping-only paths

This file. Every other change needs a stamp in its own task.

## Checks (stamps only, newest first)

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-03 21:25→22:08 | **PASS** — 4499 passed, 4 skipped, 30 deselected, 6 xfailed, 0 failed (2596.67 s) | `d6a94a7` detached (`AQR-EGX-wt\T-028-final`), clean | `python -m pytest tests -rfEsxX -p no:randomly` | `outputs\tasks\T-028\runs\20261103T212511415Z_eb4dbe_d6a94a75` |
| 2026-11-02 23:21 | FAIL (1 failed = E-10, 60 passed) | `9ce5964` detached (T-012-check) | `python -m pytest tests/unit/test_quant_pairs_independent.py tests/unit/test_quant_pairs.py tests/unit/test_default_suite_isolation.py -p no:randomly -rfEsxX` | `outputs\tasks\T-012\runs\20261102T232123031Z_8835d8_9ce59643` |
| 2026-11-02 23:18 | PASS (68 passed) | `0a1f799` detached (T-027-check) | `python -m pytest tests/unit/test_quant_marketmaking_paper.py tests/unit/test_quant_marketmaking.py tests/unit/test_quant_study.py tests/unit/test_quant_study_t006.py -p no:randomly -rfEsxX` | `outputs\tasks\T-027\runs\20261102T231858453Z_ef9c5f_0a1f7990` |

Per-unit post-integration stamps are recorded in each task file and in the Scope table above.

## Observations

| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-11-04 00:10 Cairo | **Test-by-test comparison with the T-025 baseline** (`T-025\runs\20261101T143015805Z_430a4d_1bf39845\junit.xml` vs the final junit): baseline 3220 passed / 1 failure / 4 skipped / 6 xfail → final 4499 passed / 0 / 4 / 6. The one baseline failure (`test_default_suite_isolation::test_no_default_test_module_names_an_external_path_outside_a_live_context`, E-10) now passes. Two baseline IDs are absent, both accounted for: `test_quant_factors_independent::test_P010_source_hash_is_the_registered_one` (moved to `--live-data` by T-029, the +1 deselected) and `test_quant_execution::test_the_exact_discrete_schedule_is_reported_undefined_when_the_payback_exceeds_the_temporary_charge` (it ran inside the domain T-036 now refuses; rewritten to assert the refusal, accepted by the T-036 review). The 6 xfails (EPO A1/A2, factors J9, frontier M5 ×3) and the 4 skips (3 POSIX liveness, 1 symlink privilege) are identical by ID. 1280 new test IDs, all passed; no strict xfail remains from this workstream. | Claude Code / Opus 5.5 | `outputs\tasks\T-028\probes\junit_compare.py` |
| 2026-11-03 18:20 Cairo | A cross-file ordering dependency (a toy engine registered at import by `test_quant_core.py`) failed a T-035 test only when collected with it; fixed in T-035 `4a045a2`; every later composition stamp collects the polluting modules first. | Claude Code / Opus 5.5 | `outputs\tasks\T-035\runs\20261103T161245732Z_d9dc17_ce7d53b7` |
| 2026-11-03 06:40 Cairo | `task/T-037` belongs to another worker ("news document evidence foundation", dirty worktree); not touched; this workstream's later IDs were chosen around it. | Claude Code / Opus 5.5 | `git worktree list` |
| 2026-11-03 01:05 Cairo | Branch census: T-012 was the only stranded engine verification; all ~50 worktrees clean. | Haiku scout (read only) | session scratchpad `branch_inventory.md` |

## Review

| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| each unit's tested commit (see its task file) | Opus 5.5 `egx-reviewer` for all Sonnet-authored units; Sonnet 5.5 for the director's T-029; the director (Opus) for changed-lines checks after review fixes | recorded per task | This coordination record itself changes no code. Owner accepted the workstream 2026-11-04 ("Accept it"). |

## Log (newest first)

- 2026-11-04 Claude Code (Opus): owner accepted the workstream ("Accept it"); status DONE; open owner items unchanged;
  nothing pushed.
- 2026-11-04 00:15 Cairo Claude Code (Opus): T-041, T-042, T-043 integrated (`84884ef`, `0dc0127`, `d6a94a7`); final
  full-suite acceptance PASS at `d6a94a7` (4499 passed, 0 failed) compared test by test with the T-025 baseline; status
  REVIEW for owner acceptance; nothing pushed.
- 2026-11-03 22:35 Cairo Claude Code (Opus): checkpoint after the third usage-limit interruption (T-034, T-040, T-035
  integrated; T-041/T-042 reviews and T-043 resumed).
- 2026-11-03 17:35 Cairo Claude Code (Opus): checkpoint after the second usage-limit interruption (T-031, T-036, T-032,
  T-030, T-039, T-038 integrated).
- 2026-11-03 06:15 Cairo Claude Code (Opus): checkpoint after the first usage-limit interruption (T-033 integrated).
- 2026-11-03 01:55 Claude Code (Opus): T-029 and T-015 integrated; C-units dispatched.
- 2026-11-03 01:20 Claude Code (Opus): integrated T-027 (`0a1f799`, includes T-026) and T-012 (`9ce5964`); scope and
  order recorded.

## Next action

None in this task (accepted 2026-11-04). Owner, outside this task: decide the open items (B-1 first, then B-2, B-3,
D-c, G-1, the T-025 review independence, and whether to fetch P019/P024/P025), and whether the integration branch is
pushed.
