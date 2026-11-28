# T-124 — Wire the EODHD comparison into the Windows collector

Status: IN_PROGRESS
Branch: task/T-124
Worktree: C:/Users/mofah/Desktop/AQR-EGX-wt/T-124
Writer: Codex Desktop / GPT-6
Base: T-123

The owner said “You're testing stuff that we already know works. Just implement these.” Enable the existing EGX backfill plus a real, bounded EODHD supplementary capture and comparison when an owner-supplied free personal key is configured. Use a separately versioned wrapper and keep the original market publisher, scheduler time, recovery flags, local scope, EGX state and request budget. Write separate private evidence and status, without replacing official prices or creating/upgrading an account. A missing key must be visible and keep all other collection working. Confirm both installed code and scheduler readback. Single-user Windows credential setup is separate and keeps the key off command lines and logs.

Owned paths are this task record, scripts/Run-History-And-Eodhd-Then-Market.ps1, scripts/Set-EodhdResearchKey.ps1, src/egxlab/staging/eodhd_capture.py, and tests/unit/test_eodhd_capture.py. External deployment and verification receipts live in AQR. Review the exact code before changing the action.
