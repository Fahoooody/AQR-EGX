# Review: Vitest worker cap (`test.maxWorkers: "50%"`) for usability.test.tsx timeouts

Reviewer: egx-reviewer (Opus 5.5, medium effort), 2026-10-19. Scope: proposed patch
`outputs/test_reliability_20261019/VITEST_WORKERS.patch` against HEAD 436247e. No repository writes; all runs in this
folder (copies `436247e/` and `9318629_parent/` = 9952934, node_modules junctioned, `cacheDir` redirected to
`./.vitecache` in the copies so nothing was written into the live repo's node_modules).

## Verdict
The diagnosis holds: the cause is CPU contention, not a defect in the tests. `maxWorkers: "50%"` is correct and
justified (8 equals the 8 physical cores; suite time is no worse). But on its own it **does not remove the risk**. It
cut my slowest heavy test only from 3.8 s to 3.5 s, and in the lead's runs the slowest stayed at 3.5-4.2 s. Load from
outside Vitest (the live site, the browser, the collector task) is what produced the 5.2-5.7 s failures, and no worker
cap can control that. **Commit-ready as a partial fix.** Recommended: commit it together with one per-test timeout,
set from the evidence, on the named full-App integration tests (finding F1).

## Findings

### F1 MEDIUM: the cap alone leaves about 0.8-1.5 s of margin against external load (CONFIRMED)
`web/vite.config.ts:11` (patched line). My measurements (436247e, full suite, verbose reporter):

| Run | Daily/Market | Data layout | Research layout | Deep-link | Suite |
|---|---|---|---|---|---|
| default #1 | 3215 | 3633 | 1313 | 2271 | 24.25 s |
| default #2 | 3374 | 3814 | 1124 | 2086 | 24.22 s |
| 50% #1 | 2070 | 3208 | 1920 | 3536 | 23.03 s |
| 50% #2 | 1796 | 2805 | 1792 | 3405 | 21.24 s |
| file alone #1 / #2 | 1031 / 1648 | 1310 / 1544 | 798 / 931 | 1751 / 1895 | 10.0 / 11.3 s |

With the cap, the cost moved between tests: the Data and Daily tests got faster and the deep-link and Research tests
got slower. The maximum improved only about 0.3 s in my runs and about 0.5 s in the lead's runs (default 4.57-4.69 s,
then 3.5-4.2 s). Scenario: the owner runs the suite while the live site, a browser and the collector's scheduled task
are using CPU. The deep-link test at about 3.5-4.2 s plus about 1 s of external contention exceeds 5000 ms, and the run
fails again with the same symptom.

Smallest fix, added to the cap and not instead of it: give only the five full-App tests in `web/src/usability.test.tsx`
an explicit timeout, e.g. `const FULL_APP_TIMEOUT = 15_000; // alone 1.0-2.5 s; full suite up to 4.7 s (evidence
test_reliability_20261019)`, passed as the third argument of `it(...)` for the Daily/Market, Data layout, Research
layout, deep-link and Simple-view Portfolio tests.

Why this does not hide functional regressions:
- Every `findBy*` / `waitFor` keeps its own 1000 ms wait, so a missing element or a hang still fails within about 1 s
  of the step that broke.
- The test timeout only bounds the total of 6-10 sequential full mounts in StrictMode. It would hide only a 3x slowdown
  of jsdom rendering, and these are not performance tests.
- No assertion changes and nothing is skipped or retried.

Options weighed:
- Fixed `maxWorkers: 8`: worse than "50%", because it oversubscribes smaller machines.
- `maxWorkers: 4` / "25%": slowest test 2.0-3.2 s, but the suite takes 30-43 s, and the risk from external load
  remains.
- `fileParallelism: false`: the suite runs serially, much slower, for no benefit over a timeout.
- Splitting the deep-link test: this would weaken its continuity assertion (the outgoing dock is never called across
  one navigation sequence), so it is not recommended.

### F2 LOW: the failure itself is not captured in the evidence (CONFIRMED by reading the logs)
None of the 11 logs in `test_reliability_20261019/` contains a FAIL or "Test timed out". Every run passed, and the
maximum logged is 4693 ms (`base.full.log`). The 5.2-5.7 s failures are reported, not evidenced. The diagnosis
therefore rests on durations rising with worker count, which is consistent but indirect. Fix: in WORKER_NOTE.md, state
that the failures were observed but no log was kept (or attach the log if it exists).

### F3 INFO: no cleanup, timer, request, or shared-state cause found (CONFIRMED)
- Per-phase timing of the deep-link test, alone: 134-327 / 300-614 / 550-633 / 431-520 / 225-251 / 65-83 ms, with
  cleanup at about 42 ms.
- Full suite at 50%: 212-229 / 574-618 / 929-1055 / 828-980 / 459-547 / 148-155 ms.
- Every phase grows in proportion to contention. No phase sits at about 1000 ms (an exhausted `findBy`) or at about
  800 ms (waiting for the layout debounce). The Data test flushes its save with an explicit `cleanup()` (10 ms phase)
  rather than waiting for the timer.
- Leak probe after each `cleanup()`: `mediaListeners=0`, `document.body.children=0` for all 11 tests.
- A test run alone is slower than the same test inside the file (deep-link 2351 ms alone vs 1751-1895 ms in the file;
  Data 2170 vs 1310-1544 ms). So nothing accumulates across tests; the extra cost of a cold run is the transform and
  lazy-chunk import (`App.tsx:14-16` lazy pages).
- Each test gets a new QueryClient. The 60 s `refetchInterval` (`App.tsx:112`, `data.tsx:21`, `System.tsx:610`) stops
  when the component unmounts. `Terminal.tsx:161-164` clears the 800 ms debounce and saves synchronously on unmount.
  `beforeEach` resets all hoisted state, the journal store and the entry state, and `afterEach` restores the spies.
- No act or unhandled-rejection warnings.

### F4 INFO: the readiness integration made the Data test moderately heavier; it does not hang (CONFIRMED)
`usability.test.tsx` is byte-identical between 9952934 (parent of 9318629) and 436247e. `candidates` was already in the
Data starter layout; 9318629 only changed its hint and made the panel heavier.

| Revision | Data layout test, file alone | Data layout test, full default suite |
|---|---|---|
| 9952934 | 1282-1333 ms | 2729 ms (185 tests) |
| 436247e | 1310-1544 ms | 3633-3814 ms (308 tests) |

So the test costs about +10-15 % in isolation. The larger cost in the full suite comes mostly from the 123 additional
tests and files competing for CPU. This is not a regression to fix, but it is part of why the margin shrank.

### F5 INFO, optional, not required: cheaper first test
The first test in the file absorbs the cold lazy-page import (1.0 s alone, 3.2-3.4 s at default workers). A
`beforeAll` that pre-imports `./pages/Workspace`, `./pages/Research` and `./pages/System` would move that cost under
the 10 s hook timeout. `React.lazy` still suspends, so the assertions are unchanged. It is not needed if F1 is applied.

## Claims
| Claim | Status |
|---|---|
| Cause is CPU contention from about 15 jsdom fork workers | CONFIRMED (durations scale with workers; 16 logical / 8 physical cores; default = 15) |
| No leaks or hidden waits; the only timers are the 800 ms debounce flushed on unmount and 60 s refetch | CONFIRMED (code read, phase timing, leak probe). Also present: `Workspace.tsx:159` 1200 ms debounce (cleared on unmount; not on the Terminal path) and `pendingJournal.ts` IndexedDB timeouts (the tests use MemoryJournal) |
| Alone 1.0-2.5 s, same in d0f240e and 436247e | CONFIRMED for 436247e (0.8-2.35 s); not rerun on d0f240e. 9952934 measured instead: same range |
| Default workers 4.4-4.7 s | CONFIRMED from logs (4572-4693 ms). My default runs peaked at 3.8 s, so the result depends on machine load |
| maxWorkers=8 slowest 3.5-4.2 s; =4 slowest 2.5-3.2 s | CONFIRMED from logs (final.w8 3.17 s is outside the stated range but better); mine at 50% 3.4-3.5 s |
| Vitest 5.0.3 honours "50%" and it does not change semantics, environment or isolation | CONFIRMED: `createVitest` gives maxWorkers undefined→8, isolate=true, pool=forks, testTimeout=5000, env=node either way; `getWorkersCountByPercentage` = round(0.5 × availableParallelism). CLI `--maxWorkers` and env `VITEST_MAX_WORKERS` still override it |
| The repair alone is adequate | PARTLY: it is correct and helps, but it leaves about 1 s of margin (F1) |
| Does not hide a real regression | CONFIRMED: no test or assertion changes; the readiness cost is moderate (F4) |
