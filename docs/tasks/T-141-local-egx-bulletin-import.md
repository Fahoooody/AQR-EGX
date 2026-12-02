# T-141 — Local EGX bulletin import

Status: REVIEW
Writer: Codex Desktop / GPT-6, since 2026-11-30 Cairo
Worktree: C:/Users/mofah/Desktop/AQR-EGX-wt/T-141
Branch: task/T-141
Base: 5b20fcc60c2ac43a56ae3c91e219ce6208936a83
Resources: test-home
Frontend checks: not needed (local staging command).

## Goal

Import the owner's market report and insider bulletin as locally staged observations with evidence locations, reported session dates and unknown public-availability clocks.

## Scope

Editable: this record, src/egxlab/ops/egx_bulletins.py, tests/unit/test_egx_bulletins.py, task output folder. Read-only: the two owner-downloaded PDFs in Downloads. Evidence staging only, without changing the canonical app data, collector, network or publication settings. No copies of the source PDFs.

## Acceptance

- [x] Stage the observed index, market-flow, equity and insider table rows, preserving units and page/row evidence and excluding unsupported sections.
- [x] Reject unknown templates and make exact reimports idempotent.
- [x] Verify the tests and inspect the import output against the original samples.

## Owner decisions

- 2026-11-30, chat: "do the import"

## Bookkeeping-only paths

This file.

## Checks

| When (UTC) | Verdict | Tested identity | Command | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-30 20:37 | PASS | `2e26ae7`, clean | Insider PDF import rerun, already imported | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-141/runs/20261130T203721755Z_3b9812_2e26ae7e/stamp.json>) |
| 2026-11-30 20:37 | PASS | `2e26ae7`, clean | Daily PDF import rerun, already imported | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-141/runs/20261130T203708207Z_883ee1_2e26ae7e/stamp.json>) |
| 2026-11-30 20:36 | PASS | `2e26ae7`, clean | `python -m pytest tests/unit/test_egx_bulletins.py`, 9 passed | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-141/runs/20261130T203653028Z_f37f05_2e26ae7e/stamp.json>) |
| 2026-11-30 20:32 | PASS | `5b20fcc` plus in-flight importer and task record | Insider PDF first import | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-141/runs/20261130T203244005Z_8cda2b_5b20fcc6/stamp.json>) |
| 2026-11-30 20:32 | PASS | `5b20fcc` plus in-flight importer and task record | Daily PDF first import | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-141/runs/20261130T203230935Z_1f50cb_5b20fcc6/stamp.json>) |

The daily duplicate check flagged an unattributed external change in the main checkout's data directory. The command wrote only its temporary file under the explicitly selected task staging folder. The staged JSON hashes matched before and after both final reimports.

## Observations

- [Daily market report JSON](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-141/staged/2026-11-01-daily_market_report-72e43a452431a6706672504c879812be37208158b76769f73bd99c61d1dd4f0f.json>). 8 index rows, 12 market-summary rows across current and prior sessions, 32 investor-flow rows and 228 numbered equity rows (215 main and 13 SME). JSON SHA-256 `ff5108ff7d360888a9af1f7a595138d3cf37e754f096275082284822e6314e1b`.
- [Insider trades JSON](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-141/staged/2026-11-24-insider_trades-93700f240762d97a89913307f631e214627a02cd1649561c55e31ded24a588c7.json>). 27 trades across 19 reported company labels, including CIB's 1,000-share insider sale. JSON SHA-256 `e33f99eea39039f125bf4aadedb87a99ed8396b0f0c165cbf6523a5585c797dc`.
- A second PDF reader matched numeric cells in all imported tables and the insider categories and companies. Identity resolution, public availability and wider reuse remain unresolved. The daily report's special equity lists, chart-only data, debt tables, financial ratios and separate ex-deals flow panel are outside this import. The daily PDF is an EGX Information Centre report from a third-party host.

## Review

| Reviewed commit | Reviewer | Findings | Disposition |
| --- | --- | --- | --- |
| `c5941b1` | Codex subagent / GPT-6.1 Sol | Mixed-date section risk and insufficient daily-parser checks. | Fixed by section-date checks, strict continuation and targeted tests. |
| `2e26ae7` | Codex subagent / GPT-6.1 Sol | APPROVE for local staging of the supported layouts. | Final stamped tests and sample reruns PASS. |

## Next action

Use the staged files for the Market Data bulletin display task after confirming source permissions and dated security matching. Canonical admission, live app integration and automated acquisition remain open.
