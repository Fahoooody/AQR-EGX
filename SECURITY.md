# Security Policy & Operational Boundaries

## Security Model

EGX Quant Lab (`egxlab`) is a **local-first research and decision-support application**.

1. **No Autonomous Order Execution or Broker Credentials**
   - EGX Quant Lab never executes live trades, connects to brokerage order-routing APIs, or stores brokerage credentials.
   - All portfolio fills, cash movements, and corporate-action decisions are entered and confirmed manually by the owner.

2. **Loopback Binding & CSRF Protection**
   - The Starlette web/API server (`egxlab app`) binds strictly to loopback (`127.0.0.1`), enforcing origin checks (`allowed_origins`) and per-session `x-egx-session` tokens on all mutating `POST` routes (including `/api/v1/agent/chat` and `/api/v1/agent/reset`).
   - State-mutating collection actions in Hydrogen (`disclosures_catchup`, `eodhd_capture`, `eodhd_splits`) fail closed in `demo` mode, default to `dry_run=true`, and require explicit user confirmation (`confirm_live_quota=true`) before spending daily external quota.

3. **Secret Hygiene**
   - Secrets (`GEMINI_API_KEY`, `GOOGLE_API_KEY`, `EODHD_API_TOKEN`, `ANTHROPIC_API_KEY`) live solely in User/Process environment variables or local DPAPI stores (`%LOCALAPPDATA%\AQR Lab\research\EODHD\key.dpapi`).
   - Never commit `config/egxlab.toml`, `.env`, `secrets/`, `backups/`, or `data/*.sqlite` to git (`.gitignore` excludes all local stores and secrets).
   - Server responses and Hydrogen tool traces never echo API keys or tokens back to clients.

4. **Point-in-Time & Data-Integrity Boundaries**
   - External enrichment ledgers (World Bank, Open ER, FoudaLens, TradingView Scanner, StockAnalysis, EODHD splits/reconciliation, and disclosure recovery) remain strictly isolated as `RESEARCH_ONLY` (`production_eligible=False`, `canonical_admitted=False`, `calendar_verified=False`).

## Reporting Security Issues

Because this repository is **private** (`Fahoooody/AQR-EGX`), report security concerns directly to the repository owner rather than opening public disclosures. If a secret is ever exposed in git history or an output artifact, rotate the credential immediately.
