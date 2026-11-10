# T-062 — EGX trading calendar 2026: evidence review and supported corrections

Status: DONE
Writer: Claude Code / Opus 5.5, since 2026-11-10 03:47 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-062   Branch: task/T-062   Base: 2c2fa77ce71cdf1c459a38a5bfb16848f10c9ec4
Resources: test-home
Frontend checks: not needed (no web/ change)

## Goal
Re-check every 2026 row of `config/egx_calendar.csv` against dated EGX sources, apply only corrections the evidence
supports, keep explicit uncertainty where evidence is missing or conflicting, and report exactly what still blocks a
VERIFIED calendar. Side task to the completion campaign; limited to the calendar.

## Scope
Editable:
- docs/tasks/T-062-egx-trading-calendar-evidence.md (this file)
- config/egx_calendar.csv (content rows only; existing schema `kind,date,until,verification,source,note,primary_source`)
- tests/unit/test_calendar_correction_2026.py (pins the shipped calendar), tests/unit/test_calendar_evidence_2026_t062.py (new)
- docs/research/egx_calendar_evidence_review_2026-11-10.md (new)
Read only: src/ (loader `staging/core.py::EgxCalendar`, `staging/admission_evidence.py`), DR-012, every research home,
`data/verification/**`, the collector output.
Out of scope: schema or loader changes, `calendar-confirm` runs (they need LIVE or owner-captured EGX pages), any
admission or gate change, new research homes, 2027 rows.

## Evidence standard (unchanged, from `staging/admission_evidence.py` and DR-012)
- `VERIFIED`: only `confirm_calendar_row` from a LIVE capture by `egxlab rules verify-public --live`, quote verbatim
  and naming the date. The overall status is VERIFIED only when the coverage row and every holiday or
  session_confirmed row are VERIFIED with `sha256:` and no `uncertain` row remains.
- `VERIFIED_OWNER_CAPTURE`: research only, from a page the owner saved from an egx.com.eg host.
- An agent can produce neither. Press reports, government decrees, aggregators and bar presence/absence are leads:
  they can justify an UNVERIFIED content correction or an `uncertain` row, never a verification.

## Acceptance
- [x] Every 2026 holiday row and the coverage row reviewed; findings with dated sources in the research note.
- [x] Supported corrections applied, all UNVERIFIED with empty `primary_source`; conflicting dates as `uncertain`.
- [x] `calendar_status` stays non-VERIFIED with exact reasons; admission still blocked.
- [x] Tests cover normal sessions, weekend exclusions, moved holidays, unresolved dates and coverage boundaries —
  proved by verify.ps1 -Task T-062 on the calendar, admission and date-selection test files.
- [x] Separate read-only review of the evidence and the final tested commit recorded below.

## Owner decisions
- 2026-11-10 "Update the calendar in the task worktree. Reuse AQR's existing schema, loader and confirmation
  workflow. Apply supported corrections and retain explicit uncertainty for missing or conflicting evidence. [...]
  Leave integration to the owner or named integrator." — owner, Claude Code session (side-task brief)
- 2026-11-10 "Yes, integrate both" (owner, Claude Code session, answering "Shall I integrate T-063 and T-062 first,
  then build the run-pinning view?"): Claude Code / Opus 5.5 is the integrator; merge task/T-062 (reviewed code
  commit 4018933) into claude/egx-quant-lab-build-xrej1s locally. No push.

## Bookkeeping-only paths
This file. Every other change needs a new stamp.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-10 17:09 | PASS (detached acceptance on the integrated head): 41 passed | 252571d, detached check worktree T-063-check, -ExpectBranch DETACHED | python -m pytest tests/unit/test_calendar_evidence_2026_t062.py tests/unit/test_calendar_correction_2026.py tests/unit/test_admission_evidence.py tests/unit/test_staging_core.py tests/unit/test_snapshot_session_evidence.py -q -p no:cacheprovider | d1a22c (`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-062\runs\20261110T170935863Z_d1a22c_252571d0`) |
| 2026-11-10 17:05-18:38 | PASS (detached acceptance on the integrated head): full pytest 4784 (0 failed, 19 skipped) | 252571d (T-062 merge 2401c5d + T-063 merge 252571d), detached check worktree T-063-check, -ExpectBranch DETACHED | python -m pytest -q -p no:cacheprovider | d0768f (`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-063\runs\20261110T170502489Z_d0768f_252571d0`) (filed under T-063; covers this task's tests too) |
| 2026-11-10T02:23Z | PASS (FINAL, 932: 929 passed, 3 skipped) | HEAD 4018933 + 0 changed paths | `python -m pytest tests/unit/test_calendar_evidence_2026_t062.py tests/unit/test_calendar_correction_2026.py tests/unit/test_admission_evidence.py tests/unit/test_staging_core.py tests/unit/test_snapshot_session_evidence.py tests/unit/test_collection_adapter.py tests/unit/test_price_candidate_adapter.py tests/unit/test_price_candidate_integration.py tests/unit/test_candidate_integration.py tests/unit/test_staging_pilot.py tests/unit/test_ca_notice.py tests/unit/test_owner_capture.py tests/invariants -q` | C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-062\runs\20261110T022314457Z_3ff835_4018933f |
| 2026-11-10T02:10Z | PASS (932: 929 passed, 3 skipped) | HEAD 460449e + 0 changed paths | same | C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-062\runs\20261110T021017429Z_d474a5_460449e3 |
| 2026-11-10T02:01Z | PASS | 2c2fa77 + uncommitted T-062 changes | same | C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-062\runs\20261110T020112377Z_5c9bc3_2c2fa77c |
| 2026-11-10T01:57Z | PASS (12) | 2c2fa77 + uncommitted | `python -m pytest tests/unit/test_calendar_evidence_2026_t062.py tests/unit/test_calendar_correction_2026.py -q` | C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-062\runs\20261110T015727773Z_1ea87c_2c2fa77c |
| 2026-11-10T01:51Z | PASS (baseline, before edits) | 2c2fa77 clean | calendar/admission/staging subset | C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-062\runs\20261110T015140082Z_4f84d8_2c2fa77c |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-11-10 | EGX robots.txt connection reset (01:47:45Z); no EGX page fetched | Sonnet research worker | outputs\tasks\T-062\research\INDEX.csv |
| 2026-11-10 | 20 captures re-hashed by the lead, all match INDEX.csv; decisive notice sentences read in page text | Claude Code / Opus 5.5 | outputs\tasks\T-062\research\captures\ |
| 2026-11-10 | Bars (v14 copy, 89 ISINs, to 2026-10-14): 0 on all 18 holidays; sessions >=84/89 | Claude Code / Opus 5.5 | outputs\tasks\T-062\research\bars\bars2026_v14.csv |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| 460449e | Claude Code subagent egx-code-reviewer / Sonnet (requested sonnet) | ACCEPT_WITH_NOTES; no HIGH; MEDIUM: 28 Apr report uncaptured, source URLs only outside repo; LOW: loose bar wording, no DST-transition-day probe, tzdata unpinned, scheduled-vs-confirmed prose only, verbatim uncheckable, task tables empty | MEDIUMs and bar wording fixed in 4018933; tzdata/DST-day probe left as LOW (not in calendar scope); tables filled here. Record outputs\tasks\T-062\review\REVIEW.md |
| 4018933 | same reviewer / Sonnet (confirmation) | ACCEPT: diff only the research note; 20 URLs and prefixes match INDEX.csv; bar claim matches | none needed |

## Log (newest first)
- 2026-11-10 Claude Code / Opus 5.5: owner authorised integration (c291395); merged as 2401c5d (files identical to reviewed
  4018933 outside docs/tasks); detached acceptance PASS on the integrated head 252571d (subset d1a22c, full pytest
  d0768f); status DONE. Calendar status remains UNVERIFIED. Not pushed.
- 2026-11-10 04:25 Claude Code / Opus 5.5: FINAL PASS on 4018933, review ACCEPT; status REVIEW. Calendar status remains UNVERIFIED (not VERIFIED).
- 2026-11-10 03:47 Claude Code / Opus 5.5: worktree created from 2c2fa77; calendar unowned (no task file, branch or
  campaign item owns it; the campaign lists a verified calendar only as a dependency).

## Next action
Owner: decide whether to remove the T-062 worktree (branch task/T-062 stays). No push without approval.
