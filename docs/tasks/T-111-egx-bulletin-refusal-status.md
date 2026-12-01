# T-111 — Classify blocked EGX bulletin downloads accurately

Status: INTEGRATED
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

## Verification and review

- FAIL-first on `c65ed6ab`, stamp `20261125T184446377Z_72b1ef_c65ed6ab`. An HTTP 200 HTML challenge was classified as ordinary non-PDF content.
- Final clean `d36655cb`: 71 passed and two deselected. PASS `20261125T185119311Z_ec1793_d36655cb`, zero changed paths, state differences, or external warnings.
- The independent read-only review approved source commit `9e84c98` and re-reviewed `d36655cb` on 27 November 2026 with no remaining findings. The follow-up changes only tests, proving one request and distinguishing ordinary non-PDF HTML from the existing refusal exception. Reviewer model selected as GPT-6.2 Astra. Actual runtime identity was unobservable. The reviewer did not run tests or make network requests.

## Next action
Queue `task/T-111` for authorized local integration. Preserve the separate work to stand up a daily notice feed with permitted sources.

## Integration status (2026-12-02)

Bookkeeping only (Claude Code / Opus 5.5). `task/T-111` tip `2a542c9` is an ancestor of `claude/egx-quant-lab-build-xrej1s` HEAD `5b20fcc` (merge e41b312 (via T-118)); `git rev-list --count HEAD..task/T-111` = 0. Verified by git ancestry only: no detached post-integration check was run for this note.

This supersedes the integration step in Next action. Remaining: a daily notice feed from permitted sources (separate work).
