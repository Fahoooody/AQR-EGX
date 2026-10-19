# Test and verification results

Every command below was run inside the isolated copy (`…\work\web`, `…\scratch\repro\web` or `…\baseline_web\web`), never in
`C:\Users\mofah\Desktop\AQR-EGX`. Raw output is kept in `manifest\`.

## Environment

| | |
|---|---|
| Host | Windows 10.0.26200 x64, Git Bash shell |
| Node used by the commands | v24.19.0 (`npm` 11.17.0) |
| React / react-dom | 19.3.0 |
| TypeScript | 5.9.3 (project `strict`, `noUnusedLocals`, `noUnusedParameters`, `noUncheckedIndexedAccess`) |
| Vite | 8.3.3 |
| Vitest | 5.0.3 with jsdom 30.1.2, @testing-library/react 16.3.3 |
| @tanstack/react-query | 5.104.1 |
| Browser for the live measurements | Chromium in the Qoder in-app browser, dev server `http://127.0.0.1:5174` started from the isolated tree |
| Dependencies | the repository's existing `node_modules`, **copied** into `work/web`; nothing was installed, no registry contacted |

## 1. The regressions were written first, and they fail on the baseline

`manifest\repro_baseline_readiness.txt` — the new tests from `src/terminal/panels/readiness.test.tsx` run against the
**pristine baseline sources** (the four files restored from `git archive d0f240e`, the test file left as delivered):

```
Test Files  1 failed (1)
Tests       10 failed | 59 passed (69)
```

What the failures cover, one or more per defect: the Simple mount does not name the token container and `--t-*` coverage is
absent (fix 1); the detail scrolls once while it still says "Loading the history…" and never once the answers exist, plus
the wide pick uses `block:"nearest"` (fix 2); the no-decision sentence appears three times and the redundant first-reason
line is present (fix 3). The assertions and the measured before-numbers are in that log and in
`manifest\browser_before_all_three.json`.

Baseline sanity, so the failures above are attributable: pristine sources **with the baseline test file** —

```
npx vitest run src/terminal/panels/readiness.test.tsx
Test Files  1 passed (1)     Tests  56 passed (56)
```

`manifest\baseline_build_and_tests.txt` (also holds the baseline `npm run build`, see §4).

## 2. The delivered tree

| Command (cwd `…\work\web`) | Result | Log |
|---|---|---|
| `npx vitest run src/terminal/panels/readiness.test.tsx` | **69 passed** (1 file), 4.2 s | §5 note below |
| `npx vitest run` (full frontend suite) | **307 passed in 25 files**, 24.6 s, exit 0 | `manifest\full_suite_final_2.txt` |
| `npx tsc --noEmit` | **exit 0**, no output | `manifest\typecheck_final_2.txt` |
| `npm run build` (`tsc --noEmit && vite build`) | **exit 0**, 204 modules, `dist/` written | `manifest\build_final.txt` |

The readiness file count went from 56 (baseline) to 69: 13 new tests, plus 3 pre-existing tests rewritten because they
asserted the defective behaviour (the wide pick's `block:"nearest"`, the two-pick sequence, and the viewport-change test).
Nothing was deleted and no test was skipped or marked `todo`.

*About the logs*: `manifest\typecheck_final.txt` is **0 bytes** — the redirect of a clean `tsc --noEmit` run (nothing on
stdout/stderr; its exit code went to the console, not the file), not a missing log. `typecheck_final_2.txt` is the re-run
with `### TSC EXIT=0` appended, and is the one §2 cites. `full_suite_final.txt` (started 18:46:57) and
`full_suite_final_2.txt` (19:15:23) are two runs of the same full suite on the fixed tree, **307 passed in 25 files** in
both; the second is the final one and carries `### EXIT=0`.

Test coverage added, by defect:

* **fix 1** — the rules named in the report really do read a terminal token; every token `readiness.css` reads is declared
  by `.rd-context`; every one of those declarations starts with `var(--` or `color-mix(in srgb, var(--`, so no new colour
  appears; `System.tsx` mounts the panel inside `className="rd-context"`; `readiness.css` contains no `.term` rule and no
  `:root {` rule. *Mechanism, not pixels: jsdom never resolves `var()`, so the visual proof is the browser table in §3.*
* **fix 2** — 0 scrolls while the detail is loading and exactly 1 on the heading with `block:"start"` once it is there; no
  scroll for Find, Show or any re-render with the same pick; exactly one scroll per pick under StrictMode with a second
  `view.again()` query update; keyboard Enter lands on the heading and leaves `document.activeElement` on the row.
* **fix 3** — the no-decision phrase appears once (was 3); "not a refusal and not an approval" survives; the fourth variant
  ("No admission decision was made about this copy…") is gone; two cards, still distinct; reason count and blocker list
  intact; the verbatim service code still reachable in `details.rd-raw`; an **unknown** code still shown verbatim with
  "No blocker is recorded for this use."; a **null** decision still "Not recorded" with "An absent decision is not an approval".

## 3. Real-browser measurements (desktop 1440×900 and mobile 375×812, dark and light, both hosts, keyboard included)

Driven through `web/readiness-verify.html`, which embeds the synthetic demo in an iframe of the **exact** width under test,
so the panel's own media query decides the layout, and mounts it two ways: inside `.term` (Terminal host) and inside
`.rd-context` the way `System.tsx` does (Simple host). Numbers in `manifest\browser_before_all_three.json` and
`manifest\browser_after_all_three.json`.

Performed, with results:

| Check | Before | After |
|---|---|---|
| Simple, dark, 1440×900 — 10 sampled `--t-*` tokens | all `(empty)` | all resolved (`--t-focus #f4f4f6`, `--t-good #5fcf8a`, …) |
| Simple, dark — focused row outline (programmatic focus, `:focus-visible` true) | `outline-style: none` | resolved ring; see the real-keyboard row below |
| Simple, dark — decision card left rule | `none / 0px` | `solid`, `rgb(255,93,79)` on the *bad* card |
| Simple, dark — selected row | `rgba(0,0,0,0)`, no shadow | `rgb(42,26,32)` + `rgb(218,138,160) 2px 0 0 0 inset` |
| Simple, dark — "allowed" status pill | `rgb(236,236,238)` (plain text colour) | `rgb(95,207,138)` (semantic) |
| Simple, **light**, 1440×900 — same four | n/a | tokens resolved to the light palette; card `rgb(169,51,55)`; pill `rgb(22,118,85)` |
| Simple, 375×812, dark **and** light | tokens empty | 0 empty tokens; card rule solid; keyboard-focused card ring `solid 2px` |
| Real browser key events (Tab then Enter), Simple, 1440×900 | — | Tab moved row 0 → row 1; Enter selected it; `:focus-visible` true with `outline: solid 2px rgb(244,244,246)`; `activeElement` stayed the `TR`; heading at viewport top (`0`) |
| Real browser key events, Terminal host, 1440×900 | ring `solid 2px rgb(244,244,246)` | **identical** — no regression |
| Terminal host, 1440×900 — 10 sampled tokens | reference values | **byte-identical to before**, and `hasRdContext: false` proves the new selector cannot match there |
| Wide pick, 1440×900 | 1 scroll fired during loading; heading `587px` down a 900px viewport; `scrolledBy 0` | exactly 1 `scrollIntoView` (`H4`, `start`), heading at `0`, `scrolledBy 594` |
| Re-pick the same history | — | one more scroll, heading at `0` |
| Find typed + Show changed + cleared (re-renders) | — | **0** new scrolls |
| "Back to the list" | — | still scrolls the filter row to the top (`594 → 211`) |
| Resize 1440 → 375 with no pick | — | **0** new scrolls; the next pick scrolls once and lands on the heading |
| All six histories picked on 375×812 | — | one scroll each (`H4`, `start`, `scrollTop 0 → 1601`), heading at `0` in all six |
| Superseded copy (`SYNTH-GAMMA.CA`), occurrences of "admission decision was made" | **3** (desktop and mobile) | **1**, in every host/theme/width checked; 2 distinct cards, 1 blocker, verbatim reason block and "not a refusal and not an approval" all still present |

Scroll calls were counted by wrapping `Element.prototype.scrollIntoView` **inside the iframe** and logging the element, the
`block` argument, the target offset and `scrollTop` before/after — not by waiting a guessed number of milliseconds.

Methodology note, kept because it changed a reading: `measure()` calls `focus()` on a row, and `focus()` scrolls its target
into view by default, which destroyed the geometry reading. One early mobile reading ("heading 1394px down") came from that
interference; `focus({preventScroll:true})` is now used and the same sequence was re-measured six times plus two clean
re-runs, all landing at `0`.

## 4. Warnings and anything unavailable — reported as asked

**Pre-existing warnings, unchanged by this work** (both appear on the **baseline** build too, `manifest\baseline_build_and_tests.txt`):

```
(!) Some chunks are larger than 900 kB after minification.
[INEFFECTIVE_DYNAMIC_IMPORT] src/pages/System.tsx is dynamically imported by src/App.tsx but also statically imported by src/terminal/panels/data.tsx, …
```

Their causes are in files this patch does not touch (`App.tsx:15` lazy import, `data.tsx:10` static import — both present at
`d0f240e`). Baseline build output `index-DM-tknDE.js` matches the bundle named in the deployment record; the fixed tree
builds `index-D7WeKJ1c.js` and `index-CPhdD_Sp.css` (181.33 kB vs 180.48 kB: the added CSS block). Vitest also prints its
own standing hint (`Isolate 25 workers … at least ~2.91s faster with isolate: false`) — project configuration, not a defect.

**Not available / not performed:**

* **Screenshots.** Only **one** image was captured — `screenshots\before_simple_dark_desktop_detail.png` (baseline sources,
  Simple host, dark, 1440×900, the superseded copy's detail). After that the in-app browser's surface reported
  `visibilityState=hidden`, and every further screenshot attempt returned `NATIVE_BROWSER_VIEWPORT_UNAVAILABLE`. All the
  after-state evidence is therefore the numeric
  `getComputedStyle` / `getBoundingClientRect` readings in `manifest\browser_after_all_three.json`, which are stronger
  evidence than pixels for these three claims anyway. No "after" screenshot is claimed.
* **The live site at `http://127.0.0.1:8765/` was never inspected**: no listener on `:8765` during this pass (`netstat`,
  0 matches), and the brief forbade deployment. The before state was instead reproduced from the committed sources the
  deployment record describes, at the same widths.
* **Real mouse/keyboard interaction inside the 375px frame after a resize**: synthetic clicks were used (React `onClick`),
  and one browser-level Enter on a narrow card did not reach the reloaded frame, so *Enter activates a card* is covered by
  the unit tests and by the fact that the card is a native `<button type="button">` that this patch does not change — not
  by a browser reading.
* **Embedding viewport**: the harness window is 510×505, so real 1440×900 and 375×812 pages were measured inside scaled
  iframes (`transform: scale()`); the iframe's own `innerHeight` is what the readings report (`viewportHeight` in the JSON).
* Unknown-code and error-state checks exist only as unit tests — real data has no unknown codes and no failing request was
  allowed, which the deployment record already says (lines 65-68).

## 5. The patch reproduces the delivered changes on a copy of your checkout

`manifest\patch_reproduction.txt` is the full log; the short version:

**The patch set was regenerated at 19:36, and the reason is worth knowing.** The first set (19:18) was built from a
`git archive … | tar -x` extract, and `tar` on this host writes CRLF, so its context lines carried a CR. Your working
tree is not uniform: `git ls-files --eol` reports `i/lf w/crlf` for `System.tsx` and `readiness.css` but
**`i/lf w/mixed`** for `readiness.test.tsx` (706 CR bytes across 972 lines). A CR-carrying patch therefore **failed
`git apply --check` in this repo** — `02-regression-tests.patch` rc=1 near line 800 — while the delivered LF-context
set is rc=0. Content is identical between the two flavors (`diff --strip-trailing-cr` shows only the four `index
<blob>..<blob>` lines); the old set is deleted.

```
target = the real repo at d0f240e (git apply --check only — writes nothing)
  01-fixes 02-regression-tests 03-verification-only all-in-one     -> rc=0 each, and rc=0 for the three at once
  the same four with --3way                                        -> rc=0
target = scratch\repro6, scratch\repro7  (byte copy of web/ from the checkout, 77 files, node_modules/dist/.vite/.vitest
excluded; put in a throwaway repo with core.autocrlf=true and committed, so its eol state is i/lf w/mixed like yours)
  repro6: git apply 01, 02, 03                                     -> rc=0
  repro7: git apply all-in-one                                     -> rc=0
  git diff --stat                                                  -> the 7 files below, 343 insertions / 55 deletions
                                                                      + ?? web/readiness-verify.html (patch 03)
  repro6 vs repro7 on those 8 files                               -> byte-identical: the two routes agree
  patched tree vs the checkout, whole tree                        -> only those 8 files differ; nothing else is touched
  patched tree vs work/web (delivered)                             -> 6 byte-identical; demo.css and readiness-verify.html
                                                                      same content, different line endings;
                                                                      diff -r --strip-trailing-cr  -> exit 0
```

That patched tree was then **run**, not only compared (in `scratch\repro7\web`, `node_modules` joined to the repo's
install for the duration): readiness suite **69 passed**; full suite **307 passed in 25 files**, rc=0;
`npx tsc --noEmit` **rc=0**; `npm run build` **rc=0** with the same two inherited warnings. Its `dist` is the delivered
`dist` — `index-D7WeKJ1c.js`, `index-CPhdD_Sp.css`, `SimplePageNav-D4aWmKCk.js`, `Research-b7lPyVm8.js`,
`Workspace-HHPHwpf3.js` all carry the same sha256; only `dist/index.html` differs, in line endings alone (16 CR bytes),
because the source `web/index.html` is LF in your checkout and CRLF in my copy.

The junction was removed link-only (`cmd /c rmdir`, never `rm -rf`, which would delete through it). After the removal
the repo install still lists the same 86 top-level entries as the copy taken from it at the start of this pass, and 5 475
files inside. One honest side effect: vitest and vite wrote their caches through that junction, so
`web/node_modules/.vite` and `.vite-temp` in the repo were refreshed at 19:45. Both live under the `web/node_modules/`
line of `.gitignore`; no package, source file or tracked path was added, removed or changed.

## 6. The original checkout is unchanged

Re-checked after all of the above, from `C:\Users\mofah\Desktop\AQR-EGX`:

```
git rev-parse HEAD                  -> d0f240ee2582aefe5e52bc81e3a0b18d070da951
git rev-parse --abbrev-ref HEAD     -> claude/egx-quant-lab-build-xrej1s
git status --porcelain              ->  M CLAUDE.md
                                      ?? .claude/hooks/  ?? .claude/settings.json
                                      ?? .claude/skills/caveman/  ?? .claude/skills/session-checkpoint/
git status --porcelain -- web       -> (empty)
grep -c rd-context web/src/pages/System.tsx            -> 0     (the fix is not in your working tree)
ls web/dist/assets/index-*.js       -> index-DM-tknDE.js        (the deployed build was never rebuilt in place)
```

Those five non-`web` entries predate this session — `CLAUDE.md` is dated 10/18 17:35 and the `.claude` entries Oct 11
to Oct 16, while this pass ran on 10/19 from ~18:18. Also re-checked directly: `web/readiness-verify.html` is absent and
`web/src/terminal/panels/readiness.tsx` is still the 308-line baseline file with its 308 CR bytes.

Same HEAD, same branch, `web/` clean, and the uncommitted tooling work still present exactly as found. What was ever
pointed at the repo is read-only: `git archive`, `diff`, `log`, `status`, `rev-parse`, `ls-files --eol`, `check-ignore`
and `git apply --check` (which validates and writes nothing — the patch itself was only ever applied inside
`scratch\repro6` and `scratch\repro7`), plus `tar` reads to make those two copies and `npm`/`vite` through a `node_modules`
junction as described above. **Nothing in `web/` was written.**
