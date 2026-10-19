# The three fixes

All paths are relative to `web/` in the isolated copy (`work/web/`). Line numbers are from the delivered tree. Each issue
was reproduced first, with a test that fails on the pristine baseline sources (10 failures, `manifest/repro_baseline_readiness.txt`)
and with real-browser measurements of the before state (`manifest/browser_before_all_three.json`), then fixed.

The three defects are recorded as known limitations in `docs/evidence/ui_2026-10-18/deployment_20261019_readiness.md`
lines 70-78 of the checkout, so the report and the observed behaviour agree.

---

## Issue 1 — the panel mounts outside the terminal, where the terminal's colour tokens do not exist

**Symptom, as measured before the fix** (Simple view, dark, 1440×900): every sampled `--t-*` resolved to *nothing*
(`--t-focus`, `--t-border-strong`, `--t-accent`, `--t-panel`, `--t-text`, `--t-good`, `--t-warn`, `--t-bad`, `--t-text-3`,
`--t-accent-soft` — all empty). A keyboard-focused table row computed `outline-style: none`. A decision card computed
`border-left-style: none, border-left-width: 0px`. The selected row's background was `rgba(0,0,0,0)` with no accent bar,
and the "allowed" status pill rendered in the plain text colour `rgb(236,236,238)` instead of the semantic green.

**Root cause.** `src/terminal/readiness.css` is written once and used in two hosts. Inside the Terminal, `.term`
(`src/terminal/terminal.css`) defines the `--t-*` palette. In the Simple view the panel is mounted by
`src/pages/System.tsx` inside a plain `<div>` with no `.term` ancestor, so the tokens are undefined. Custom properties
inherit, and an unresolved `var()` inside a shorthand makes the *whole declaration* invalid at computed-value time — it
does not fall back to the previous rule. `table.dt tbody tr:focus-visible { outline: 2px solid var(--t-focus) }`
(readiness.css:67, specificity 0,2,3) therefore collapses to `outline: none` and beats the page-wide
`[tabindex]:focus-visible` rule in `src/styles.css` (0,2,0), so nothing back-fills the ring. Same mechanism for
`.rd-answer { border-left: 3px solid var(--t-border-strong) }` (readiness.css:26) and the tone overrides at lines 27-29.

**The change.**

* `src/terminal/readiness.css:103-125` — one new block, `.rd-context`, that re-points the terminal token set at the
  application's own variables (`--bg`, `--surface`, `--text`, `--accent`, `--good`, `--focus`, …), each of which already
  follows the light and dark themes. It declares **29** tokens: `readiness.css` itself reads 16 of them
  (`--t-accent, --t-accent-soft, --t-bad, --t-border, --t-border-strong, --t-divider, --t-focus, --t-good, --t-hover,
  --t-panel, --t-raise, --t-text, --t-text-2, --t-text-3, --t-text-strong, --t-warn`), and the rest of the set is declared
  because this markup also matches shared rules in `terminal.css` that read other tokens — `table.dt .up { color: var(--t-up) }`
  (terminal.css:255), `.t-chip.stage` (:123), the `.t-filter` input background `var(--t-input)` (:229) and so on. Reviewer
  note: the set is deliberately a superset; a narrower list would work today but would break when a shared rule gains a
  token. `--t-border-strong` is the only value that is not a straight alias, because the application has no equivalent: it
  is `color-mix(in srgb, var(--text-3) 55%, transparent)` — the same variable the rest of the palette already uses, so no
  new colour is invented. One extra rule, `.rd-context .dim` (line 125), covers the detail's notes and ISIN line, because
  `.dim` is otherwise coloured only inside `table.dt` (terminal.css:257).
* `src/pages/System.tsx:702` — the Simple mount gives that container its name: `<div className="rd-context" data-theme={termTheme} …>`.

**Scope discipline, as asked.** No rule was added to `.term`, to `:root`, or to any shared `table.dt` / chip / metric
selector; the patch adds no `!important`, no second palette and no `styles.css` change. Proof from the browser: in the
Terminal host the fixed tree reports `hasRdContext: false` — the new selector matches nothing there — and its ten resolved
tokens are **byte-identical** to the values measured before the fix. Because the container is also supplied by the app's
Simple mount rather than by the panel, the panel stays usable in both hosts with no host-specific branch in its own code.

**Preserved.** Palette (each host keeps its own), light and dark themes, the status words, and the two decisions rendered
separately (`Close-only research` and `Recommendation admission` are still two cards, verified in both themes and widths).
Focus remains visible without relying on colour alone: the ring is a shape (`outline: 2px solid`, `-2px` offset) and the
selected row is additionally marked by a 2px inset accent bar plus the row's existing `aria-selected`.

**Measured after the fix.** Simple host, dark: `--t-focus #f4f4f6`, `--t-good #5fcf8a`, `--t-bad #ff5d4f`, no empty token
left; the "bad" decision card computes `border-left-style: solid` in `rgb(255,93,79)` (declared 3px, computed 2.66667px at
this device-pixel ratio); selected row `rgb(42,26,32)` with `rgb(218,138,160) 2px 0 0 0 inset`; pill `rgb(95,207,138)`.
Light: `--t-focus #9f46c1`, card rule `rgb(169,51,55)`, pill `rgb(22,118,85)`, row `rgb(240,226,248)`. 375×812: zero empty
tokens, card rule solid, ring `solid 2px` on a keyboard-focused card. With **real** browser key events (Tab then Enter) the
Simple host now draws `outline: solid 2px rgb(244,244,246)` with `:focus-visible` true, where the before reading for the
same state was `none`.

---

## Issue 2 — picking a candidate at wide widths landed near the bottom of its detail

**Reproduced first.** Baseline `candidates.tsx:217-221` scrolled from the *parent*, on `[picks, narrow]`, into the wrapper
`<div ref={detailWrap}>`, with `block: narrow ? "start" : "nearest"`. Two problems: the effect fires in the same commit as
the click, while the detail still holds the loading note, and `nearest` barely moves a taller-than-viewport target.
Browser, wide 1440×900, picking the superseded `SYNTH-GAMMA.CA`: `scrolledBy: 0`, and once the answers arrived the heading
sat **587px** down a 900px viewport — below the fold, i.e. the reader was left near the bottom of a detail they had not
seen. The same code on narrow used `start`, which is why mobile worked and must not regress.

**The change.** The scroll moved into `Detail`, next to the data it depends on:

* `candidates.tsx:143-146` — `Detail` now takes `pick`, the parent's pick counter (`candidates.tsx:294`), so re-picking the
  same history after "Back to the list" counts as a new pick.
* `candidates.tsx:155-162` — a `ref` on the heading plus a `scrolledFor` ref holding the pick it has already honoured. The
  effect returns while `q.isLoading || q.error || !q.data`; otherwise it records the pick and scrolls **that** heading once.
* `candidates.tsx:176` — `<h4 ref={heading} …>` is the detail's own first line, the symbol and ISIN.
* `candidates.tsx:219-226, 290-294` — the parent's effect, its `scrolled` ref and the `detailWrap` ref are gone; the plain
  `<div>` stays so the layout is unchanged. `block` is now always `"start"`.

No timeout, no polling, no `requestAnimationFrame`, no second scroll on a later render: a re-render with the same `pick`
(typing in Find, changing Show, a resize, StrictMode's double invoke) does nothing, because `scrolledFor.current === pick`.
No keyboard focus is moved anywhere — the row keeps it.

**Measured after the fix.** Wide, first pick: exactly one `scrollIntoView` call, `{el: H4, block: "start"}`, heading at
`0`. Re-pick of the same history: one more call, heading at `0`. Find + Show changed and cleared: **0** new calls.
Real Tab-then-Enter on a row: the detail opened, heading at `0`, `document.activeElement` still the `TR` with
`:focus-visible` true. "Back to the list" still scrolls the filter row to the top (`594 → 211`). Resizing wide → 375 added
**0** calls; the next pick added exactly 1 and landed on the heading. On 375×812 all six staged histories each produced
exactly one call, `H4` `start`, `scrollTop 0 → 1601`, heading at `0` — mobile behaviour preserved and now identical in
mechanism to desktop.

---

## Issue 3 — "Not decided on this copy" said the same thing three times

**Reproduced first.** For a superseded copy (`recommendation: NOT_CANDIDATE`), the detail contained the phrase "admission
decision was made" **3 times** (measured in the browser at both 1440×900 and 375×812, and asserted in the baseline test
run): once in the status tag's own explanation, once in `RECOMMENDATION`'s `plain` sentence in
`src/terminal/readiness.ts:76-77`, and once more in a `note` prop that `ReadinessAnswers` passed for this state only, plus
a first-reason line that said it a fourth way ("No admission decision was made about this copy, so nothing blocks it
here.").

**The change.**

* `src/terminal/panels/readiness.tsx:110` — `firstReason` returns `""` for `NOT_CANDIDATE` instead of restating the
  no-decision. A superseded copy carries no recommendation blockers, so the line had nothing else to add.
* `readiness.tsx:115-124` and `149` — the `note` prop and the paragraph it rendered are removed; the caller no longer
  branches on the state. `UseAnswer` now renders title, status tag, the `plain` sentence, and the first reason when one
  exists.

**Preserved, and checked.** The sentence survives exactly once, in `readiness.ts:76-77`, where it also carries the
"not a refusal and not an approval" clause — that clause is asserted to remain. A **missing** decision still never becomes
an approval or a refusal: `status()` in `readiness.ts` is untouched, so an absent field still yields
`label: "Not recorded"`, `tone: "unknown"`, "An absent decision is not an approval", and the two cards are still rendered
separately and still distinct. **Unknown** codes are untouched: `state` and `label` remain the raw string, `tone` stays
`unknown`, the verbatim-code block still shows it, and "The service reported a decision this interface has no wording for"
still appears. Reason lists, counts ("Close-only research · 1 reason"), the `li.rd-block` blocker cards and the folded
`details.rd-raw` verbatim service text are all still rendered — verified for the superseded copy after the fix:
`saidCount: 1`, 2 cards, 1 blocker, verbatim kept.

---

## What was not changed

No backend, API, schema or contract change; no data import or collection; no eligibility or admission logic; no submission;
no research-home write; no deployment; no new feature; no change to `.term`, `styles.css`, `terminal.css`, `DTable`,
`Pane`, the `useNarrow` hook, or any other panel. The unrelated "Overview history is not fully point-in-time" limitation and
the earlier INFO notes (unscoped `table.dt` rules, the stale Simple intro text, `NO_STAGED_DATA`/`NO_DATA` mappings) were
left as found. `web/` in the original checkout is untouched.
