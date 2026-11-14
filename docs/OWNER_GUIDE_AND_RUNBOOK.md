# AQR Lab (EGX Quant Lab) — Owner Guide & Operational Runbook

**Status:** Usable research software guide (manual decision-support only; AQR Lab never places orders, never holds broker credentials, and does not constitute investment advice or a validated real-investment system).

---

## 1. Launch and Modes

### Browser Interface (Default Desktop & Mobile-Responsive UI)
- **Desktop shortcut (recommended once created):**
  - Demo mode shortcut: `powershell -NoProfile -ExecutionPolicy Bypass -File scripts\install_app_shortcut.ps1`
  - Real research mode shortcut: `powershell -NoProfile -ExecutionPolicy Bypass -File scripts\install_app_shortcut.ps1 -Mode real`
- **Command-line launcher (`scripts\egx_app.cmd` / `scripts\egx_app.ps1`):**
  - Demo mode: `scripts\egx_app.cmd -Mode demo`
  - Real mode (with separate review staging home, collector bridge, and read-only collector folder):
    `scripts\egx_app.cmd -Mode real -HomeDir <your_real_home> -StagingHome data\review_expansion_v1 -BridgeHome data\collector_bridge_v1`
  - Direct Python launch (`127.0.0.1` loopback only): `egxlab app --mode demo --port 8765` or `egxlab --mode real --home <your_real_home> app --staging-home <review_home> --bridge-home <bridge_home> --collector-root <collector_dir>`
- **Legacy Streamlit dashboard (secondary):** `scripts\dashboard.cmd`
- **DEMO vs REAL isolation:** Demo mode strictly uses synthetic fixtures and refuses `--staging-home` / `--bridge-home`. Real mode reads the designated `--home` without synthesizing missing market prices or corporate actions.

### Daily & Research CLI Commands
- Inspect machine environment (no private info): `egxlab env`
- Replay deterministic demo home: `egxlab --mode demo --home <demo_home> demo --replay 60`
- Run idempotent real daily pipeline: `egxlab --mode real --home <real_home> daily`
- Assemble market snapshot for UI inspection: `egxlab market build --collector-root <collector_dir>`
- Score matured forward forecasts: `egxlab --mode real --home <real_home> outcomes`
- Launch isolated quant workbench runs: `egxlab quant engines` / `egxlab quant list`
- Query governed local document library: `egxlab library list` / `egxlab library verify`
- Run rule evidence checks: `egxlab rules verify-public` and `egxlab rules confirm`
- Inspect research discovery queue: `egxlab discover --help`

---

## 2. Permitted Workflows vs Blocked Inputs

- **Allowed research-only views:** Staged closing histories (`--staging-home`), candidate price histories, and collector bridge diagnostics can be inspected in Data & system, search (`/` or `Ctrl+K`), Chart, and Company panels under explicit `RESEARCH_ONLY` and `Price basis UNKNOWN` labels (close-only; no OHLC candles).
- **Blocked from recommendations and live reports:** Staged/unverified series, unconfirmed OCR/model-extracted numbers without source anchor and independent second check (`SECOND_CHECK_REQUIRED`), and securities lacking current admitted prices or unresolved corporate-action terms abstain automatically (`ABSTAIN` / `VALUATION_UNAVAILABLE`). Never substitute `0` or forward-fill missing values.
- **Short selling boundary:** Production execution and `docs/WORKER_RULES.md` Rule 7 enforce long-only behavior today. Any future competition short-selling research requires an explicit Rule 7 amendment plus explicit borrow availability, cost, constraint, and cover handling.

---

## 3. Records, Exports, Backup and Restore

- **Manual ledger / portfolio entries (ACTUAL lane):**
  - Record trade fill: `egxlab --mode real --home <real_home> fill BUY <security_id> --date YYYY-MM-DD --qty <q> --price <p> --fees <f>`
  - Record cash movement: `egxlab --mode real --home <real_home> cash DEPOSIT --date YYYY-MM-DD --amount <a>`
  - Append reversal correction (never overwrites history): `egxlab --mode real --home <real_home> correct <event_id> --date YYYY-MM-DD --reason "<reason>"`
  - Import CSV with provenance sidecar: `egxlab --mode real --home <real_home> import <csv_path> --kind ledger`
- **Verify chain and report reproduction:**
  `egxlab --mode real --home <real_home> verify --report-id <id> --json <report_json>`
- **Backup & isolated restore:**
  - Create coherent snapshot + SQLite `PRAGMA integrity_check` + manifest hashes: `egxlab --mode real --home <real_home> backup --dest <external_backup_dir>`
  - Restore ONLY into an empty directory and verify hashes/integrity: `egxlab restore <backup_dir> <empty_restore_dir>`
  - Keep a copy of `<home>/checkpoints.jsonl` off the primary machine (external drive or encrypted restic repo).

---

## 4. Interrupted Run Recovery and Stopping Services

- **Stopping the UI server:** Closing the browser tab leaves the local server running. Close the launcher console window or press `Ctrl+C` in the terminal running `egxlab app`.
- **Same-run crash recovery (OS file lock):** `egxlab` holds an OS exclusive file lock (`<db>.writer.lock`). If a daily run crashes mid-execution, re-running `egxlab --mode real --home <real_home> daily` (or `egxlab scheduled`) safely resumes/recovers without corrupting completed reports or deleting active locks.
- **Verification & pilot suites:**
  - Windows installation self-check: `powershell -ExecutionPolicy Bypass -File scripts\windows_verify.ps1 -TestScheduler` (runs `egxlab selfcheck` and `egxlab verify-scheduled`)
  - Controlled real-data pilot: `powershell -ExecutionPolicy Bypass -File scripts\windows_pilot.ps1 -PilotDir <pilot_dir>`
  - Task-level stamped verification harness: `powershell -ExecutionPolicy Bypass -File scripts\verify.ps1 -Task T-XXX -CommandLine "..."`
  - Daily collector pipeline & Task Scheduler registration: `scripts\Run-Market-Pipeline.ps1` and `scripts\schedule_daily.ps1`

---

## 5. Packaging, Device and Signing Prerequisites

Current repository deliverables provide a local Python + static React web bundle (`web/dist` served on `127.0.0.1`) rather than signed native installers. Toolchain inventory verified on this Windows machine:

| Target | Required Toolchain / Signing Prerequisites | Current Host Status |
| --- | --- | --- |
| **Local Web + Python (PC)** | Python 3.12 (`C:\Users\mofah\AppData\Local\egx-py312`), `uv`, Node.js + `npm` (`npm ci` + `npm run build` for `web/dist`), Desktop `.lnk` via `scripts\install_app_shortcut.ps1` | **Ready on host** (`uv`, `node`, `npm` installed; Windows Smart App Control requires approved Python interpreter config in `config/launcher.local.env`) |
| **Windows Standalone Installer (`.exe` / `.msi`)** | PyInstaller + Inno Setup (`iscc`) or NSIS (`makensis`) + EV/OV Authenticode code-signing certificate | **Not installed on host** (`pyinstaller`, `iscc`, `makensis` all absent from PATH; signing cert not provisioned) |
| **Android Package (`.apk` / `.aab`)** | Flutter SDK / Android SDK + JDK + `adb` + Capacitor/native wrapper project + Android release keystore (`keytool` / `apksigner`) | **Not installed on host** (`flutter`, `android`, `adb` absent; no mobile wrapper project in repo) |
| **iOS Package (`.ipa`)** | macOS build host + Xcode + Apple Developer Program account + Provisioning Profile & Distribution Certificate | **Blocked on Windows host** (cannot build or sign iOS binaries without macOS + Xcode) |
