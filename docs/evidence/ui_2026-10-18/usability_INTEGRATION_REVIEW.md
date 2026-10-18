# Antigravity website usability: integration check (Claude lead, Opus 5.5 at medium effort, 2026-10-18)

**Result:** the patch is verified on the intended release tree but **not integrated or committed**, and is blocked on one
prerequisite: the owner's Simple-view pilot has to be committed first, in its own reviewed commit. The main checkout was not
modified, and the live site was not rebuilt or restarted (deployment was not in the instruction).

## State verified before any work
- **Repo:** `C:\Users\mofah\Desktop\AQR-EGX`, branch `claude/egx-quant-lab-build-xrej1s`, HEAD
  `7e94cc471d049c43f5d0c777133d2ef589cb22fe`, in sync with origin.
- **Uncommitted WIP (unchanged after this check):**
  - **Simple-view pilot:** `docs/APP.md` and 8 modified `web/src` files (`App.tsx`, `app.test.tsx`, `pages/Overview.tsx`,
    `pages/Portfolio.tsx`, `pages/Research.tsx`, `pages/Stock.tsx`, `pages/System.tsx`, `ui.tsx`), plus 6 untracked files in
    `web/src/simple/` (`SimpleAssistant.tsx`, `SimpleChart.tsx`, `SimplePageNav.tsx`, `SimpleSearch.tsx`, `simple.css`,
    `simple.test.tsx`).
  - **Tooling:** `CLAUDE.md`, `.claude/hooks/`, `.claude/settings.json` and `.claude/skills/{caveman,session-checkpoint}/`.
  - **T1** is committed (`7e94cc4`) and is not touched by this patch (frontend only).
- **Baseline:** all 67 entries of the producer's `BASELINE_HASHES.sha256` match the current files, and every current
  `web/src` file is listed, so the patch baseline is exactly HEAD plus the current WIP.
- **Finding B1 (INFO, producer docs):** the WIP table in `BASELINE.md` section 1 is wrong. It lists `charts.tsx`,
  `pages/Library.tsx` and `pages/Staging.tsx` as modified and `CommandPalette.tsx`, `pages/SimplePageNav.tsx`,
  `pages/Workspace.tsx` and `simple-Refresh.css` as untracked. None of these is WIP in git, and the real untracked files are
  in `web/src/simple/`. The hash manifest itself is correct, and only the manifest was used.

## Dependency on the uncommitted pilot (why no standalone commit)
- The patch touches 14 files. Four of them are pilot-modified files (`App.tsx`, `pages/Portfolio.tsx`, `pages/Research.tsx`,
  `pages/System.tsx`).
- `git apply --check` against **HEAD alone** fails for `pages/Portfolio.tsx`, `pages/Research.tsx` and `pages/System.tsx`:
  their hunks depend on pilot edits.
- The new tests also exercise Simple-view routes (Workbench and Candidate sections that the pilot pages introduce).
- **Conclusion:** a usability-only commit on HEAD would not build, and committing it together with the four files would carry
  inherited owner WIP in silently.
- **Exact prerequisite:** commit the Simple-view pilot first (`docs/APP.md`, the 8 web files and `web/src/simple/*`), in its
  own reviewed commit. Then apply the usability patch as a second commit.
- That two-step sequence is prepared and verified here: `PILOT_SIMPLE_VIEW.patch` (15 file diffs, exported read-only from
  the working tree) plus `ANTIGRAVITY_WEBSITE_USABILITY.patch` applied to `git archive HEAD` reproduce the tested tree
  exactly (59 of 59 `web/src` files equal, ignoring EOL).

## Patch application
- On a disposable copy of HEAD plus the exact WIP (the working tree copied without `node_modules`, `dist` and `.vitest`):
  `git apply --check` is clean, and all 14 resulting files equal the delivery content.
- They differ only in EOL: the delivery is CRLF and git apply writes CRLF under `core.autocrlf=true`. A commit normalises
  this.

## Checks run on the intended release tree (HEAD + pilot WIP + patch)
- **Baseline, unpatched (HEAD + pilot):** `vitest run`, 20 files, **168 passed**.
- **Patched:**
  - `tsc --noEmit`: exit 0.
  - Focused (`usability.test.tsx`, `app.test.tsx`): **15 passed**.
  - Full suite: 21 files, **179 passed**, 0 failed. This is now independently confirmed; before it was producer-reported.
  - `npm run build`: exit 0, with a pre-existing chunk-size and `INEFFECTIVE_DYNAMIC_IMPORT` warning (`System.tsx` was
    already statically imported by `terminal/panels/data.tsx` before the patch).
- **Not run:**
  - a live-browser interaction against the real server;
  - the build of a committed tree, which is not possible until the pilot is committed.

The raw log is `checks_run.log`.

## Invariant review (lead, read of the diff)
- **Cash-entry idempotency and unknown-outcome recovery: preserved.** `entryForms.tsx` changes only guidance text
  (23 non-whitespace lines). Submission ids, the journal lifecycle and `expectHome` are untouched. CashForm now mounts
  without a report, or while the report's securities load or fail, which is the intended change.
- **Saved layouts: preserved.** The URL `panel` effect opens or focuses a panel without a reset, and the dock is tagged with
  its workspace, so it never acts on an outgoing dock. Workspace switches clear `panel`.
- **REAL mode:** the acceptance confirms the ML restriction badge and the server refusal are kept. No mode logic is changed.
- **Finding I1 (LOW, PLAUSIBLE, not reproduced): source identity on report switch.** In `pages/Portfolio.tsx` the new `kept`
  state keeps the last loaded security list. `PortfolioPage` is not keyed by report (`App.tsx:238`), so when the selected
  report changes, the Trade form can offer the previous report's securities until the new list loads. Before the patch it
  showed an empty list. The smallest fix is to reset `kept` when `rid` changes, or key the page by `rid`, with a test. It is
  a small follow-up, owner/director decision. The patch was taken as accepted and unmodified.

## Not done (per instruction)
- No backend change, data import, ledger write, report generation or admission change.
- No live-server restart.
- The Qwen readiness UI was not bundled.
- The main working tree was not modified, and nothing was staged.

Files: `PILOT_SIMPLE_VIEW.patch`, `checks_run.log`, this file.
