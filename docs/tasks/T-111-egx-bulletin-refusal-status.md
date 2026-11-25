# T-111 — Classify blocked EGX bulletin downloads accurately

Status: IN_PROGRESS
Writer: Codex / GPT-6, 2026-11-25 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-111
Branch: task/T-111
Base: fbe47add50be4067f0930f1e81b9df4272f1df22
Resources: test-home and synthetic response fixtures

## Goal
T-109 recorded an EGX bulletin URL returning HTTP 200 with a vendor challenge page in place of the original. Reuse the T-096 source refusal path so a blocked download is recorded as a refusal, with request provenance and no retry.

## Scope
Only this record, src/egxlab/staging/egx_disclosures.py and tests/unit/test_egx_disclosures.py. No live requests, source-permission writes, access workarounds, collector or scheduler changes, or production data.

## Acceptance
- Reproduce the classification gap with a synthetic HTTP 200 HTML response.
- Preserve receipt metadata. Plain non-PDF HTML and valid PDF handling remain distinct from an access refusal.
- Verify offline through verify.ps1 and get an independent read-only review.

## Next action
Reproduce and fix the observable classification gap.
