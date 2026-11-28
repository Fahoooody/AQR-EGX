# T-122 — Use remaining EGX daily capacity for full-history recovery

Status: IN_PROGRESS
Branch: task/T-122
Writer: Codex Desktop / GPT-6
Worktree: C:/Users/mofah/Desktop/AQR-EGX-wt/T-122
Base: 29c3f88

## Goal

The owner repeated the request to collect as much market history as the app can. Add a rotating official full-history step to the existing Windows collector sequence. First use seven morning slots without spending the evening reserve. Keep the native provider client, state lock, cap, cooldown and market publisher.

## Scope and acceptance

- Preserve the existing closing capture, normal history collection and market publication order. Add a bounded history sweep after the evening capture. Use the remaining daily EGX allowance, skip recent failed names, and rotate through the oldest full captures.
- Save a local run receipt and keep all new captures research-only. Treat missing and refused history honestly. Verify offline and review the exact code before activation.
- Attach the reviewed extension to the existing Task Scheduler action. Preserve the 19:30 trigger, expiry, recovery/wake flags and the original scripts. Save rollback evidence. Verify the new configuration and record first live scheduled execution separately.

## Next action

Implement the bounded selector and post-collection hook in the isolated checkout.
