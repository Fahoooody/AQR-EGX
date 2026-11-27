# T-115 — Real-source EGX earnings walkthrough

Status: PRIVATE REAL-MODE WALKTHROUGH VERIFIED. Ready for local integration. Broader source permissions remain open.
Writer: Codex Desktop / GPT-6
Worktree: C:/Users/mofah/Desktop/AQR-EGX-wt/T-115
Branch: task/T-115
Base: fbe47add50be4067f0930f1e81b9df4272f1df22
Resources: test-home, public official source review, isolated informational REAL-mode scratch home and private evidence outputs. No reproduction or retention of third-party PDFs, live trade input, production home writes, push, hosted display or public export.

## Goal and scope

The owner asked to verify one real earnings filing end to end. Use a primary EGX issuer financial statement, independent value and unit review, the existing numeric fact gate, source-linked Stock Detail and the point-in-time research export. Work with one manually recorded factual value and its source reference for informational QA. CIB's prior reuse issue remains separate. Preserve release-date precision and the actual AQR observation and verification clocks.

Owned paths: this record, src/egxlab/extract/numeric_gate.py, src/egxlab/api/contracts.py, src/egxlab/api/service.py, tests/unit/test_cib_earnings_e2e_replay.py, web/src/schemas.ts, web/src/pages/Stock.tsx, web/e2e/stock-earnings-evidence.e2e.ts and docs/API.md. Private sample evidence, verification receipts and the isolated browser walkthrough live under outputs/tasks/T-115 or the verifier's scratch runs. No production deployment is in scope.

## Acceptance

- Establish actual issuer, exact quarterly period, consolidated basis, unit, sign, physical PDF page and figures through independent source review.
- Reject a transcription that uses the adjacent 9-month or shareholder figure, and export only after independent approval of the corrected entry.
- Keep the issuer release date separate from the unverified posting hour. Preserve existing exact timestamps and reject reversed clocks.
- Prove the stock earnings card opens the filing reference and shows the exact value, period, basis, scale and observed and verified timestamps. Confirm the point-in-time export remains empty before verification and the evidence remains explicitly local.
- No original issuer restatement is implied by correcting a transcription.

## Checks

- FAIL-first documented date-only evidence rejection at `20261127T104447253Z_f205d4_fbe47add`.
- Verified code `d2e45d1` clean. Backend 72 passed `20261127T105004713Z_30a208_d2e45d13`. Targeted frontend 11 passed `20261127T105046012Z_b9c904_d2e45d13`. Production build `20261127T105003576Z_9686b8_d2e45d13` and two Edge earnings regressions `20261127T105133067Z_ed177c_d2e45d13` passed.
- Actual source walkthrough, independent API approval, point-in-time export and live Stock Detail views at desktop and phone width passed `20261127T105044456Z_ab1106_d2e45d13` in a disposable home. The rejected alternatives were our draft inputs, and simulated restatement tests remain separate.
- Independent GPT-6.2 Sol source review verified the exact issuer value, units, printed and physical page and the source date. Separate read-only static review approved `5bf7cbc` and checked final compatibility change `d2e45d1`. All artifacts and primary links are in [real-source earnings evidence](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-115/REAL_EARNINGS_EVIDENCE.md>).

## Next action

Use the verified code for a separately authorized local integration. Preserve the one-fact QA result for T-097 methodology. Obtain the applicable rights before enabling original-byte retention, automated extraction or hosted/public reuse in the release workflow.
