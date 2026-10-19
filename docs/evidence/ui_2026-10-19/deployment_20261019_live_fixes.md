# Local website deployment: readiness live fixes and test reliability, 2026-10-19 (owner-authorized; Claude lead, Opus 5.5 medium)

**Deployed:** HEAD `ebf3592`. Its frontend contains the readiness fixes `69e9e43` and the test-config repair `8617ce6`, which
does not change the bundle. There were no newer commits on origin, and the working tree's `web/` equals HEAD. The tooling
WIP (`CLAUDE.md`, `.claude/`) is untouched.
**URL:** http://127.0.0.1:8765/
**Previous build:** `9318629`, bundle `index-DM-tknDE.js`.

## Bundle identity (build = served, sha256 compared over HTTP)
| File | sha256 |
|---|---|
| `index.html` | `ddbc78e917c43d1ad074ec91ef8062bad110d8ad2422a58508a5a5ef7ea8af4a` |
| `assets/index-D7WeKJ1c.js` | `1d45895212f15bd31779b00d47a849628a186182f29e8dbaa3d959133da2f9b6` |
| `assets/index-CPhdD_Sp.css` | `6af97dbb3e376903c12e5d45bbbe392d6d11c7a3024043210aac1a3f68466ceb` |

The browser also loaded `assets/index-D7WeKJ1c.js`.

**Rollback build (`9318629`, `index-DM-tknDE.js`, sha256 `7dcbef87…` verified):**
`C:\Users\mofah\AppData\Local\Temp\aqr_dist_rollback_9318629_20261019212131`. Copy it over `web/dist`.

## Launch configuration
The server was **not running** when this deploy started: port 8765 refused connections and no egxlab process existed,
probably because of a restart since the last deploy. It was started with the configuration recorded in
`docs/evidence/ui_2026-10-18/deployment_20261019_readiness.md`, unchanged:
`egx-py312\Scripts\python.exe -m egxlab.cli --mode real --home data/research_home_v14_eventsource_20261018 app --port 8765
--staging-home data/research_home_v11_candidate_20261016 --bridge-home data/collector_bridge_v1 --collector-root
C:/Users/mofah/Documents/ChatGPT/AQR/outputs/egx_collection_v1/data --no-browser`
- Launcher PID 30820, in a detached minimised window.
- The listening child's command line was captured and matches.
- `/api/v1/session` reports `mode=real` and home `research_home_v14_eventsource_20261018`.

## Checks
**VISUAL** (screenshots in the browser pane; Simple view at 1440x900, Candidate histories inline under Data & system).
- **Dark:**
  - A keyboard-focused row (ArrowDown) shows a clear 2px light outline (`rgb(244,244,246)`).
  - The decision cards "Not allowed" and "Blocked" show red left rules, and the blocker blocks amber ones.
  - The "Current" chips are blue (`--real`), as the review noted.
- **Light:**
  - The keyboard-focused row shows a purple 2px outline (`rgb(159,70,193)`).
  - The decision cards show red left rules (`rgb(169,51,55)`), and the blockers amber ones.
- **Superseded INFI.CA (light):** "Not decided on this copy" has a grey left rule and one explanation.
- **Mobile 375x812, Terminal Data workspace `?panel=candidates`:**
  - The INFI.CA superseded detail heading sits directly under the panel picker.
  - The rules are red and grey, and the explanation appears once.
  - The REAL badge is shown, and there is no horizontal overflow.

**STRUCTURAL** (DOM and a `scrollIntoView` spy on the live site).
- **Tokens:** `.rd-context` resolves `--t-focus` and `--t-accent` in the Simple mount; they were empty before this fix.
- **Selection on desktop:** Enter on a row gave no heading scroll while "Loading the history…" was shown. After load there
  was exactly one `H4 {block:"start"}`, with the heading top at 0.
- **Superseded copies:** COMI.CA and INFI.CA both read "decided once per security" ×1, "No admission decision was made" ×0
  and "nothing blocks it here" ×0. Each pick gave one heading scroll, with the top at 0.
- **Repeated selection on desktop:** "Back to the list" scrolled the list once. Re-picking the same copy gave one more `H4`
  scroll, with the top at 0. Typing in Find, clearing it, and a resize event gave no scroll.
- **Mobile:** pick, back, re-pick of the same copy, then another copy each gave one `H4 {block:"start"}` scroll after load,
  with the heading at the top of the panel's scroll area (y=118, below the header and picker).
- **Navigation:**
  - The Terminal workspaces switch (Market, Research, Portfolio, Data).
  - The Simple navigation has 7 items.
  - The REAL MODE banner is present in the Simple view; the sidebar "Real mode" chip shows on desktop.
  - Cash: "Record cash movement" is enabled in both the Terminal entry and the Simple Portfolio. Nothing was submitted.
- **Console:** no errors.
- **Requests:** every request during these checks was a GET. There were no layout PUTs or other writes.

**AUTOMATED ONLY** (the live site cannot exercise these without a write or data it lacks):
- a data refresh of an open detail does not re-scroll (the F1 guard test in `69e9e43`);
- unknown codes are shown verbatim;
- a recorded CONTRADICTED basis outcome;
- the error state.
Committed-tree runs: tsc 0, 308/308 tests, build OK (`docs/evidence/ui_2026-10-19/test_reliability/`).

## Preference writes (disclosed)
- **Theme:** switched Dark → Light → Dark for the checks. This is browser-local `localStorage egx-theme`, restored to `dark`.
- **Saved layouts:** no server-side writes this time.

## Remaining limitations
- The "Current" chip is blue in the Simple dark view, not the Terminal's purple. This is cosmetic.
- Overview history is not fully point-in-time (documented earlier, unchanged).
- There are no daily reports in this home, so report-dependent views show empty states.
- The build keeps its two existing warnings (chunk size, the ineffective dynamic import of `System.tsx`).
- The server process does not survive a reboot. It must be restarted with the configuration above, as happened before
  this deploy.
