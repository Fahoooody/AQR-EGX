# Worker note: F1 regression test (Sonnet 5.5, 2026-10-19)

Scope: isolated copy `C:\Users\mofah\AppData\Local\Temp\qlf\int\web` only. Main repo untouched (read only `git archive`/`cat-file`). No production code changed.

Test added to `web/src/terminal/panels/readiness.test.tsx`:
"the repair pass: picking a history again still reaches its answers > does not scroll again when the open detail is refetched with changed data".
Helper change: `mount()` now also returns `qc` (the QueryClient); `act` added to the testing-library import.

Mutation: removing `if (scrolledFor.current === pick) return;` makes only the new test fail ("expected vi.fn() to be called 1 times, but got 2 times"; 1 failed, 69 passed). candidates.tsx restored; sha256 before and after identical (e3e63e97...1de2).

Checks on the copy: tsc --noEmit clean; readiness.test.tsx 70/70; full vitest 25 files / 308 tests passed (first run, no usability timeout); npm run build OK.

Patch: READINESS_LIVE_FIXES.patch, 5 files, +303/-34, LF, 0 CR bytes (Python count). `git apply --check` passes on a fresh `git -c core.autocrlf=false archive HEAD web` copy.
Caveat: plain `git archive HEAD web` on this machine yields CRLF files (autocrlf=true); apply with autocrlf=false archive, or normalise line endings.
