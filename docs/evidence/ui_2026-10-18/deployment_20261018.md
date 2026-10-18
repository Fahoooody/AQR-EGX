# Local website deployment, 2026-10-18 (owner-authorized; Claude lead, Opus 5.5 at medium effort)

**Deployed:** commit `26b5c95` on branch `claude/egx-quant-lab-build-xrej1s`, in sync with origin; no newer commits.
**URL:** http://127.0.0.1:8765/

## Bundle identity
- `web/dist/index.html` sha256 `995e868afd62fb229e85844f8618c7ac83c4715254544a8ad7a14d8fc1135a12`.
- `web/dist/assets/index-BEtKEWGo.js` sha256 `4d495ebc26f97c6725770bc9d025207399cc9f3bc6a51e5c547ed58d2aabdefe`.
- The bundle served by the running site is byte-identical to the build (sha256 compared over HTTP).
- Built with `npm --prefix web run build` from a `web/` tree identical to `26b5c95`. A second build gave the same hash, so the
  build is deterministic.
- An earlier copy of the same build was deployed minutes earlier on the owner's "start website" request. It replaced the
  17 Oct build, which was served before that.

## Launch configuration (recorded before stopping; restarted unchanged)
```
C:\Users\mofah\AppData\Local\egx-py312\Scripts\python.exe -m egxlab.cli --mode real
  --home C:/Users/mofah/Desktop/AQR-EGX/data/research_home_v14_eventsource_20261018 app --port 8765
  --staging-home C:/Users/mofah/Desktop/AQR-EGX/data/research_home_v11_candidate_20261016
  --bridge-home C:/Users/mofah/Desktop/AQR-EGX/data/collector_bridge_v1
  --collector-root C:/Users/mofah/Documents/ChatGPT/AQR/outputs/egx_collection_v1/data --no-browser
```
- It runs detached in a minimised window: launcher PID 40916, with a uv-python child listening on 127.0.0.1:8765. Close
  that window to stop it.
- `/api/v1/session` confirms `mode: real` and home `research_home_v14_eventsource_20261018`.
- Rollback copy of the previous `web/dist`: `%LOCALAPPDATA%\Temp\agd\dist_backup` (temporary).

## Checks
- **Before the build:** on a `git archive 26b5c95` copy, `tsc --noEmit` exit 0, and focused vitest (usability, app, simple,
  modeChip, portfolioSwitch) passed 5 files / 33 tests. The broader suite was not rerun: the latest committed-tree run is
  185/185, from the follow-up session.
- **Live site, desktop 1400x900:**
  - **Terminal:** the zero-report empty states show quick-open buttons (Record cash / ledger, Quant workbench, Candidate
    histories). Add panel lists Candidate histories, Quant workbench and ML workbench; the menu was opened and closed
    without adding. Market, Research, Data and Portfolio workspaces all switch. The entry panel defaults to Cash, and
    "Record cash movement" is enabled; nothing was submitted.
  - **REAL mode:** the top bar shows "REAL · suggestions only". The ML panel reads "The ML workbench is not available", with
    no build, run or tune actions.
  - **Simple view:** the sidebar chip shows "Real mode" and the REAL MODE banner is present. The zero-report links work.
    Research `#rs-workbenches` carries the catalogue-accurate descriptions and the "Restricted in REAL mode" badge; the
    inline ML shows "not available". System has `#sys-candidates`. The Portfolio cash form is available.
  - **Keyboard:** tabbing shows a 2px focus-visible outline. A page change moves focus to `<main id=main>` and scrolls to
    the top.
- **Live site, mobile 375x812:**
  - Simple view has a fixed bottom navigation (5 items), no horizontal scroll, and the REAL banner and empty state.
  - The Terminal's narrow single-panel picker follows `?panel=` for Candidate histories, Quant and ML, and lists
    Record an entry.
  - The Candidate histories table loads, showing the COMI.CA v4 candidate as RESEARCH_ONLY with price basis UNKNOWN.
  - The Cash form is available and the Quant workbench loads.
- **Browser console:** no errors.
- **Requests:** all GET, except two `PUT /api/v1/layouts/{term-research,term-portfolio}` (see below). There were no
  ledger, record, ML, quant or candidate writes.

## Side effect of the checks (UI preferences only)
The desktop deep-link checks (`?ws=research&panel=ml`, `?ws=portfolio&panel=entry`) autosaved two Terminal layouts into the
real home's `ui/layouts-real.json`, as the app does by design:
- `term-research`: strategies, gates, library, campaigns, quant, ml;
- `term-portfolio`: holdings, proposal, equity, ledger, entry.

Before this, these workspaces appear to have had no saved layout (market and data still have `layout: null`). The saved
contents are the starter panels; the requested panel is already among them. They are preferences, never financial records.
The API has no delete endpoint, and the file was not edited by hand (it is a protected home). "Reset layout" in each
workspace puts back the starter layout.

## Remaining issues and limitations
- **Overview history is not fully point-in-time.** The selected report's own point is preserved, but earlier points come
  from the history endpoint's newest report per session, which can include reports re-issued later. This is documented in
  `docs/APP.md` (26b5c95). No engine repair is part of this deployment.
- There are currently no daily reports in this home, so report-dependent views show their empty states.
- The Qwen readiness UI is not integrated. Owner tooling WIP (`CLAUDE.md`, `.claude/`) stays uncommitted.
- Build warnings (chunk size, the ineffective dynamic import of `System.tsx`) existed before this deployment.
- The screenshot tool timed out while the app window was hidden, so the visual checks used the DOM, text and
  accessibility tree.
