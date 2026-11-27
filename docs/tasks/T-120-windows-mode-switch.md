# T-120 — Switch between Real and Demo in the Windows app

Status: VERIFIED AND INSTALLED (source on task branch)
Branch: task/T-120
Writer: Codex Desktop / GPT-6
Worktree: C:/Users/mofah/Desktop/AQR-EGX-wt/T-120
Base: 29c3f88
Reviewed code: 5cef0cb3cf7a97e1ea88bed276ad755e1995d610

## Goal and scope

The owner asked to make the Windows Real mode badge switch between Real and Demo. The native window starts a separate loopback interface and a dedicated fictional home for Demo. The badge switches in both directions. Each server keeps its mode and session identity, and an unsuccessful switch returns to the prior view. Demo is seeded once in a temporary staging directory and published only after seeding completes. The Windows installer retained the older app and existing launch settings.

## Checks and review

- 33 backend checks passed on the clean code commit. [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-120/runs/20261127T205810278Z_c56d60_5cef0cb3/stamp.json>).
- 727 frontend tests passed on the clean code commit. Type checking and the production build also passed when creating the installer. [Tests](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-120/runs/20261127T205803577Z_201b8f_5cef0cb3/stamp.json>) · [Package manifest](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-120/installers/AQR-Lab-2026.11.27.2058-5cef0cb3.manifest.json>).
- Packaged WebView2 smoke test passed Real to Demo to Real, three fictional reports, reuse of the two sessions, failure when a port was occupied, restoration after an interrupted navigation, mixed-case Demo startup, preserved real-copy database bytes, preserved launch settings, and shutdown of the servers owned by the test window. [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-120/runs/20261127T210138198Z_9b636a_5cef0cb3/stamp.json>) · [Log](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-120/runs/20261127T210138198Z_9b636a_5cef0cb3/run.log>).
- Earlier smoke runs documented the missing fixture config and an interception method that did not interrupt WebView2 navigation. The passing run used copies of the two tracked config fixtures and interrupted the destination request with the browser's Fetch domain. Stamps reported an unattributed change in the external live data folder while verification used separate homes.
- Independent Codex GPT-6.2 Astra review requested changes to navigation failure and mode parsing at `9e15b74`. Both were fixed and the reviewer approved exact commit `5cef0cb3cf7a97e1ea88bed276ad755e1995d610`.

## Installed

Version `2026.11.27.2058-5cef0cb3` installed in the central AQR Windows app folder. Its executable hash matches the tested package. Desktop, Start menu and AQR folder shortcuts point to it. The previous installed window was open at update and was left available. [Install receipt](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-120/OWNER_INSTALL.json>).

## Next action

Close the existing AQR Lab window after finishing any active work. Open AQR Lab from the existing shortcut and click the mode badge. The new build's first launch and switch in the owner's actual profile are awaiting that restart.
