# T-075 — Structured EGX News & WordPress Disclosure Intake Adapter

Status: DONE
Writer: Antigravity / Gemini 4 Hydrogen Medium (directed by Orchestrator Argon), since 2026-11-13 22:15 Cairo
Integrator: Antigravity / Orchestrator Argon & Gemini 4 Hydrogen Medium (authorized by owner 2026-11-14)
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-075   Branch: task/T-075   Base: ac91a2b8f5dfa1f1839b72576ea02af132d51bad
Resources: test-home (unit tests run 100% offline with inline synthetic fixtures)
Frontend checks: not needed (backend extract/structured intake module only)

## Goal
Build a standalone structured news and disclosure intake adapter in `src/egxlab/extract/structured.py` covering Next.js RSC flight payload parsing (EGX news/disclosures) and WordPress JSON post ingestion (`date_gmt`/`date`), satisfying all six cases documented in `NEWS_ADMISSION.md` and preserving dual evidence clocks without touching `src/egxlab/newsdoc/*` (owned by `T-037`).

## Scope
Editable:
- `docs/tasks/T-075-structured-news-intake.md`
- `src/egxlab/extract/structured.py`
- `tests/unit/test_extract_structured.py`
Read only: everything else (`src/egxlab/newsdoc/*` strictly untouched to preserve zero file overlap with active writer `T-037`).
Out of scope: modifying `newsdoc/*` or integrating into the main branch.

## Acceptance
- [x] Next.js RSC flight chunks (`self.__next_f.push([1, ...])`) reassemble cleanly and decode objects with closing braces inside string literals (`json.JSONDecoder().raw_decode`) — proved by `scripts\verify.ps1 -Task T-075` (`806bc1`).
- [x] Reordered JSON properties match by field name rather than key position — proved by `806bc1`.
- [x] Explicit timezone offsets (`Z`, `+02:00`) preserve exact UTC instants; `Africa/Cairo` attaches only to naive timestamps; dual evidence clocks (`published_at`, `fetched_at`) remain distinct and require timezone-aware `fetched_at` — proved by `806bc1`.
- [x] Invalid items (bad dates, missing IDs, empty bodies) quarantine individually without dropping valid siblings; WordPress `date_gmt` trailing `Z` normalizes cleanly; conflicting duplicate IDs quarantine both entries while identical repeats deduplicate cleanly — proved by `806bc1`.
- [x] Zero file overlap with `T-037` (`src/egxlab/newsdoc/*` untouched) and independent read-only Pro review recorded (`outputs/tasks/T-075/REVIEW_7fe4b2e.md`).

## Owner decisions
- 2026-11-13 "Advance N-01 from its latest review and ownership state. Prioritize point-in-time intake, replay and revision integrity..." while respecting active writer ownership of `T-037` on `newsdoc/*`.
- ID verification 2026-11-13: `T-075` verified free before claiming.

## Bookkeeping-only paths
This file (`docs/tasks/T-075-structured-news-intake.md`) and `outputs/tasks/T-075/REVIEW_7fe4b2e.md`. Any future change to code or tests invalidates clean-SHA stamps and requires a new verification stamp and review.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-14T01:11:06Z | PASS (58 passed — detached Batch 4 acceptance) | `f0598a4c` (`T-082-check`, `-ExpectBranch DETACHED`, merged `T-075` @ `65407a1a`, `T-080` @ `0259be92`, `T-081` @ `437a6ffc`, `T-082` @ `f0598a4c`) | `python -m pytest tests/unit/test_extract_structured.py tests/unit/test_numeric_gate.py tests/unit/test_extract_docs.py tests/unit/test_dtale_inspect.py tests/unit/test_pit_replay.py tests/invariants/test_chronological_validation.py tests/unit/test_default_suite_isolation.py -v` | `outputs/tasks/T-082/runs/20261114T011043861Z_91feb1_f0598a4c/stamp.json` |
| 2026-11-13T20:34:02Z | PASS (18 passed in 6.03s) | `7fe4b2eccd636c88d1c04b43867859d57f8554cb` (clean, 0 changed paths) | `python -m pytest tests/unit/test_extract_structured.py tests/unit/test_extract_docs.py -v` | `outputs/tasks/T-075/runs/20261113T203402952Z_806bc1_7fe4b2ec/stamp.json` |
| 2026-11-13T20:23:02Z | PASS | `ac91a2b8` + pre-commit dirty `4ceb8f` | `python -m pytest tests/unit/test_extract_structured.py tests/unit/test_extract_docs.py -v` | `outputs/tasks/T-075/runs/20261113T202302944Z_4ceb8f_ac91a2b8/stamp.json` |
| 2026-11-13T20:20:49Z | FAIL (exit 2 — reproduction before implementation) | `ac91a2b8` + dirty `437523` | `python -m pytest tests/unit/test_extract_structured.py -v` | `outputs/tasks/T-075/runs/20261113T202049291Z_437523_ac91a2b8/stamp.json` |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| `7fe4b2eccd636c88d1c04b43867859d57f8554cb` | Read-only `research` subagent (`Model: pro`, conv `b54de5e5`) | 0 blocking; 0 non-blocking defects | **APPROVED** (`outputs/tasks/T-075/REVIEW_7fe4b2e.md`) |

## Next action
Done and locally integrated into `claude/egx-quant-lab-build-xrej1s` (`65407a1a`, detached Batch 4 PASS `91feb1` at `f0598a4c`). Not pushed; keep worktrees until owner removes them.
