# T-124 — Wire the EODHD comparison into the Windows collector

Status: ENABLED_FIRST_KEYED_RUN_VERIFIED
Branch: task/T-124
Worktree: C:/Users/mofah/Desktop/AQR-EGX-wt/T-124
Writer: Codex Desktop / GPT-6
Base: T-123

The owner said “You're testing stuff that we already know works. Just implement these.” Enable the existing EGX backfill plus a real, bounded EODHD supplementary capture and comparison when an owner-supplied free personal key is configured. Use a separately versioned wrapper and keep the original market publisher, scheduler time, recovery flags, local scope, EGX state and request budget. Write separate private evidence and status, without replacing official prices or creating/upgrading an account. A missing key must be visible and keep all other collection working. Confirm both installed code and scheduler readback. Single-user Windows credential setup is separate and keeps the key off command lines and logs.

Owned paths are this task record, scripts/Run-History-And-Eodhd-Then-Market.ps1, scripts/Set-EodhdResearchKey.ps1, src/egxlab/staging/eodhd_capture.py, and tests/unit/test_eodhd_capture.py. External deployment and verification receipts live in AQR. Review the exact code before changing the action.


## Review and rollout

- Final code 1611dc7, clean focused stamp 20261128T101536425Z_16e2a0_1611dc76, 14 passed.
- Independent GPT-6.2 Astra review confirmed count, privacy, bounded execution and continued publisher. It noted BQDC should be checked for secondary inclusion. The live primary mapping is applied. EODHD's catalogue did not confirm BQDC identity, so no speculative request was added.
- Installed the versioned hook after copying the verified prior history planner and comparison. Both no-network dry runs passed, and the installed comparison returned KEY_REQUIRED with zero requests. The requested existing Windows task action was updated and read back with schedule, account and other settings preserved.
- Evidence and rollback live in C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-124/IMPLEMENTATION.md.

## Next action

Confirm the first scheduled run. Reconcile dates where subsequent official EGX data overlaps the retained EODHD captures.


## First EODHD capture

The user provided a free key on 28 November. Stored using Windows DPAPI, and the installed wrapper's key visibility and scheduler account were verified without accessing plaintext in logs. Three live requests returned 23 daily rows each for SWDY.EGX, OLFI.EGX and ACTF.EGX, including 26 November in all three responses. The existing day claim prevents repeat requests today. Captures stay private and research-only. Evidence FIRST_KEYED_RUN.json and KEY_CONFIGURED_DRY_RUN.json under the task output.
