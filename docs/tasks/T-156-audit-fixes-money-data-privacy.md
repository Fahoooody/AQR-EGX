# T-156: Fix the 2026-12-22 deep audit findings

- **Status:** READY_FOR_REVIEW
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
| 1 | Nightly refresh: `nonlocal` at module level is a SyntaxError | DONE |
| 2 | Backtest ignores splits and dividends on held shares | DONE |
| 3 | Scanner/brief spend settled cash that pending buys already used | DONE |
| 4 | Old prices carried forward and stamped as today | DONE |
| 5 | Unreadable tracker file silently erased | DONE |
| 6 | Comma numbers corrupt holdings and cash (two parsers) | DONE |
| 7 | Exclude button can wipe holdings and reset alerts | DONE |
| 8 | Performance curve drops non-session events and opening holdings | DONE |
| 9 | Dividend amounts misread | DONE |
| 10 | Nightly job uses a different AER database and home than the app | DONE |
| 11 | MCP `query` can read local files | DONE |
| 12 | Hydrogen library search ignores assistant permission; cloud storage on by default | DONE |
| 13 | Log fill: retry duplicates; tracker written while the ledger is the source | DONE |
| 14 | Shariah filter fails open | DONE |
| 15 | Empty price reply / total feed outage reported as success | DONE |
| 16 | Statement comparative columns get too early an availability date | DONE |
| 17 | LLM ticker overrides the exchange ticker | DONE |
| 18 | Unknown regime shown as RISK-ON | DONE |
| 19 | Stale tests, CI gaps, AER CI install failure | DONE |
| 20 | SMTP without certificate verification | DONE |
| S1 | Failed PDFs marked processed forever | DONE |
| S2 | Duplicate or stale events kept | DONE |
| S3 | Failed snapshot overwrites news | DONE |
| S4 | 404 wipes dividend history | DONE |
| S5 | Unvalidated LLM text in event notes/news | DONE |
| S6 | Corrupt refresh checkpoint silently reset | DONE |
| S7 | Legacy AER DB copied without `.wal` | DONE |
| S8 | Splits lookup skips quota accounting | DONE |
| S9 | `read_audited_book` swallows corporate-action/settlement errors | DONE |
| S10 | Hydrogen accepts "don't confirm" as confirmation | DONE |
| S11 | Backtest cost default 60 vs 100 bps | DONE |
| S12 | AER fallback shows sold names | DONE |
| S13 | Dead subprocess branch in `aer_view` | DONE |
| S14 | Duplicate API routes | DONE |
| S15 | Status: failed count shown as "No real price bars" | DONE |
| S16 | Dead `remaining_quota` | DONE |
| S17 | Demo relaunch compares folders demo mode drops | DONE |
| S18 | Private-prompt check misses "I own 5000 COMI" | DONE |
| S19 | Unused/duplicated code in `performance.py` | DONE |
| S20 | `aer/config/holdings.json` tracked in git (owner decision) | OWNER |
| S21 | Unknown regime still gets the full equity budget (owner decision) | OWNER |

## Acceptance
Targeted tests per group, then the full Python suite, AER tests, web typecheck/tests/build with PASS stamps on the last code commit, and an independent review.

## Checks
On `9fa8941`, all PASS; stamps in `outputs\tasks\T-156\runs\`, folder names ending `_9fa8941c`:
- Full Python suite, run as 8 parallel parts that together list every test file (`20261222T1229520*` to `20261222T1229538*`).
- AER tests `20261222T122954102Z_484791`; web tests 764 passed `20261222T122954408Z_508f46`; build `20261222T123012826Z_f8615d`; typecheck `20261222T123056182Z_401690`.
- **Last code commit `a4435b4`** (clean tree, after the second review): all 281 Python test files and the AER tests PASS; stamps end `_a4435b40`. An app quit cut off 3 of the first 8 parts, so every unconfirmed file was run again. The web code did not change after `9fa8941`.
- Not run: the nightly script for real, live feeds, GitHub CI (needs a push).

## Review
First pass, Claude Sonnet 5.6, read-only, on `29e70e8`: CHANGES_REQUESTED, 6 findings (nominal value read as a dividend, vendor-proxy Shariah pass not announced, future price in the curve, blank notice replacing a vendor amount, ledger warnings dropped, dividend before a split overpaid). All fixed in `9fa8941`. A notice amount without a currency stays blank on purpose; the vendor amount is kept and labelled.

Second pass, same reviewer, on `9fa8941`: ACCEPT with 4 minor leftovers, fixed in `91e5546` and `a4435b4` (not reviewed again).

## Next action
Owner: decide S20 and S21, clean the Desktop checkout, then approve the merge and the push.
