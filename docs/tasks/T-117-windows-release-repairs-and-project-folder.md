# T-117 — Windows release repairs and AQR folder

Status: INTEGRATED
Writer: Codex Desktop / GPT-6
Branch: task/T-117
Worktree: C:/Users/mofah/Desktop/AQR-EGX-wt/T-117
Base: T-112 tip c5a3d1f

## Owner direction

Fix all issues in the independent T-112 review and organize AQR files under one folder.

## Scope

T-112 desktop launcher, server reuse identity, Collection endpoint and tile, and their regression tests. Put the existing project, worktrees, trials and installed Windows versions/settings within reach from the Documents AQR folder. Preserve the underlying live paths during this change because the scheduled collector, Git worktree metadata and installed version D depend on them.

## Acceptance

- A separate listener can be reused only after matching data and build identity. Accept a new listener only when it proves it was started by this launch. Close or fail during startup without keeping an owned server.
- Counts alone never declare date/ISIN price-history coverage. Uncovered trading dates block an up-to-date claim. Show the closing-snapshot caveat for all missed sessions.
- Verify the saved data and desktop behavior without using live collector or production account state. Keep notice coverage separate from price history.
- Make Documents AQR the navigation root and verify targets without duplicating protected data.

## Verification and install

- Clean code `02d42b3f8162e4f636c1300271b0293ef683eee9`: backend 75 PASS (`377e8b`), frontend 724 PASS (`ab1d7a`), typecheck PASS (`910d80`), installer build PASS (`9bd13d`), Windows D-to-repair update 28/28 PASS on copies (`1bffce`).
- The first update run passed 27/28. Its scale check used the system registry value instead of the test window's actual DPI. The rerun checked native per-window DPI. Supplementary scratch checks measured matching 100% and 150% scale and verified that close during startup left no owned process or listener.
- Independent read-only GPT-6.2 Sol review requested a bounded response and separation of today's due run from missed dates. Corrections were verified and the reviewer approved final code `02d42b3f`.
- Installed `2026.11.27.1636-02d42b3f` at 18:46 Cairo in the central AQR folder. The installed executable matches the upgrade-tested copy. Desktop, Start menu and AQR folder shortcuts point to it. Existing launch settings were byte-identical. The already-open version D was left running.
- One navigation root at `C:/Users/mofah/Documents/ChatGPT/AQR`. Current app and installer are there. Project code, worktrees, live data and Windows settings are still accessed through folder links. Five reference copies were hash-verified.

Evidence: `C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-117/REPAIR_AND_CONSOLIDATION.md`.

## Next action

The next app launch after closing version D uses the repaired build. Integrate the reviewed T-112 and T-117 commits when the main checkout is clean and a detached update check can run. Complete the separately tracked date-level price-history evidence and official news and notice recovery.

## Integration status (2026-12-02)

Bookkeeping only (Claude Code / Opus 5.5). `task/T-117` tip `7bc4b15` is an ancestor of `claude/egx-quant-lab-build-xrej1s` HEAD `5b20fcc` (commit 9a12fb1 (T-118 integration)); `git rev-list --count HEAD..task/T-117` = 0. Verified by git ancestry only: no detached post-integration check was run for this note.

This supersedes the integration step in Next action. Remaining: the separately tracked date-level price-history evidence.
