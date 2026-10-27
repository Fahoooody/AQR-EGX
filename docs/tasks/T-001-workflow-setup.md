# T-001 — Adopt the agent workflow in AQR-EGX

Status: DONE (2026-10-27). Setup installed and integrated; installed state reviewed ACCEPT_WITH_NOTES; acceptance item 5
(client loading) met on 2026-10-27 18:35–18:50 UTC and reviewed MET_WITH_NOTES. All acceptance items are met.
Writer: Claude Code / claude-opus-5-5 (lead; ran every procedure phase and made every commit), 2026-10-27. Script
repairs and Windows rehearsals: Claude Code subagent / claude-sonnet-5-5 (implementer). No other writer.
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-001   Branch: task/T-001   Base: 3e1f040afddaefa6653a9a255ecb97167a2511bb (baseline B)
Resources: test-home
Frontend checks: not needed (T-001 changes no frontend code; the D6 frontend path is exercised in T-002 or later)

## Goal
Install the adopted workflow (vault note `Adopted Agent Workflow`, 2026-10-26) with the smallest set of files,
preserving and correctly attributing the uncommitted work, then create T-002 (independent verification of the
delivered Hawkes calibration repair). No implementation pilot is selected.

## Scope
Editable: `AGENTS.md` (new), `CLAUDE.md` (edits on top of baseline A), `docs/tasks/README.md`,
`docs/tasks/T-001-workflow-setup.md`, `docs/tasks/T-002-hawkes-residual-gof.md`, `scripts/verify.ps1` (new).
Refs created: `baseline/2026-10-26-tooling` (A), `baseline/2026-10-27-quant-wip` (B), `task/T-001` (S, then R), `task/T-002`.
Explicit staging authorized: the 7 unit-A paths and 50 unit-B paths (capture 2) listed in the T-001 procedure (D2, D3).
Out of scope: shared Python environment, repository Git config, line endings, hook registration, CI, PRs, dispatch,
pushing, moving or deleting outputs folders.

## Code identities (installed 2026-10-27, all local; nothing pushed)
| Ref | Commit | Parent | Content |
| --- | --- | --- | --- |
| previous HEAD of `claude/egx-quant-lab-build-xrej1s` | `e33872266e6e3d43907c31b919dd4ca02d80a1a3` | — | unchanged |
| A `baseline/2026-10-26-tooling` | `5c7963baf9c2d145d860396e507b6ba31395c2a7` (tree `55ec7f08bf036ec4448fc1966b894697530f6d9f`) | `e3387226…` | 7 unit-A paths, content-exact (blobs normalised by core.autocrlf; byte-exact copies in the preservation tar) |
| B `baseline/2026-10-27-quant-wip` | `3e1f040afddaefa6653a9a255ecb97167a2511bb` (tree `f34bca628e557fecb2bba5a78ea138c5414c6f58`) | A | 50 unit-B paths, combined and **unreviewed** |
| S `task/T-001` setup | `c2a4087f46cf115e36010e4edcce725a6ebe5833` | B | 6 setup paths |
| R `task/T-001` record (this file's commit) | see `git log -1 task/T-001` | S | this file only (bookkeeping) |
| `claude/egx-quant-lab-build-xrej1s` | fast-forwarded to S, then to R | — | main checkout clean |
| `task/T-002` | `c2a4087f…` (S) | — | worktree `C:\Users\mofah\Desktop\AQR-EGX-wt\T-002`; not started |

Author of A, B, S and R: `Fahd <mofahd2004@gmail.com>` (D4). The `Worker:` trailer names who ran the procedure, not who
wrote the preserved content (authorship of unit B is unattributed; Qoder and the council campaign both edited it).
Package applied: `outputs\workflow_setup_t001_rev7_20261027` (pin `PACKAGE_SHA256SUMS.txt`, 33 files).

## Acceptance
- [x] Preflight, BaselineA, BaselineB, CheckBaseline complete — `outputs\tasks\T-001\procedure\procedure.log`;
      per-phase logs `outputs\workflow_setup_t001_delivery_20261027\real_run\01…04_*`.
- [x] Setup and CheckSetup complete; S changes exactly the 6 setup paths — same logs, `05_Setup`, `06_CheckSetup`.
- [x] verify.ps1 PASS in this worktree, both shells — Checks table.
- [x] verify.ps1 detects its failure cases on the installed worktree, both shells (INVALID_RUNTIME, INVALID_STATE_CHANGED
      ×2, INVALID_RESOURCES, REFUSED_MAIN_CHECKOUT without state hashing, REFUSED_PROTECTED_RESOURCE) — Checks table.
- [x] Claude Code loads both instruction files, and one non-Claude client reads `AGENTS.md` — observation in
      `AQR-EGX-wt\T-002` (HEAD S, unchanged), `outputs\tasks\T-001\observations\OBSERVATION.md`. Automatic loading, with no
      file opened during the check and an empty-folder negative control for each client:
      - Claude Code 2.1.308 (bundled with the Claude desktop app; built-in tools disabled): `/context` Memory Files =
        `T-002\CLAUDE.md` 3.4k and `T-002\AGENTS.md` 3.7k (AGENTS.md via `@AGENTS.md`); verbatim quotes match.
      - Codex CLI 0.164.0-alpha.11.1 (bundled with the Codex desktop app; read-only sandbox; model `gpt-6.1-sol`): its
        session rollout injects "AGENTS.md instructions for …\T-002" with the full file text before the prompt; no
        command/tool events; verbatim quotes match.
      (Correction: the earlier "NOT MET" entry assumed no client was reachable without a CLI on PATH; both binaries were
      already installed with their desktop apps. Nothing was installed for this check.)
- [x] Independent agent checked stamps, logs and history — Review table.
- [x] Retire and Integrate complete: main clean at S; 56 files equal their retired copies ignoring CR (31 byte-identical,
      25 line endings only); detached check worktree of S PASS on both shells — Checks table.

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
- 2026-10-27, owner's T-001 execution request (Claude Code session), settled items quoted verbatim:
  - D7 "Keep the saved protection hook inactive during this setup and state that limitation."
  - D8 "Use a planned stop of AQR's application during integration if it is running." (It was not running; nothing was stopped.)
  - "Preserve tooling and quant work separately; combined quant work is an unreviewed baseline, not accepted code."
  - "No push without separate approval for that specific push; never force-push."
  - "Frontend changes require checks in their worktree before integration; scoped npm ci is authorised when needed."
  - Model allocation: Opus lead; Haiku for inventory/log summaries; Sonnet implementer; a separate Sonnet reviewer.

## Outstanding programme work (recorded; not part of T-001)
- `epo` has no independent review: Qoder's P2 review of `epo.py` is a self-review (Qoder REMAINING_WORK §B2).
- The full repository test suite has never been run on this tree. Qoder ran only the quant selection: 556 passed,
  reported, not reproduced (REMAINING_WORK §B1). T-001 ran only `tests/unit/test_quant_hawkes.py` (29 passed).
- The broader engine acceptance audit is open. Unit B is preserved unreviewed; Qoder's completion report is not acceptance.

## Bookkeeping-only paths
This file.

## Checks (stamps only, newest first; stamp root `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-001\`)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-10-27 16:08:55 | PASS (29 passed), pwsh 7.6.8 | S `c2a4087f`, detached `AQR-EGX-wt\T-001-check`; egxlab from that worktree's `src`; test home in run folder; no config; demo | `-Task T-001 -CommandLine "python -m pytest tests/unit/test_quant_hawkes.py" -ExpectBranch DETACHED` | `runs\20261027T160855756Z_67c252_c2a4087f\stamp.json` |
| 2026-10-27 16:08:30 | PASS (29 passed), powershell 5.1.26100 | same | same | `runs\20261027T160830117Z_408e4e_c2a4087f\stamp.json` |
| 2026-10-27 16:07:08 | REFUSED_PROTECTED_RESOURCE (expected), pwsh | S, T-001 worktree | acceptance case g | `selftest\20261027T160708731Z_06dbd0_c2a4087f\stamp.json` |
| 2026-10-27 16:07:07 | REFUSED_MAIN_CHECKOUT (expected; state_captured=false), pwsh | main checkout | acceptance case f | `selftest\20261027T160707755Z_950901_e3387226\stamp.json` |
| 2026-10-27 16:07:06 | INVALID_RESOURCES (expected), pwsh | S | acceptance case e | `selftest\20261027T160706261Z_fcd140_c2a4087f\stamp.json` |
| 2026-10-27 16:07:03 | INVALID_STATE_CHANGED (expected, data\), pwsh | S | acceptance case d | `selftest\20261027T160703772Z_f03c55_c2a4087f\stamp.json` |
| 2026-10-27 16:07:01 | INVALID_STATE_CHANGED (expected, tracked file), pwsh | S | acceptance case c | `selftest\20261027T160701202Z_211132_c2a4087f\stamp.json` |
| 2026-10-27 16:06:59 | INVALID_RUNTIME (expected; import from a second disposable clone), pwsh | S | acceptance case b | `selftest\20261027T160659720Z_182359_c2a4087f\stamp.json` |
| 2026-10-27 16:06:22 | PASS, pwsh 7.6.8 | S, `AQR-EGX-wt\T-001`; egxlab `AQR-EGX-wt\T-001\src\egxlab\__init__.py`; ROOT = worktree; home in run folder; no config; demo | `python -m pytest tests/unit/test_quant_hawkes.py` | `runs\20261027T160622641Z_d0fa3e_c2a4087f\stamp.json` |
| 2026-10-27 16:06:18 | REFUSED_PROTECTED_RESOURCE (expected), powershell 5.1 | S | case g | `selftest\20261027T160618692Z_f85778_c2a4087f\stamp.json` |
| 2026-10-27 16:06:16 | REFUSED_MAIN_CHECKOUT (expected; state_captured=false), powershell 5.1 | main checkout | case f | `selftest\20261027T160616973Z_a75a64_e3387226\stamp.json` |
| 2026-10-27 16:06:14 | INVALID_RESOURCES (expected), powershell 5.1 | S | case e | `selftest\20261027T160614167Z_1f74f0_c2a4087f\stamp.json` |
| 2026-10-27 16:06:09 | INVALID_STATE_CHANGED (expected, data\), powershell 5.1 | S | case d | `selftest\20261027T160609743Z_9a32c7_c2a4087f\stamp.json` |
| 2026-10-27 16:06:05 | INVALID_STATE_CHANGED (expected, tracked file), powershell 5.1 | S | case c | `selftest\20261027T160605201Z_9d6532_c2a4087f\stamp.json` |
| 2026-10-27 16:06:02 | INVALID_RUNTIME (expected), powershell 5.1 | S | case b | `selftest\20261027T160602135Z_28b47b_c2a4087f\stamp.json` |
| 2026-10-27 16:05:18 | PASS, powershell 5.1.26100 | S, `AQR-EGX-wt\T-001`; egxlab from the worktree; home in run folder; no config; demo | `python -m pytest tests/unit/test_quant_hawkes.py` | `runs\20261027T160518434Z_fb4257_c2a4087f\stamp.json` |

Acceptance summaries: `outputs\workflow_setup_t001_delivery_20261027\real_run\acceptance_{ps51,ps7}\acceptance.md` (9/9 each).

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-10-26 | Phase 0 inventory and preservation | Claude | `outputs\workflow_setup_t001_20261026\` |
| 2026-10-27 13:22 UTC | Capture 2 (57 files) after Qoder's final checkpoint | Claude (read-only) | `outputs\workflow_setup_t001_capture2_20261027\` |
| 2026-10-27 14:12–14:19 UTC | rev5 rehearsal on Windows: prechecks 10/10 both shells; full runs FAILED (P5, P8, StrictMode crash); real repo and vault unchanged | Claude Code lead (Opus 5.5) | `outputs\workflow_setup_t001_rev5_20261027\demo\execution_evidence\EXECUTION_RECORD.md` |
| 2026-10-27 | rev6 repairs; 3 failed + 2 passing rehearsals (attempt 5 re-run after draft-doc edits); final 49/49 both shells | Claude Code Sonnet 5.5 subagent | `outputs\workflow_setup_t001_rev6_20261027\demo\execution_evidence\EXECUTION_RECORD.md` |
| 2026-10-27 | rev7 review repairs; rehearsal 58/58 + prechecks 10/10 both shells, first attempt | Claude Code Sonnet 5.5 subagent | `outputs\workflow_setup_t001_rev7_20261027\demo\execution_evidence\EXECUTION_RECORD.md` |
| 2026-10-27 16:03 UTC | Fresh Preflight on the real repo: 57 files equal capture 2; no `EGXLAB_*` set; no listener on 8799/8765; AQR app not running | Claude Code lead | `real_run\01_Preflight.log` |
| 2026-10-27 16:05 UTC | First acceptance attempt refused by its own guard (operator passed -ScratchDir inside -OutRoot); nothing ran | Claude Code lead | `real_run\07_acceptance_ps51.attempt1_operator_error.log` |
| 2026-10-27 18:35–18:50 UTC | Client loading in `AQR-EGX-wt\T-002`: Claude Code and Codex load the shared instructions automatically (failed attempts kept: Git Bash mangled `/context`; `codex exec` waited on stdin) | lead (Opus 5.5), Sonnet 5.5 executor, Haiku 5.5 checker | `outputs\tasks\T-001\observations\OBSERVATION.md` |
| 2026-10-27 16:07:45–47 UTC | Retire → Integrate window ≈2 s; no app/process using the repo; collector task unchanged (next 20:30 Cairo) | Claude Code lead | `real_run\09_Retire.log`, `10_Integrate.log` |

## Review
| Reviewed item | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| Phase 0 package | WorkBuddy AI | 3 blockers, 4 high, 15 others | Revised in `workflow_setup_t001_rev2_20261027` |
| rev6 package + raw evidence | Claude Code subagent / claude-sonnet-5-5 (did not author scripts or fixes) | APPLY_PERMITTED_WITH_CONDITIONS; 0 blocking, 0 high, 6 medium, 10 low, 6 info | `outputs\workflow_setup_t001_delivery_20261027\REVIEW_DISPOSITIONS.md`; repaired in rev7 |
| rev7 (targeted re-review) | same reviewer | APPLY_PERMITTED_WITH_CONDITIONS; 0 blocking/high; R7-01 medium (D7/D8 in record: done here) | `outputs\workflow_setup_t001_rev6_review_20261027\REREVIEW_rev7.md` |
| installed setup + final evidence (S, this record draft) | same reviewer | ACCEPT_WITH_NOTES, no blocking: history, authorship, no push, preservation (57 copies, 30 moved, tar intact), stamps and this record verified; N1 status wording, N2 verdict here | N1/N2 applied in this file; `outputs\workflow_setup_t001_rev6_review_20261027\INSTALLED_REVIEW.md` |

| acceptance item 5 evidence (`observations\`) | same reviewer (authored none of it) | MET_WITH_NOTES; notes low/info: prompt names section topics; Claude worktree run used sonnet-5-5 vs opus-5-5 elsewhere; Codex is an alpha build; control got a user-level SessionStart skill | accepted; `outputs\tasks\T-001\observations\REVIEW_item5.md` |

Independence limitation: implementer and reviewer were both Sonnet 5.5 subagents of the same Claude Code session; the
review is independent of authorship, not of model family.

## Limitations
- The saved hook `.claude/hooks/protect_paths.py` is committed in A but **inactive** (D7): no client registers it.
  Protection is instructions + verify.ps1 detection + review; detection does not prevent writes.
- Unit A's `.claude/settings.json` (now committed) enables the third-party plugin `effortless@effortless` from GitHub
  `HeyCubit/effortless` (unpinned) in every worktree. Preserved per D3; not approved by preserving it.
- verify.ps1's import attestation is a probe in the same interpreter/env/cwd, not the test process itself.
- After integration 25 restored files differ from their pre-T-001 working copies only in line endings (CRLF from
  `autocrlf=true`); content is identical. Retired byte-exact copies: `outputs\tasks\T-001\retired_main_checkout_copies\`.
- Only the Hawkes test file was run; the full suite remains unrun.
- Item 5 shows loading by the clients' bundled CLIs (Claude Code, Codex); other clients (Qoder, Antigravity, WorkBuddy) were not probed.

## Log (newest first)
- 2026-10-27 Claude Code lead: acceptance item 5 met and reviewed; Status DONE (bookkeeping commit on task/T-001, main fast-forwarded).
- 2026-10-27 Claude Code lead: RecordT001 (this file) as R on task/T-001; main fast-forwarded to R.
- 2026-10-27 16:08 UTC Claude Code lead: detached check of S PASS both shells; CreateT002 at S.
- 2026-10-27 16:07 UTC Claude Code lead: Retire, Integrate (main = S).
- 2026-10-27 16:05–16:07 UTC Claude Code lead: acceptance on installed worktree 9/9 both shells.
- 2026-10-27 16:03–16:04 UTC Claude Code lead: Preflight, A `5c7963ba`, B `3e1f040a`, CheckBaseline, S `c2a4087f`, CheckSetup.

## Next action
None for T-001. The programme's next task is T-002 (READY, not started): the owner assigns a verifier that is not the
Qoder continuation.
