# T-117 — Windows release repairs and AQR folder

Status: IN_PROGRESS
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
