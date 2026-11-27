# T-120 — Switch between Real and Demo in the Windows app

Status: IN_PROGRESS
Branch: task/T-120
Writer: Codex Desktop / GPT-6
Worktree: C:/Users/mofah/Desktop/AQR-EGX-wt/T-120
Base: 29c3f88

## Goal

Press the mode badge in the Windows app to switch between its real workspace and a seeded fictional demo, then press it again to return.

## Scope and owner decisions

The owner requested the Windows control. Use the existing badge and desktop launch/ownership checks. Keep demo data in the user's separate desktop settings folder and use a separate loopback origin. Keep the collector and real home configuration out of demo startup. Ordinary browsers retain status display. Verify using a disposable install on alternate ports before updating the owner's per-user Windows install. The existing version stays available for rollback.

## Resources

Default isolated test home for tests. A disposable Windows installation and two loopback ports for WebView2 verification. Use the cached pinned WebView2 SDK and normal build script.

## Acceptance

- The Windows badge supports Real to Demo and Demo to Real from the same window. A new Demo has fictional reports and has no association with the Real home, collector, or quote state.
- Repeated switches preserve the two distinct sessions and respect ownership of local servers. Failure to start the other mode leaves the existing view usable.
- Build and verify the packaged app, then update through the versioned Windows installer.

## Checks

Pending.

## Next action

Implement Windows switching with distinct loopback origins and isolated demo initialization.
