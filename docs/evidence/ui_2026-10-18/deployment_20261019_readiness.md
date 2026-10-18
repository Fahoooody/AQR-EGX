# Local website deployment: data-readiness UI, 2026-10-19 (owner-authorized; Claude lead, Opus 5.5 at medium effort)

**Deployed:** the frontend of commit `9318629` (the readiness UI). Its evidence and handoff are in `4b4d6ad`, which is HEAD.
There were no newer commits on origin, and the working tree's `web/` equals `9318629`.
**URL:** http://127.0.0.1:8765/
**Previous:** `26b5c95`, bundle `index-BEtKEWGo.js` (see `deployment_20261018.md`).

## Bundle identity (build = served, sha256 compared over HTTP)
| File | sha256 |
|---|---|
| `index.html` | `1223a11ea7dacd0a8ed5f6662412998fa777d070fdc09f95c30ea355e843712b` |
| `assets/index-DM-tknDE.js` | `7dcbef876c0400b28f078b4640fc75fd2e1e695551ed28a0e6dda407a847b513` |
| `assets/index-CVAronKq.css` | `4fed2e48db163369a7e588cc8de811983a919b86ab873856b8382b09d6f50364` |

The rollback copy of the previous build (`26b5c95`) is at
`C:\Users\mofah\AppData\Local\Temp\aqr_dist_rollback_26b5c95_20261019000338` (7 files). To roll back, copy it over `web/dist`;
the server serves `web/dist`.

## Launch configuration (recorded before stopping; restarted unchanged)
`egx-py312\Scripts\python.exe -m egxlab.cli --mode real --home data/research_home_v14_eventsource_20261018 app --port 8765
--staging-home data/research_home_v11_candidate_20261016 --bridge-home data/collector_bridge_v1 --collector-root
C:/Users/mofah/Documents/ChatGPT/AQR/outputs/egx_collection_v1/data --no-browser`
- It runs as a detached minimised window, launcher PID 55172.
- `/api/v1/session` confirms `mode=real` and home `research_home_v14_eventsource_20261018`.

## Checks
**Before deploying:** I used the committed-tree checks recorded in `readiness/committed_tree_checks.log` (`git archive
9318629`): tsc 0; focused 150 passed; full 294 passed in 25 files; build OK, with no demo in `dist`. The same source was
rebuilt here, and the build succeeded with the two warnings that already existed.

**Live, desktop 1400x900, Candidate histories in the Simple view's inline section.** This avoids saved-layout writes.
- **Visual (screenshots):**
  - The loading state "Loading data readiness…" appeared, then a 7-column table with 4 histories: COMI.CA and INFI.CA, a
    Superseded and a Current copy of each.
  - The status chips are coloured (× Not allowed, × Blocked, ? Not decided on this copy).
  - The detail shows "What you can use it for", "What data this is" and "What blocks the other uses" with folded
    "Service reason (verbatim)" blocks.
  - There is no horizontal overflow.
- **Structural (DOM):**
  - Keyboard: rows have tabindex=0, ArrowDown plus Enter selected COMI.CA Current (`aria-selected=true`), and
    "Loading the history…" was shown, then the detail.
  - The two decisions are separate: close-only research is "Not allowed · 2 reasons", and recommendation admission is
    "Blocked · 7 reasons", each with its own first reason as recorded.
  - Price basis is a separate UNKNOWN field.
  - The corporate-action reason reads "An unresolved outcome is not a demonstrated inconsistency … an absent event proves
    nothing". The live data has no recorded CONTRADICTED.
  - Picking the same row again on wide screens triggers a scroll. See the limitations.

**Live, mobile 375x812, Terminal Data workspace (`?panel=candidates`, single-panel mode).**
- **Visual:**
  - The card list is clear: the selected card is highlighted, there are about 44px touch targets, and the chips are
    coloured.
  - The detail shows a red left rule on "Not allowed" and a grey one on "Not decided on this copy".
- **Structural:**
  - A `scrollIntoView` spy recorded pick A, Back, A again and B as 3 detail scrolls, all `block:"start"`. Picking the same
    candidate again works.
  - There is no horizontal overflow.
  - Five folded verbatim reason blocks are present.
- **Navigation:** Portfolio → entry shows "Record cash movement" enabled; nothing was submitted. The Research and Simple
  navigation have 7 items, and the workspaces switch.
- **Console:** no errors. Every request during these checks was a GET. The only PUTs in the log are the two layout saves
  from the previous deployment session. No data import, collection, report, eligibility change, ledger entry or
  scheduling.

**Not verified live (covered only by the automated tests in `9318629`):**
- unknown codes shown verbatim, because the live data has no unknown codes;
- a recorded CONTRADICTED basis outcome and the separate "Basis outcome" row, which the live data does not contain;
- the error state, which cannot be triggered without a failing request.

## Remaining limitations (no fixes in this deployment)
- **Simple-view inline mount: terminal colour tokens are absent.** `--t-focus` and `--t-accent` are undefined outside the
  terminal, so in the Simple view's Candidate histories the row focus ring (`table.dt tbody tr:focus-visible`) and the
  answers' coloured left rule do not show. Content and chips are unaffected, and the Terminal renders them correctly. It is
  a visual and accessibility gap in the Simple mount: define the tokens on that container, or use a fallback colour.
- **Repeated sentences.** The recommendation answer for a superseded copy ("Not decided on this copy") repeats the same
  explanation three times.
- **Wide screens:** a pick scrolls with `block:"nearest"`. Because the detail is taller than the screen, the page lands near
  the detail's bottom rather than its header. Narrow screens use `start` and are correct.
- **Earlier INFO notes still apply:**
  - per-use blocker blocks repeat with real codes;
  - unscoped `table.dt` rules;
  - the Simple intro still describes the old columns;
  - `NO_STAGED_DATA` and `NO_DATA` are mapped but never emitted.
- **Overview history is not fully point-in-time:** this is unchanged and documented.
- **Data:** there are no daily reports in this home.
