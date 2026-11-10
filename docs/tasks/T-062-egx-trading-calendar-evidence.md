# T-062 — EGX trading calendar 2026: evidence review and supported corrections

Status: IN_PROGRESS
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
- [ ] Every 2026 holiday row and the coverage row reviewed; findings with dated sources in the research note.
- [ ] Supported corrections applied, all UNVERIFIED with empty `primary_source`; conflicting dates as `uncertain`.
- [ ] `calendar_status` stays non-VERIFIED with exact reasons; admission still blocked.
- [ ] Tests cover normal sessions, weekend exclusions, moved holidays, unresolved dates and coverage boundaries —
  proved by verify.ps1 -Task T-062 on the calendar, admission and date-selection test files.
- [ ] Separate read-only review of the evidence and the final tested commit recorded below.

## Owner decisions
- 2026-11-10 "Update the calendar in the task worktree. Reuse AQR's existing schema, loader and confirmation
  workflow. Apply supported corrections and retain explicit uncertainty for missing or conflicting evidence. [...]
  Leave integration to the owner or named integrator." — owner, Claude Code session (side-task brief)

## Bookkeeping-only paths
This file. Every other change needs a new stamp.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |

## Log (newest first)
- 2026-11-10 03:47 Claude Code / Opus 5.5: worktree created from 2c2fa77; calendar unowned (no task file, branch or
  campaign item owns it; the campaign lists a verified calendar only as a dependency).

## Next action
Collect the dated evidence (research worker output in `outputs\tasks\T-062\research\`) and the read-only bar counts.
