# T-115 — Real-source EGX earnings walkthrough

Status: IN PROGRESS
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

Pending.

## Next action

Implement date-only provenance and verify the real-source sample with the existing gate.
