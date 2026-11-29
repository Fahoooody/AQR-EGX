# T-135 — Retire Broken Legacy Sources from Official Market Snapshot & Wire Official EGX Disclosure Ledger

Status: DONE
Branch: task/T-135
Worktree: C:/Users/mofah/Desktop/AQR-EGX-wt/T-135
Writer: Antigravity / Gemini
Verified Code SHA: 5c594d9b37bd9002e6c32ce3bc76a79059f0fa5e
Verification Stamp: 20261129T163833507Z_4d90cc_5c594d9b (144 passed, 15 deselected; independent Pro run: 191 passed, 15 deselected)
Independent Review: APPROVE_WITH_MINOR (C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-135/REVIEW_5c594d9b.md)

## Goal
1. Wire the official **EGX Disclosure Recovery Ledger** (`disclosure_recovery.sqlite`) into `egxlab.market.build._document_component` (`--disclosure-home`) so `egx_documents` reports retained official EGX disclosure sightings (`OK`, `RESEARCH_ONLY`) instead of failing on the bot-checked `CIB_INDEX` annual-reports HTML page.
2. Support `--retire-components` (e.g. `yahoo_price_history,mubasher`) in `egxlab.market.build` & `scripts/Run-Market-Pipeline.ps1` so retired legacy components retain their honest underlying component states (`BLOCKED` quarantined Yahoo, `UNAVAILABLE` skipped Mubasher) without keeping official snapshot `outcome.state` / `data_status.state` stuck at `PARTIAL`.
3. Fix `-SkipMubasher` in `scripts/Run-Market-Pipeline.ps1` so skipped runs do not fall back to re-attaching old broken `mubasher_capture_*.json` files from disk.
4. Keep `config/egx_calendar.csv` honestly `UNVERIFIED` until a primary-source EGX holiday calendar document is captured and hash-verified, while checking `beta.egx.com.eg` for an official public holiday/calendar route.

## EGX Calendar Probe Findings
- Probed `https://beta.egx.com.eg/en` (`200`, `429,274` bytes, `TITLE: EGX`, 0 matching `/holiday` or `/calendar` links), `https://beta.egx.com.eg/en/Trading_Calendar.aspx` (`246` bytes, `TITLE: Request Rejected`), and `https://beta.egx.com.eg/en/official-holidays` (`246` bytes, `TITLE: Request Rejected`), alongside `T-062` / `T-095` research notes and saved `attempt_65.json` HTML.
- No bypasses were attempted. `config/egx_calendar.csv` stays honestly `UNVERIFIED` (`calendar_verified = false`).
