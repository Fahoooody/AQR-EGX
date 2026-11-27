# T-118 — Windows, calendar and missed-day verification

Status: DONE (integrated locally, detached acceptance passed)
Branch: task/T-118
Writer: Codex Desktop / GPT-6
Worktree: C:/Users/mofah/Desktop/AQR-EGX-wt/T-118
Base: fbe47ad

The owner said “Do one and two” after the reopened real-data Windows app, reviewed Windows integration, missed-day verification and annual-calendar rollover were proposed. Prepare a clean combined integration candidate for task/T-117 (includes T-112), T-113 and T-114. Keep the existing Claude changes in the main checkout intact.

Check the normal desktop/real-data entry point, combined backend and frontend verification, annual rollover and notices, and the 26 November gap. Any one-day public disclosure check must use the existing source caps and cooldown. Preserve a missed closing snapshot as unavailable. Treat daily prices, issuer disclosures and exchange notices as separate evidence.

## Results

- The repaired T-117 desktop build `02d42b3f` reopened from the Desktop shortcut in Real mode. The served Home matched the installed file. The 26 November collection case was pending with no attempt and unavailable whole-market closing snapshot.
- The reviewed combined code `ac4336a3` passed 202 backend tests, 727 frontend tests, typecheck, build, browser calendar verification, retained market and FRA notice replays, and 28/28 Windows update checks on copies. The upgraded Windows package is staged under AQR / Windows app / Installers.
- The 26 November published-history census checked 222 securities. 209 had EGX history series with no usable close on the date, and 13 had no published history series. The capped live disclosure preflight found no completed 19:30 Cairo run and attempted zero requests. The official calendar source refused access. The candidate calendar covers 2026–2027 with provisional verification.
- The main checkout still has pre-existing tracked and untracked Claude settings. The branch candidate contains no changes to either path. Independent read-only review of the combined code found no blocker. The installed app still uses T-117, which reads only its existing 2026 range.

Evidence: `C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-118/WINDOWS_AND_MISSED_DAY_ACCEPTANCE.md`.

## Next action

The combined Windows app update remains a separate deployment action. Run the capped 26 November disclosure pilot only after the normal collector finishes and the preflight allows requests.

## Owner approval

The owner replied “merge” to the request to fast-forward the existing local integration branch while preserving the two pre-existing Claude settings changes byte-for-byte. The owner named Codex Desktop as integrator for this action. Push is a separate action.

## Local integration and detached acceptance

The integration branch fast-forwarded from `fbe47ad` to `6c3887c`. The only local changes were the two authorized Claude settings files. Both kept the same Git status and SHA-256 before and after the integration. The branch was verified from the detached `T-118-check` worktree on `6c3887c`. Its code matches the independently reviewed `ac4336a3` tree.

All seven post-merge stamps passed with zero changed paths in the detached checkout. Backend 202 passed (`9066a9`), frontend 727 passed (`bb8db6`), typecheck (`2d69f0`), production build and browser calendar check (`80e60e`), retained market replay (`8d507f`), official FRA notice replay (`50f70e`) and Windows upgrade on copies 28/28 (`8fa1dc`). Some checks recorded an unattributed main-checkout data metadata change while the real app was open. The Windows upgrade kept the scheduler XML and test data identical.

The combined Windows installer remains staged. This integration did not replace the running desktop app. Nothing was pushed. Evidence: `C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-118/WINDOWS_AND_MISSED_DAY_ACCEPTANCE.md`.
