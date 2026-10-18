# Readiness UI integration: worker note (egx-implementer, 2026-10-18)

Integration copy: `C:\Users\mofah\AppData\Local\Temp\qri\int` (`git archive HEAD web` at 9952934, node_modules junctioned to the repo's).
Final patch: `READINESS_INTEGRATION.patch` (13 files, +2590/-93, `web/` paths only, LF, `git apply --check` passes on a fresh `git archive HEAD web`).

## What was applied
`COMBINED_UI.patch` unchanged (not QWEN_ONLY). It applied cleanly. Then two edits of mine (below): one fix and one block of tests.

Changed files (13):
- new: `web/readiness-demo.html`, `web/src/demo/{demo.css,fixtures.ts,main.tsx,stub.ts}`, `web/src/terminal/readiness.ts`, `readiness.css`, `readiness.test.ts`, `panels/readiness.tsx`, `panels/readiness.test.tsx`
- modified: `web/src/terminal/panels/candidates.tsx`, `candidates.test.tsx`, `web/src/terminal/registry.tsx`

## Reconciliation with the usability milestone
- registry.tsx: only the `candidates` hint text changes (delivery text). Starter membership, quick-open buttons, `?panel=candidates` deep link and saved-layout restore are untouched.
- No existing test asserted the old hint; every existing test passes unchanged (usability, app, simple, modeChip, portfolioSwitch, Terminal, candidates). No assertion in an existing test was edited by me. The delivery's own edit of `candidates.test.tsx` (column indices) is part of the patch.
- Simple-view `#sys-candidates`: still mounts `CandidatesPanel` through `TermCtx` unchanged; the existing test "exposes Candidate histories in Simple-view Data & system" passes (asserts `price_candidate_v4`, still rendered). `pages/System.tsx` was not touched; its intro sentence ("lineage, raw check, overlap reconciliation and research masks") is older wording than the new panel, left as is (out of scope, harmless).
- Demo entry: `readiness-demo.html` is not a vite input; `dist/` after build contains only `index.html`, assets and favicon, and no string `readiness-demo` or `src/demo`. It is only type-checked by `tsc`.

## Verified claims (tests in `web/src/terminal/panels/readiness.test.tsx`; the "integration claim" groups are mine, the delivery's own regressions also stay)
| Claim | Test (describe > it) |
| --- | --- |
| a StrictMode blocker explanations | "integration claim a ... > gives every distinct reason across both uses exactly one full explanation, and no dangling reference" (StrictMode, two further re-renders, 3 distinct reasons, 1 shared with a reference, never "as under ;"). Delivery: "the repair pass: every reason keeps its explanation under StrictMode" (3 tests) |
| b re-pick scroll | "integration claim b > scrolls on A, back, A again, then B, back and B again, narrow, under StrictMode" (6 scrolls, all `start`); "> scrolls again after a viewport change, with the block matching the new layout". Delivery: "picking a history again still reaches its answers" (2) |
| c suitability vs admission | "integration claim c" x4 cases (SUITABLE+NOT_ADMITTED, NOT_SUITABLE+ADMITTED, SUITABLE+NOT_CANDIDATE, SUITABLE+ADMITTED): two cards, each with only its own label |
| d missing is not conflict | "integration claim d" x5 outcomes (no determination, UNRESOLVED, NO_DETERMINATION, ROUTE_INFERRED, EVENT_EVIDENCE_UNRESOLVED), absent decisions test, and a discriminating test: only a recorded CONTRADICTED reads as a contradiction |
| e UNKNOWN basis | "integration claim e" x3 (no outcome named, CONTRADICTED, UNRESOLVED): metric stays `UNKNOWN`, "Raw price basis" row never carries the outcome, "Basis outcome" is a separate row; plus the narrow card shows `basis UNKNOWN` |
| f unknown codes | "integration claim f" x2 (see fix below) |

## Findings and fixes
1. **Material (claim f): an unmapped recommendation code was shown as a lowercased stub.** `explainRecommendationReason("NEW_GATE:Needs Review 42 (x=1)")` returned title `new gate`, so everything after the colon was visible only inside the folded "Service reason (verbatim)" block, and the "First reason as recorded" line also read `new gate`. Failing test first: both claim-f tests failed (`tsx`, 2 failed / 53 passed) before the change. Fix: `readiness.ts` unmapped branch now uses `title: code`. The delivery's own unit assertion `expect(b.title).toBe("something new")` in `readiness.test.ts` ("shows a code it does not know exactly as it arrived") was updated to `"SOMETHING_NEW:detail"` (that test's name already promised "exactly as it arrived"). No other behaviour changed; unmapped research sentences were already shown whole.
2. Observation, not changed: an unmapped *decision* status (for example `SOMETHING_NEW`) is displayed as `something new` (lowercase, spaces) and the sentence says "the code is shown as it arrived". It is not verbatim. The backend can only emit mapped statuses today (table below), so this is LOW; fixing it would alter a pinned delivery test.
3. Observation: the evidence line for an unmapped reason says "The condition named by this reason no longer holds." That is a generic restatement, not an invented cause; kept.
4. Claims a, b, c, d, e held without code changes: R1 (no render-time mutation; reference decided from props), R2 (`picks` counter), and the CONTRADICTED-only wording all behave as claimed.

## Backend vocabulary (read only; `src/egxlab/staging/core.py _series_reasons`, `matrix.py usage_matrix`, `candidate_integration.py candidate_status`, `api/staging_view.py`)
Recommendation reasons (`admission_report`), as mapped by `RECOMMENDATION_REASONS`:
- emitted and mapped: `CURRENCY`, `BASIS` (both "RAW expected" and "determination ... superseded" forms), `FIELDS` (`close/volume incomplete`, `close-only (no OHLC)`), `ISSUE:<kind>@<session|->`, `CALENDAR`, `CALENDAR_UNVERIFIED`, `FUTURE_SESSION`, `STALE`, `RAW_UNVERIFIED`, `PARSE_UNVERIFIED`, `DERIVATIVE_SUPERSEDED`, `IDENTITY`, `PERMISSION`.
- mapped but never emitted for `/staging/candidates*`: `NO_STAGED_DATA` (only on matrix rows with no series; `candidate_status` keeps rows with a `series_id` only).
- emitted but unmapped: `not the ISIN's candidate series` (handled by the NOT_CANDIDATE branch: no blockers are listed, deliberately). Nothing else.

Close-only research reasons (`usage_matrix.why_close`): `current quote, not a dated history`, `superseded derivative (...)`, `basis not event-consistent on this series' own data (<basis_status|no determination>[; event-source selection <sel>])...`, `basis determination ... superseded ...`, `currency <X> (no FX or fee support)`, `raw payload not re-hashed`, `staged rows not reconciled with the app's parse ...`, `close/volume incomplete`, `<n> sessions < 120`, `ISSUE:<kind>`: all emitted and all mapped. Not emitted: none. Verified by regex against the exact backend strings.
- Not consumed by the UI (so their strings are unmapped but never read): `reasons.research_ohlc` (`no open/high/low in this source` plus the close-only list) and `reasons.execution_backtest` (`<rule> not VERIFIED`, `no raw OHLC series suitable`).

Decision codes: `research_close_only` in {`SUITABLE_LIMITED`, `NOT_SUITABLE`, `NO_DATA`}; `recommendation` in {`ADMITTED`, `NOT_ADMITTED`, `NOT_CANDIDATE`, `NO_DATA`}. Mapped: all of them. `NO_DATA` for both is mapped but never emitted to candidate histories (matrix rows without a series carry no `series_id`). Absent (history with no matrix row) maps to "Not recorded". Basis outcomes in `basis_status`: `EVENT_CONSISTENT` (no reason emitted), `CONTRADICTED`, `ROUTE_INFERRED`, `EVENT_EVIDENCE_UNRESOLVED`, `NO_DETERMINATION`, and `no determination` text when absent; only `CONTRADICTED` is treated as a mismatch, the rest are neutral (claim d). `price_basis` is a free value (`RAW`, `UNKNOWN`, others); `UNKNOWN` has a dedicated note, others display as recorded. DR-013 notice-event code was not searched for candidate vocabulary beyond the grep above: nothing in it feeds these two endpoints. Any unmapped value falls through to the verbatim path (claim f).

## Checks on the final copy (exact)
- `npx tsc --noEmit`: exit 0, no output.
- Focused vitest (readiness.test.tsx, candidates.test.tsx, terminal/readiness.test.ts, usability, app, simple, modeChip, portfolioSwitch): 8 files, 149 tests passed.
- Full `npx vitest run`: 25 files, 293 tests passed. (HEAD 185 tests / 23 files; the delivery's 2 new files add 88; my 20 claim tests are inside the readiness.test.tsx count.)
- `npm run build` (`tsc --noEmit && vite build`): exit 0; only the two pre-existing warnings (chunk > 900 kB, `System.tsx` ineffective dynamic import). Demo not in `dist`.

## Deviations and open questions
- Test-first: the claim-f failing tests were run and failed before the code change. For the `readiness.test.ts` unit assertion I edited the test and the code together before running that file; it passes now.
- Side effect: because `node_modules` is junctioned (as specified), vitest wrote its ignored cache `web/node_modules/.vite/vitest/.../results.json` in the repo's `web/node_modules`. No tracked file, source, `dist` or git state in the repo changed (`git status` shows only the pre-existing entries). Nothing was run against 127.0.0.1:8765.
- A hook asked for facts once (destructive-command gate on an `rm`); stated and retried without the `rm`.
- Open: should the unmapped decision label (finding 2) be made verbatim? Should the Simple-view intro text in `System.tsx` be refreshed to describe readiness answers? Both left to the lead.

## Round 2 (Opus review, two small fixes)
1. LOW: `readiness.ts` unmapped decision now `label: raw` (verbatim). Pinned assertions changed first and seen failing: `readiness.test.tsx` "shows an unrecognised decision as it arrived" now expects `SOMETHING_NEW` (failed against the old code), and the unit test "keeps an unrecognised decision visible instead of translating it" in `readiness.test.ts` now expects label `PARTLY_SUITABLE` (it also pinned the lowercase; it surfaced only on the focused run).
2. Test gap: the raw-check state is still rendered, in the detail's provenance block as "Raw check". Added "still shows the application's raw check state in the detail, now that the list has no such column" (asserts `Verified by this application`). No UI re-added.
3. Checks: tsc exit 0; focused 8 files / 150 tests passed; full 25 files / 294 tests passed; build exit 0 (same two warnings).
4. Patch regenerated with `git -c core.autocrlf=false diff --binary`, 13 files, 0 CR bytes; `git apply --check` passes on a fresh `git archive HEAD web`.
