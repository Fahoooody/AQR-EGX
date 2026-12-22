# T-156: Fix the 2026-12-22 deep audit findings

- **Status:** IN_PROGRESS
- **Branch:** `task/T-156`
- **Worktree:** `C:\Users\mofah\Desktop\AQR-EGX-wt\T-156`
- **Parent:** `b3814f8`
- **Current writer:** Claude Code (Opus 5.6)

## Goal
Fix all 20 findings of the 2026-12-22 audit and the smaller ones (S1-S21), each with a regression test that fails first where behaviour changes.

## Scope
Code, tests, CI and the nightly script. No real data, ledger, home, collector or scheduled-task change. No live market request. Records already stored are not repaired.

## Resources
`test-home` only.

## Owner decisions
- 2026-12-22: owner asked for "all 20 and the 20 smaller findings".
- Open: S20 (untracking the legacy holdings file would delete the Desktop copy, which is the migration source) and S21 (equity budget when the regime is unknown is strategy policy). Reported, not changed.

## Findings
| ID | Finding | Status |
| --- | --- | --- |
| 1 | Nightly refresh: `nonlocal` at module level is a SyntaxError | TODO |
| 2 | Backtest ignores splits and dividends on held shares | TODO |
| 3 | Scanner/brief spend settled cash that pending buys already used | TODO |
| 4 | Old prices carried forward and stamped as today | TODO |
| 5 | Unreadable tracker file silently erased | TODO |
| 6 | Comma numbers corrupt holdings and cash (two parsers) | TODO |
| 7 | Exclude button can wipe holdings and reset alerts | TODO |
| 8 | Performance curve drops non-session events and opening holdings | TODO |
| 9 | Dividend amounts misread | TODO |
| 10 | Nightly job uses a different AER database and home than the app | TODO |
| 11 | MCP `query` can read local files | TODO |
| 12 | Hydrogen library search ignores assistant permission; cloud storage on by default | TODO |
| 13 | Log fill: retry duplicates; tracker written while the ledger is the source | TODO |
| 14 | Shariah filter fails open | TODO |
| 15 | Empty price reply / total feed outage reported as success | TODO |
| 16 | Statement comparative columns get too early an availability date | TODO |
| 17 | LLM ticker overrides the exchange ticker | TODO |
| 18 | Unknown regime shown as RISK-ON | TODO |
| 19 | Stale tests, CI gaps, AER CI install failure | TODO |
| 20 | SMTP without certificate verification | TODO |
| S1 | Failed PDFs marked processed forever | TODO |
| S2 | Duplicate or stale events kept | TODO |
| S3 | Failed snapshot overwrites news | TODO |
| S4 | 404 wipes dividend history | TODO |
| S5 | Unvalidated LLM text in event notes/news | TODO |
| S6 | Corrupt refresh checkpoint silently reset | TODO |
| S7 | Legacy AER DB copied without `.wal` | TODO |
| S8 | Splits lookup skips quota accounting | TODO |
| S9 | `read_audited_book` swallows corporate-action/settlement errors | TODO |
| S10 | Hydrogen accepts "don't confirm" as confirmation | TODO |
| S11 | Backtest cost default 60 vs 100 bps | TODO |
| S12 | AER fallback shows sold names | TODO |
| S13 | Dead subprocess branch in `aer_view` | TODO |
| S14 | Duplicate API routes | TODO |
| S15 | Status: failed count shown as "No real price bars" | TODO |
| S16 | Dead `remaining_quota` | TODO |
| S17 | Demo relaunch compares folders demo mode drops | TODO |
| S18 | Private-prompt check misses "I own 5000 COMI" | TODO |
| S19 | Unused/duplicated code in `performance.py` | TODO |
| S20 | `aer/config/holdings.json` tracked in git (owner decision) | OWNER |
| S21 | Unknown regime still gets the full equity budget (owner decision) | OWNER |

## Acceptance
Targeted tests per group, then the full Python suite, AER tests, web typecheck/tests/build with PASS stamps on the last code commit, and an independent review.

## Checks

## Review
Pending.

## Next action
Work through the findings in order: money records, backtest, ingestion, privacy/API, CI.
