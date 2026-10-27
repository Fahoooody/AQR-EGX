# T-001 — Adopt the agent workflow in AQR-EGX

Status: IN_PROGRESS
Writer: Claude Code / claude-opus-5-5 (lead, runs the procedure), since 2026-10-27; implementation subagent Claude Code / claude-sonnet-5-5
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-001   Branch: task/T-001   Base: 3e1f040afddaefa6653a9a255ecb97167a2511bb (baseline B)
Resources: test-home
Frontend checks: not needed (T-001 changes no frontend code; the D6 frontend path is exercised in T-002 or later)

## Goal
Install the adopted workflow (vault note `Adopted Agent Workflow`, 2026-10-26) with the smallest set of files,
preserving and correctly attributing the uncommitted work (re-captured after the Qoder continuation finishes), then
create T-002 (provisional: independent verification of the Hawkes calibration repair). No implementation pilot is selected yet.

## Scope
Editable: `AGENTS.md` (new), `CLAUDE.md` (four edits on top of baseline A), `docs/tasks/README.md`,
`docs/tasks/T-001-workflow-setup.md`, `docs/tasks/T-002-hawkes-residual-gof.md`, `scripts/verify.ps1` (new).
Refs created by the procedure: `baseline/2026-10-26-tooling` (A), `baseline/2026-10-27-quant-wip` (B), `task/T-001` (S),
`task/T-002`.
Explicit staging authorized: the 7 unit-A paths and 50 unit-B paths (capture 2) listed in the T-001 procedure (D2, D3).
Read only: everything else.
Out of scope: shared Python environment, repository Git config, line endings, hook registration, CI, PRs, dispatch,
pushing, moving or deleting outputs folders.

## History (normative)
```
e33872266e6e3d43907c31b919dd4ca02d80a1a3  claude/egx-quant-lab-build-xrej1s (main checkout HEAD on 2026-10-26)
 └ A  baseline/2026-10-26-tooling     HEAD + 7 unit-A paths        parent HEAD
   └ B  baseline/2026-10-27-quant-wip  A + 50 unit-B paths          parent A
     └ S  task/T-001                   B + 6 setup paths            parent B     -> main fast-forwards to S
       └ task/T-002 worktree base = S
```

## Acceptance
- [ ] Procedure phases Preflight, BaselineA, BaselineB and CheckBaseline all complete — proved by: the procedure log
      (observation, artifact `outputs\tasks\T-001\procedure\procedure.log`).
- [ ] Setup and CheckSetup complete; S changes exactly the 6 setup paths — proved by: procedure log.
- [ ] verify.ps1 PASS in this worktree — proved by:
      `powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\verify.ps1 -Task T-001 -CommandLine "python -m pytest tests/unit/test_quant_hawkes.py"`
      (later items use the same form; only the arguments shown change).
- [ ] verify.ps1 detects its failure cases — proved by self-test stamps (`-SelfTest`):
      - INVALID_RUNTIME with `-SelfTestPythonPath <src of a second disposable copy>`;
      - INVALID_STATE_CHANGED when the command edits a tracked file;
      - INVALID_STATE_CHANGED when the command writes under `data\`;
      - INVALID_RESOURCES for a declared real-mode run whose config has no real mode;
      - REFUSED_MAIN_CHECKOUT from the main checkout.
- [ ] Claude Code loads both instruction files, and one non-Claude client reads `AGENTS.md` — observation with
      artifacts: a `/context` excerpt and the other client's quoted rule, saved under `outputs\tasks\T-001\observations\`.
- [ ] An independent agent checks the stamps, logs and history above, and its finding is recorded under Review.
- [ ] Retire and Integrate complete: the main checkout is clean at S, and 56 files are unchanged ignoring CR —
      proved by: procedure log; then one stamp in a detached check worktree of S
      (`-ExpectBranch DETACHED`, same test as above).

## Owner decisions
- 2026-10-26 "ok save this because we will follow this now on" — vault `Adopted Agent Workflow.md`.
- 2026-10-26 23:16 Cairo, coordinator recommendations forwarded by the owner:
  - D1 Keep the main checkout frozen until the owner confirms the other agents have stopped editing it.
  - D2 Preserve the unit-B paths (45 at Phase 0, 50 at capture 2) together as an unreviewed combined baseline, without inventing worker ownership;
    the technical reviewer checks the Git procedure first.
  - D3 Preserve the seven tooling paths separately; preserving them does not approve every hook or setting.
  - D4 Use the owner's chosen human Git identity; record the worker or tool separately in commit metadata.
  - D5 No push without the owner's approval.
  - D6 Allow `npm ci` in a task worktree when frontend verification is needed; check frontend changes before merging.
- 2026-10-27 ~17:15 Cairo, owner in the Claude Code session: D1 "Yes, all stopped" (no other writer edits the main
  checkout until T-001 integration finishes); D4 identity `Fahd <mofahd2004@gmail.com>`. Record:
  `outputs\workflow_setup_t001_rev5_20261027\demo\execution_evidence\OWNER_FACTS_D1_D4.md`.

## Prerequisites before any phase changes the repository
- D1: the owner confirms that all writers (Qoder, WorkBuddy, council, others) have stopped. Qoder reported its continuation
  finished on 2026-10-27; capture 2 found the tree quiet. Neither is the owner's confirmation.
- D4: the owner's Git name and email.
- Preflight passes against capture 2. If anything has changed since, re-capture first.

## Outstanding programme work (recorded; not part of T-001)
- `epo` has no independent review: Qoder's P2 review of `epo.py` is a self-review (Qoder REMAINING_WORK §B2).
- The full repository test suite has never been run on this tree. Qoder ran only the quant selection: 556 passed,
  reported, not reproduced (REMAINING_WORK §B1).
- Qoder's completion report is not independent acceptance of unit B. Unit B is preserved unreviewed.

## Bookkeeping-only paths
This file.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-10-26 | Phase 0 inventory and preservation (predates the `outputs\tasks\` convention) | Claude | `outputs\workflow_setup_t001_20261026\` |
| 2026-10-27 13:22 UTC | Capture 2 (57 files) after Qoder's final checkpoint | Claude (read-only) | `outputs\workflow_setup_t001_capture2_20261027\` |
| 2026-10-27 14:12–14:19 UTC | rev5 rehearsal executed on Windows: prechecks 10/10 both shells; full runs FAILED (P5, P8, StrictMode crash); real repo and vault unchanged | Claude Code lead (Opus 5.5) | `outputs\workflow_setup_t001_rev5_20261027\demo\execution_evidence\EXECUTION_RECORD.md` |
| 2026-10-27 UTC | rev6 repairs and rehearsals on Windows (PS 5.1.26100 and 7.6.8); failed attempts preserved | Claude Code Sonnet subagent | `outputs\workflow_setup_t001_rev6_20261027\demo\execution_evidence\EXECUTION_RECORD.md` |

## Review
| Reviewed item | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| Phase 0 package | WorkBuddy AI | 3 blockers, 4 high, 15 others | Revised in `workflow_setup_t001_rev2_20261027` (per-finding table in its REPORT.md) |

## Log (newest first)
- (filled by the procedure's operator: phase, worker, SHAs A/B/S)

## Next action
Run t001_acceptance.ps1 in this worktree under both shells, then Retire, Integrate, CreateT002 and RecordT001 per
`outputs\workflow_setup_t001_rev6_20261027\PROCEDURE.md`.
