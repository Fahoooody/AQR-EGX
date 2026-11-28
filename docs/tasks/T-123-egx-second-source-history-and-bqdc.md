# T-123 — EGX second-source history and Banque du Caire mapping

Status: IN_PROGRESS
Branch: task/T-123
Worktree: C:/Users/mofah/Desktop/AQR-EGX-wt/T-123
Writer: Codex Desktop / GPT-6
Base: 29c3f88

## Goal and scope

The owner said “add all these” after the egx-desk data-quality patterns, EODHD no-card comparison and reviewed Banque du Caire mapping were proposed. Add the historical comparison in isolated research code, with per-date source evidence and no price substitution. Compare permissioned retained EODHD daily JSON with a hashed local official close reference. Guard dates, cadence, identity, basis and OHLCV. Apply the additive T-122 Banque du Caire mapping through the native collector once independently reviewed. No new account, paid request, schedule change, push or data admission is needed.

## Acceptance

- New offline comparison checks actual frequency against dated open-session evidence, retains missing and differing values separately and preserves source identity and hashes. Reuse existing numeric routines where applicable.
- Fixture run covers longer-spaced bars, mismatched closes, malformed/duplicate rows and candidate-only bars. No automated winner or backtest admission.
- Independently review the exact code and BQDC mapping. Verify the approved map adds just the sourced identity to real collector state under the existing state lock and queues a history task for the next scheduled run. Live EODHD evidence requires the owner's no-card key or a permitted sample.
