# Independent review: Qwen readiness live fixes (01-fixes + 02-regression-tests), 2026-10-19

Reviewer: egx-reviewer (Opus 5.5, medium effort). Read-only on the repo; all runs in this folder.
Base: repo HEAD d0f240e; `git diff 9318629 HEAD -- web` empty (confirmed). Copy: `copy/web` = `git archive HEAD web` + 01 + 02,
node_modules junctioned. Baseline copy: `base/web` (unpatched). Probes: `probe/`.

## Runs (CONFIRMED)
- `git apply --check` of 01 and 02 in the real repo: OK (nothing written; `git status --short web` clean).
- Copy: `tsc --noEmit` exit 0; `readiness.test.tsx` 69 passed; `usability + readiness + simple` 3 files / 94 passed;
  `npm run build` exit 0 (two inherited warnings: chunk size, INEFFECTIVE_DYNAMIC_IMPORT); built CSS keeps `.rd-context`
  and `color-mix(...)` intact.
- Full suite in the copy: 307 tests / 25 files, but 1-2 `usability.test.tsx` tests failed on two of three runs (5 s timeouts
  / findBy miss under parallel load). The unpatched baseline (294 tests) fails the same tests the same way (2 and 1 failures
  on two runs). Pre-existing load flake, not this patch (F4).

## Mutations against readiness.test.tsx (CONFIRMED)
| Mutation | Result |
|---|---|
| M1 restore `block: "nearest"` | 8 failed |
| M2 drop `if (scrolledFor.current === pick) return;` | **0 failed (survives)** -> F1 |
| M3 remove `className="rd-context"` in System.tsx | 1 failed |
| M4 drop the loading/error/no-data guard | 10 failed |
| M5 restore the old NOT_CANDIDATE first-reason sentence | 1 failed |
| M6 drop `--t-focus` from `.rd-context` | 1 failed |
| M7 effect deps `[pick]` only | 10 failed |

## Findings
**F1 LOW, CONFIRMED - the `scrolledFor` guard is untested.** `web/src/terminal/panels/candidates.tsx:159`.
Code is correct today, but no test fails if the guard is removed. Scenario: detail open, owner confirms an Action;
`candidates.tsx:71-72` invalidates `["candidate"]`; the refetched detail differs, `q.data` changes, and without the guard the
view jumps back to the heading. Probe `probe/probe.guard.test.tsx`: passes with the guard, fails without it
(`expected [ { block: 'start' }, ... ] to have a length of 1 but got 2`). Smallest fix: add that test (pick, change the
`mocks.candidate` result, `await act(() => qc.invalidateQueries({ queryKey: ["candidate"] }))`, expect the scroll count to
stay 1). This needs a mount that exposes its QueryClient. Not a commit blocker.

**F2 INFO, PLAUSIBLE - the alias set changes more than the two named defects.** `web/src/terminal/readiness.css:113-125`.
Every terminal.css rule matching this markup now resolves: `.tw` panel background, zebra rows, selected-row bar, `.tw .btn`,
chips, `.tw h4`. Before, these declarations were invalid at computed-value time. That is the intended "terminal look in
Simple", but it is a visible change to check live in dark and light. `--t-stage`/`--t-info` -> `--real` makes the "Current"
chip blue in Simple dark (`#8fb8ff`) rather than the terminal's purple, and purple in Simple light. No new colour. Every
`--t-*` read anywhere in terminal.css + readiness.css (29) is aliased (CONFIRMED by token diff: none missing). Each target app
variable exists in styles.css and in all three simple.css palettes (dark, light, system-light).

**F3 INFO, PLAUSIBLE - wide keyboard flow.** After Enter on a wide row, the heading goes to the top and the focused row
scrolls above the viewport. `.rd-back` is `display:none` on wide (`readiness.css:70`). Arrow keys re-focus rows, and
`focus()` scrolls them back into view. The deployment record asks for this behaviour (line 77). No fix needed.

**F4 INFO, CONFIRMED - pre-existing usability flake** under the full parallel run (see Runs). Not caused by this patch.

**F5 INFO, CONFIRMED (generic browser probe, `probe/scroll.html`, headless Chrome) - `block:"start"` in a Terminal-like
nest** (`overflow:hidden` .term > groupview > `overflow:auto` .tw) moved only the inner `.tw` (74 px, clamped), and the
hidden-overflow ancestors stayed at 0. So `start` does not shift the dock chrome when the layout fits.

## Focus answers
1. Token mapping: correct semantics for dark, light and system-light Simple palettes and the classic styles.css root.
   Scoped to `.rd-context`, which only System.tsx:702 sets. No `.term`, `:root` or shared-selector change. Even inside a
   `.term` there would be no cycle, because custom properties inherit computed values. `color-mix` for `--t-border-strong`
   is acceptable: terminal.css already uses `color-mix`; in dark it lands near the terminal's `#45454c`, and in light it is
   darker than terminal `#d0d5dd`, so contrast is better. `data-theme={termTheme}` matches no rule (every theme selector is
   `:root`-keyed), so it is inert, harmless and pre-existing.
2. Scrolling: it runs only once `q.data` is rendered (M4/M7). It runs once per pick (StrictMode and `again()` test; the guard
   also covers refetch, F1). A same-id re-pick after Back scrolls again (test). A->B uncached waits for B: B's key has no
   data, so the `!q.data` guard returns. A->B cached scrolls at once. Find, filter and resize do not scroll (tests). There is
   no scroll on mount without a pick, because `sel` is set only by `pick()` (candidates.tsx:222). After an error nothing
   scrolls until a later pick has data. No extra request: the StrictMode test asserts `candidate` was called once.
   `candidateAction` is untouched.
3. Repeated sentence: NOT_CANDIDATE now shows the label "Not decided on this copy" plus `readiness.ts:76-77` ("...no
   admission decision was made about it - this is not a refusal and not an approval"), once. NOT_CANDIDATE blockers are
   always `[]` (`readiness.ts:342`), so the dropped "nothing blocks it here" lost no information. Other states keep "No
   blocker is recorded for this use." (test with an unknown code). Unrecorded states stay "" (unchanged).
4. Rewritten tests: all three only replace `nearest` with `start`. The viewport test gains a "resize alone moves nothing"
   assertion, so it is stronger. The earlier "list stays reachable on wide" intent is retired on purpose, per the deployment
   record. The StrictMode-explanation, verbatim-code, separate-decision, UNKNOWN-basis and missing-vs-contradiction tests
   are not touched by the diff. 13 new tests (5 + 4 + 4).
5. No regression: usability, simple and terminal tests pass (flake as F4). The diff touches only the 4 web files plus the
   test file. No backend, data, eligibility or financial-record change.

## Claims
| Claim | Status |
|---|---|
| 01/02 apply cleanly at d0f240e (web == 9318629) | CONFIRMED |
| tsc 0, readiness 69 passed, build OK | CONFIRMED |
| full 25 files / 307 passed | PARTLY (307 tests; 1-2 load-flaky usability tests also fail on the unpatched baseline) |
| `.rd-context` aliases every token readiness.css (and terminal.css) reads; no new colour | CONFIRMED |
| Terminal unaffected (scoped) | CONFIRMED by code (selector set only in System.tsx); live Terminal check NOT CHECKED |
| scroll after data, once per pick, re-pick works, no scroll on unrelated re-render | CONFIRMED (tests + mutations) |
| scrolledFor guard protected by tests | NOT CONFIRMED (F1) |
| NOT_CANDIDATE explained once, meaning kept, other states unchanged | CONFIRMED |
| rewritten tests do not weaken earlier guarantees | CONFIRMED |
| live browser measurements in FIXES.md | NOT CHECKED (no live site contact by rule) |

## Verdict
Commit-ready. F1 is an optional follow-up test (recommended). After deployment, do the live checks Qwen lists: Simple at
1440x900 in dark and light (ring, answer rule, heading at the top), superseded COMI.CA/INFI.CA, all requests GET, and
Terminal `?panel=candidates` at 375x812.
