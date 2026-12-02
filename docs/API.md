# Local API `egx-api/1`

The browser interface talks only to this API, served by `egxlab app` on `http://127.0.0.1:<port>` (default 8765). It is
not meant for other programs and is never exposed beyond this PC. Design and evidence: `docs/decisions/DR-008-browser-interface.md`.
Typed contracts: `src/egxlab/api/contracts.py` (server, pydantic) and `web/src/schemas.ts` (browser, zod: a response that
does not match is shown as an error, never half-rendered).

## Envelope

Every successful response is `{"meta": Meta, "data": ...}`; every error is `{"error": {"code", "message"}}` with an HTTP
status (400 bad input, 403 origin/session, 404 not found or not offered, 413 too large, 415 not JSON, 422 invalid body,
500 one view failed; other views keep working).

`Meta`: `api_version` (`egx-api/1`), `mode` (`demo`/`real`), `demo`, `origins` (data origins this home may show: DEMO and
FIXTURE in demo mode; REAL and MANUAL in real mode), `context`, `generated_at`, `report` (for report-scoped payloads: report
id, as-of session, issue time, origin, profile, strategy, clock, whether it is the newest), `notes`.

`context` says what kind of data the payload is; contexts are never mixed in one payload:

| Context | Meaning |
|---|---|
| `REPORT_SNAPSHOT` | values copied from one stored `DailyReport` body, exactly as written |
| `STORED_HISTORY` | admitted closing prices read up to the report's own session, never later |
| `LIVE_RECORDS` | the append-only ledger as it is now (new entries change report totals only at the next report) |
| `RESEARCH`, `SYSTEM` | registry, campaign, run, collector and integrity records |
| `STAGING_DESCRIPTIVE` | research-only staged closing prices from a separate review home; admitted for nothing |
| `LIBRARY` | preserved documents and cited passages |
| `PREFERENCES` | saved interface layouts |
| `SESSION` | the per-launch session |

Numbers are passed as stored (decimal strings or floats). `null` means unavailable and is never replaced by zero.

## Reads (GET; read-only database handle; no lock, no network, no model)

| Path | Data |
|---|---|
| `/api/v1/session` | session token for writes, mode, home folder name, API version, write actions; `home_id` and (since 8 Oct 2026) `config_id`, a hash of the home, data folders including the market snapshot path, and app build. The launcher checks it before reusing a running interface. The desktop also confirms the process-specific `instance_id` before opening the page |
| `/api/v1/reports` | stored reports of this home's origins, newest first; `excluded_other_origin` counts the rest |
| `/api/v1/reports/{report_id}/overview` | counts, all-blocked flag, notes, news (as stored) |
| `/api/v1/reports/{report_id}/securities` | one card per security as stored |
| `/api/v1/reports/{report_id}/securities/{security_id}` | details, forecasts with their stated semantics, risk, reasons. Since 8 Oct 2026 each horizon has `interval_basis` (`historical_return_quantiles`: the security's own past moves, in sample; `lognormal_model`: nominal under that model; `model_estimate`: anything else) and the 90%/50% ranges are model-estimated intervals with nominal coverage, never a measured record. `calibration` is measured coverage from matured, scored forecasts only, with `scope` (`pooled_all_followed_securities`), `model`, `interval`, `horizon` (the primary horizon only) and sample sizes; it is `null` when nothing has been scored |
| `/api/v1/reports/{report_id}/securities/{security_id}/prices?n=250\|all` | closing prices up to the report session (no OHLC unless stored) |
| `/api/v1/reports/{report_id}/portfolio` | book, positions and proposal as stored in that report |
| `/api/v1/reports/{report_id}/export.{fmt}` | the stored report as a download; `fmt` is `md`, `html` or `json` (file name marks DEMO) |
| `/api/v1/portfolio/history` | equity per stored report |
| `/api/v1/ledger` | ledger rows now, which entries can still be corrected |
| `/api/v1/risk-profiles?report=` | available profiles; which one a report used (changing it never changes issued reports) |
| `/api/v1/engine-settings/fee-profiles` | read only (since 9 Nov 2026, T-058): every modeled-fee profile in `config/fee_profiles.json` with its unaltered `description` (the dict `cost_identity` hashes), `identity` (`<id>@<sha16>`, what a result is bound to), `status` (OWNER_MODEL, RULEBOOK or SCENARIO; none is a verified tariff by itself), whether it is this home's configured `cost_profile` (an unknown configured id is reported, never defaulted), and `usable_in` per run path (replay; quant panel simulators, which apply only a fixed per-order fee). Since T-060 also this home's saved SCENARIO profiles (`source` "home", `versions` stored; the latest version is shown), read through a read-only handle; `editable` is true because those can be saved with the action below, while shipped profiles change only by editing the config file |
| `/api/v1/engine-settings/execution-profiles` | read only (T-100): shipped and home-saved execution scenario profiles (half-spread bps, slippage bps, sqrt/linear impact bps, cash-reserve %, min trade EGP, settlement T+N, `effective_from`, linked `fee_profile`, `basis` `SCENARIO`/`FIXTURE`) with exact `identity` (`<id>@<sha16>`) and version counts |
| `/api/v1/engine-settings/shorting-profiles` | read only (T-101): default long-only baseline (`short-disabled-long-only`), shipped FRA 155/2026 hypothetical competition profile, and home-saved opt-in `home-short-*` profiles with explicit `real_market_blocked: true` (`UNVERIFIED_EGX_SHORT_RULES`) disclosure |
| `/api/v1/engine-settings/fee-estimate?trade_date=YYYY-MM-DD&fills=qty@price[,qty@price...]&side=BUY\|SELL&broker=&plan=&source=home\|catalogue` | read only (since 10 Nov 2026, T-063): itemized fees of one order. Each component (`COMMISSION:brokerage`, `EXCHANGE_FEE:EGX/MCDR/FRA/IPF`, `TAX`, plus any other with a version) has a `status`: VERIFIED (REAL rule with archived primary evidence), FIXTURE (demo rules, labelled), UNVERIFIED (single candidate, what-if amount only), CONFLICT (tied versions, every reading's amount, none chosen) or MISSING (no amount, never zero), with each version's `identity` (`<rule_id>@<sha16>`, the string a saved run pins in `rules_in_force`), effective dates, scope, source and per-fill attribution. `usable_total` sums VERIFIED/FIXTURE terms only; `complete` is true only when every component is usable; `what_if_low/high` are null while any term is MISSING. `source=home` (default) uses this home's rule versions for its mode; `source=catalogue` shows `config/market_rules_public.csv` research rows, never imported. Broker and plan default to the home's settings; `unsupported` lists adjustments not represented (same-session stamp duty, subscriptions, custody, VAT) |
| `/api/v1/engine-settings/run-pins` | read only (T-070): the newest 30 daily reports and 30 research trials with what each stored record pinned. Each item is `{value, state, note}`; `state` is `pinned` (stored as shown), `derived` (computed only from stored values, rule in `note`: a report's fee identity `<profile_id>@<sha16 of its recorded cost_model>`, the hash `cost_identity` uses), `not_pinned` (the record has no such field; `value` is null) or `unknown` (the record holds an explicit unknown). Nothing is read from today's settings. Reports pin no rule versions or code revision; a trial's `rules_in_force` is read from its config |
| `/api/v1/research` | campaigns, strategies, packets with server-computed approvability, approvals |
| `/api/v1/research/paper-readiness` | read only (T-104): deterministic research-paper readiness packet summary (`manifest_sha256`, registered methods, origin-separated record counts, and disclosed limitations) |
| `/api/v1/research/scorecards` | read only (T-085): forward validation scorecards read through `Store.open_readonly`, filtered by query `as_of` and `scorecard_id`, with excluded origin counts, cost-profile attribution, and `UNVERIFIED` calendar disclosure |
| `/api/v1/research/numeric-facts` | read only (T-092): proposed and second-check confirmed financial numeric facts with source anchors, reporting scope (`CONSOLIDATED`/`STANDALONE`), currency/unit multiplier, sign, and decision history. `release_ts` is null when only `source_release_date` is established. Observation and independent verification still govern research eligibility |
| `/api/v1/research/macro` | read only (T-131): latest research-only macro & FX indicators (`admission: RESEARCH_ONLY`, `production_eligible: false`) from `--macro-home` (`UNAVAILABLE` when unconfigured or in demo mode) |
| `/api/v1/research/disclosures?tag=&limit=50` | read only (T-131): rule-tagged EGX disclosure sightings (`status: PROVISIONAL`, `admits_financial_figures: false`) from `--disclosure-home`, optionally filtered by `tag` (`limit` 1–200; `UNAVAILABLE` when unconfigured or in demo mode) |
| `/api/v1/research/reconciliation` | read only (T-131): latest EGX-official vs EODHD bar reconciliation summary (`admission: RESEARCH_ONLY`, `infers_exchange_closure: false`) from `--enrichment-home` (`UNAVAILABLE` when unconfigured or in demo mode) |
| `/api/v1/system?report=` | blockers, sources, quarantine, runs, collector runs and the scheduled task (partial runs shown as partial), health, calendar coverage and renewal status, AI settings |
| `/api/v1/system/freshness?window=60\|all` | price freshness per security |
| `/api/v1/staging/summary`, `/api/v1/staging/series`, `/api/v1/staging/series/{series_id}` | real mode only and only when started with `--staging-home`; dated closes, lineage, warnings, the program's per-use decision. Since 7 Oct 2026 also: names from the verified master document (`name_en`, `name_ar`, `names`), `identity_flag`/`identity_notes` (relationships and conflicts, never merged), `selection` (derivation hash, time, derivation-index hash), `uses` per series (descriptive display, close-only and OHLC research from the review decision, and the uses the application never serves: returns/rankings, forecasts, risk, portfolio values, orders, execution backtests, recommendations), `display_blocked` (points withheld for an index level, an unresolved identity conflict in the master (since 8 Oct 2026) or a currency conflict); the summary adds `master`, `unresolved` (including `identity_conflicts`, the series withheld for one), `uses` counts and `context_only` |
| `/api/v1/staging/bridge` | real mode only; the offline collector bridge's read-only status (`available`, `reason`, `status`) when started with `--bridge-home`; never imports and never creates a home |
| `/api/v1/staging/candidates`, `/api/v1/staging/candidates/{series_id}` | the research-only price-candidate histories imported into the review home (label, package version, manifest hash, histories, provenance clarifications, the uses that stay forbidden); one history's dated closes with its checks. Read only; the import and checks are the write `POST /api/v1/actions/candidate` below |
| `/api/v1/market/status`, `/api/v1/market/securities`, `/api/v1/market/securities/{isin}`, `/api/v1/market/securities/{isin}/history` | the newest offline-built market-data snapshot (`egxlab market build`), served as descriptive data only: status, the security list (`q`, `limit` at most 1000, `offset`), one security card, and its dated closes and volumes (`n` limits the rows). Every figure carries its source, observation time and state; nothing here admits a price to a report, forecast, portfolio value or backtest. A snapshot that is missing or cannot satisfy the served contract is an error, not an empty answer |
| `/api/v1/collection/catch-up` | T-112, read only. From the collector's captures (`provenance.json` only) and the EGX calendar: the last successful whole-market snapshot, the last attempt, the calendar sessions in the last 30 days (before today, Cairo) with no successful snapshot, and per missed session the end-of-day history catch-up (distinct securities with a successful EGX history capture fetched after that session's close). A missed day's closing snapshot is always `NOT_RECOVERABLE`. Today is reported as `today_session` / `today_collected`, never as missed. `state` is `UP_TO_DATE`, `PENDING` or `UNAVAILABLE` (with `reason`). While the calendar is UNVERIFIED the missed list is provisional; dates past the calendar's coverage are listed separately, never counted. Unreadable captures are listed in `problems` |
| `/api/v1/lakehouse/status`, `/api/v1/lakehouse/table/{name}`, `/api/v1/lakehouse/export/{name}` | T-149 B18, read only, RESEARCH_ONLY. The research lakehouse (env `EGXLAB_LAKEHOUSE`; 503 `lakehouse_unavailable` when there is none) behind the terminal grids. `status`: schema version, table row counts, the latest research snapshot's real `snapshot_id`, `snapshot_sha256` and `knowledge_ts` with its manifest's `excluded_batches` and `ex_post_columns`, plus `batches` and `exclusions` (with `excluded_at`) of the stored tables' visible batches, which can be newer than the snapshot (all null or empty until a snapshot exists) and the latest consensus tier summary. `table/{name}`: an Arrow IPC stream (`application/vnd.apache.arrow.stream`) of one allow-listed view (`securities`, `fundamentals`, `insider_trades`, `text_sentiment`, `index_levels`, `macro_series`, `research_consensus`, `research_returns`; anything else is 404) with fixed server-side filters `isin` (comma list, up to 50), `from`, `to` (dates), `columns` and `limit` (1 to 500000); never SQL. `research_consensus` and `research_returns` are views over the latest completed research snapshot under `<home>/derived/` (with `snapshot_id` and `snapshot_sha256` columns; `isin` is an optional filter; `ret_real` and `ret_usd` are ex-post, see `ex_post_columns`); with no snapshot they return 503 "no research snapshot yet". For the grid, DECIMAL columns are sent as DOUBLE and timezone timestamps as ISO text. `export/{name}?format=csv\|parquet`: the same filters as a file download with exact decimals. Responses carry `x-research-label` and `x-lakehouse-snapshot` headers: the real snapshot id for `research_*` views, and for stored tables `lake-<12 hex>` over every non-excluded batch's sha256. |
| `/api/v1/questions`, `/api/v1/questions/{thread_id}` | the owner's saved questions (`thread_id` is `t_` plus 16 hex characters): the list, and one thread with its revisions. Pointers and the security join are re-checked at read time and reported as `join_status` and `pointer_status`; nothing is computed |
| `/api/v1/ml`, `/api/v1/ml/runs/{run_id}`, `/api/v1/ml/tunings/{tuning_id}` | the research workbench pilot (DR-010), DEMO homes only: datasets, runs, tunings, the model catalogue with each parameter's type, the decision threshold, feature definitions and limitations; one run (`mlr_` plus 20 hex characters) or one tuning (`mlt_` plus 20 hex characters) with its stored result. A real-mode home answers that the pilot runs on DEMO data only |
| `/api/v1/quant/engines` | the quant workbench catalogue (DR-011/DR-014): each engine's `EngineSpec` (name, version, parameters with bounds, accepted panel kinds, output and input ports, limitations, capability columns, evidence state) plus the panel kinds available in this application, the cost assumption fields, and `unavailable`, the engines whose module failed to import (empty when the catalogue is complete) |
| `/api/v1/quant/experiments`, `/api/v1/quant/experiments/{experiment_id}` | saved experiments of the separate quant register, newest first, with up to eight scalar summary values each; one experiment with its record and artifact contents (tables truncated at 5000 rows). An artifact whose bytes no longer match the recorded sha256 is refused with 409, never served |
| `/api/v1/quant/experiments/{experiment_id}/export/{artifact}` | one artifact of a saved experiment as a CSV or JSON download, after the same sha256 check (404 if the experiment or artifact does not exist, 409 if it no longer matches) |
| `/api/v1/quant/compare?ids=a,b,...` | side-by-side summaries of 2 to 6 different saved experiments, with engines, origins and panel digests shown (`same_engine`, `same_panel`) |
| `/api/v1/quant/presets`, `/api/v1/quant/studies`, `/api/v1/quant/studies/{study_id}` | saved presets (named panel, methods, parameters, seeds, costs, feeds), recorded studies (members and counts of methods that ran and did not run), and one study with its members and joint report (`joint-analysis/2`) |
| `/api/v1/library` | catalogue: versions, permission, sensitivity, origin; assistant state; campaigns for scoping |
| `/api/v1/library/ask?q=&as_of=YYYY-MM-DD&campaign=` | cited passages or an abstention, with what was left out before searching and why |
| `/api/v1/layouts/{name}` | a saved layout of this mode (`name`: `^[a-z0-9][a-z0-9-]{0,39}$`) |
| `/api/v1/research/corporate-actions` | read only (T-136): corporate actions, dividends and fundamentals rows from `--enrichment-home`, filterable by `ticker`, `source`, `section`, `limit` (default 50). Research labels only; never admits data. |
| `/api/v1/research/fundamentals` | read only (T-136): fundamentals overview from `--enrichment-home`; `q` filter, `limit` (default 50). |
| `/api/v1/research/admission-readiness` | read only (T-137): per-security admission readiness from `--enrichment-home`; `status` filter, `limit` (default 250). Reports readiness, never admits. |
| `/api/v1/research/aer` | read only (AER, `1c7d702`): overview of the local AER DuckDB, opened `read_only=True`, in a real home only. |
| `/api/v1/agent/status` | read only (T-134): Hydrogen assistant status, including whether a model key is configured. |

`window` is one of 20, 60, 120, 250 or `all` (anything else is 400). The research collector's runs and scheduled task appear
only in real mode. Read-only handles on a WAL database may create the empty `-wal`/`-shm` side files next to it; the
database content is never changed (tested by hashing before and after every view).

`q` is at most 500 characters; question words are quoted before searching, so search operators are treated as words.
`as_of` is taken as the end of that day in Cairo; `campaign` must be a campaign of this home's origin (its research end
caps the cutoff).

## Writes

Accepted only when all of these hold, otherwise refused before anything runs:

* the request comes from this application's own page: `Origin` is `http://127.0.0.1:<port>` or `http://localhost:<port>`;
* header `x-egx-session` equals the token from `/api/v1/session` (a new token on every start);
* `content-type: application/json` and a body under 128 kB (layouts: 64 kB, at most 20 per mode).

| Method and path | Body | Effect |
|---|---|---|
| `POST /api/v1/actions/record-fill` | `side` BUY/SELL, `security_id` (must be in the latest report), `trade_date`, `quantity`, `price`, `fees`, `settlement_date?`, `submission_id` (8-64 chars), `note?` | records a fill already made at the broker |
| `POST /api/v1/actions/record-cash` | `kind` DEPOSIT/WITHDRAWAL/FEE/DIVIDEND_PAYMENT, `on`, `amount`, `security_id?`, `submission_id`, `note?` | records a cash movement |
| `POST /api/v1/actions/record-correction` | `corrects_event_id` (must be correctable), `on`, `reason`, `submission_id` | appends a correction; the corrected entry stays visible and marked |
| `POST /api/v1/actions/approve-strategy` | `packet_id`, `approved_by`, `statement`, `confirm: true` | owner approval, re-checked on the server at that moment |
| `PUT /api/v1/layouts/{name}` | `{"layout": {...}}` | saves an interface layout (a preference, not a record) |
| `POST /api/v1/actions/save-question` | `question` (1-200 chars), `as_of_session`, `conclusion` (1-2000), `disposition` OPEN/ANSWERED/ABANDONED/NOT_ACTIONABLE, `disposition_reason?` (at most 500), `refs?` (at most 20) | WRITES: appends a revision to the owner's saved-question thread in this home (the thread is derived from the question, so a retry lands on the same thread). Computes nothing; no report, gate, approval or order is touched. The security join is derived from the pointers, never asserted by the caller |
| `POST /api/v1/actions/fee-profile-save` | `profile_id` (`home-` plus lowercase letters, digits, `.` or `-`; at most 52), `label` (1-200), `currency` (default EGP), `fixed_per_order?`, `buy_rate?`, `sell_rate?`, `min_per_order?`, `max_per_order?` (decimal strings; rates are fractions of executed value, below 1), `effective_from`, `excluded?` (at most 30) | WRITES (since 9 Nov 2026, T-060): appends a version of a home SCENARIO fee profile to this home's store; an identical save adds nothing, any change adds version n+1 and keeps every earlier one. Validated before writing; a shipped id or a non-`home-` id is refused. Runs that name the profile resolve it only with this home's store (otherwise they refuse); every edit changes its identity, so an approval evaluated under an earlier version is refused at deployment. It is an assumption, never a verified fee schedule, and touches no ledger |
| `POST /api/v1/actions/execution-profile-save` | `profile_id` (`home-exec-` plus lowercase letters, digits, `.` or `-`; at most 52), `label`, `basis` (`SCENARIO`/`FIXTURE`), `effective_from`, `fee_profile`, `half_spread_bps`, `slippage_bps`, `impact_bps_at_full_volume`, `linear_impact_bps`, `cash_reserve_pct`, `min_trade_egp`, `settlement_days` (0..5), `excluded?` | WRITES (T-100): appends an immutable home execution scenario version (`home-exec-*`) in this home's SQLite store after Decimal validation and `fee_profile` verification; never alters shipped scenarios, existing fee profiles, or prior recorded experiments |
| `POST /api/v1/actions/shorting-profile-save` | `profile_id` (`home-short-*`), `label`, `enabled`, `effective_from`, `annual_borrow_bps?`, `short_rebate_bps_annual`, `locate_fee_egp`, `initial_cash_margin_pct`, `maintenance_coverage_pct`, `cure_days`, `max_short_exposure_pct`, `max_single_position_pct`, `uptick_rule_required`, `dividend_in_lieu_multiplier`, `eligible_strategies` | WRITES (T-101): appends an opt-in `home-short-*` competition profile version (`HYPOTHETICAL_COMPETITION_SHORTING` only); default paths remain long-only and real-market execution stays blocked (`UNVERIFIED_EGX_SHORT_RULES`) |
| `POST /api/v1/research/short-compare` | `profile_id`, `strategy`, `initial_equity_egp`, `sessions` | Computes an in-memory side-by-side comparison of a no-short (flat cash, 0% return; no long equity leg modeled) baseline vs opt-in hypothetical shorting (`baseline_kind: FLAT_CASH_NO_SHORT`; CSRF origin/session guarded; writes zero DB records and places no orders) |
| `POST /api/v1/actions/numeric-fact-verify` | `fact_id`, `checker_id` (2-120), `verified_value`, `verified_currency`, `verified_unit_multiplier` (>0), `verified_sign` (-1/0/1), `verified_period_end`, `verified_reporting_basis` (`CONSOLIDATED`/`STANDALONE`), `confirmed` (`true` required) | WRITES (T-092): records an independent second check for a stored numeric fact proposal under the controlled writer lock; rejects unconfirmed, wrong-origin, or conflicting facts |
| `POST /api/v1/actions/ml-build-dataset` | `horizon` (1-20), `holdout_fraction` (0.1-0.4), `data_end?` | WRITES: builds a workbench dataset from this home's own DEMO bars (settings only: no path, file, code or upload) and stores it in the DEMO home's database under the writer lock. Refused before the lock in a real-mode home. Feeds no report, strategy, gate, recommendation or order |
| `POST /api/v1/actions/ml-run` | `dataset_id` (`mld_` plus 20 hex), `model_id` (`base_rate`, `random_forest` or `lightgbm`), `params?` (checked against that model's catalogue entry; unknown keys and out-of-bound values are refused), `n_folds` (2-8), `min_train_rows` (50-5000), `examine_holdout?` (a holdout look only on an explicit JSON `true`) | WRITES: runs the model on a stored dataset and stores the run in the DEMO home's database. Idempotent: the same inputs, settings and implementation answer "Already completed" and are not recomputed. Refused in a real-mode home |
| `POST /api/v1/actions/ml-tune` | `dataset_id`, `model_id` (`random_forest` or `lightgbm`), `grid` (1-4 parameters, 1-6 values each; `seed` cannot be tuned), `n_folds`, `min_train_rows`, `objective` (`brier`, `log_loss` or `auc`) | WRITES: bounded training-only tuning scored on the research folds; stores the tuning in the DEMO home's database. The holdout is never examined by tuning. Refused in a real-mode home |
| `POST /api/v1/actions/quant-run` | `engine`, `panel` (`{"kind": "synthetic" \| "demo" \| "staged" \| "none", ...}`), `params?`, `seed?`, `costs?`, `confirm: "RESEARCH_ONLY"` | WRITES: runs one registered quant engine and records the attempt as an experiment in the separate quant register (`<home>/quant_workbench` for a demo home, `<home>_quant_workbench` beside a real home). Engine, panel kind and parameters are validated against the engine's own spec; a refusal (unknown engine, unavailable or unaccepted panel, bad parameter) records nothing and is answered with `ok: false`. The same inputs return the stored record (`new: false`). Feeds no report, recommendation, portfolio value or order; not investment validation |
| `POST /api/v1/actions/quant-preset-save` | `name` (1-120), `description?`, `panel`, `members` (1-12, each `engine`, `params?`, `seed?`, `label?`), `feeds?`, `costs?`, `seed?`, `confirm: "RESEARCH_ONLY"` | WRITES: saves a named preset (data only, nothing executable) in the quant register after validating every member against its engine's spec. Saving the same selection twice returns the stored preset (`new: false`) |
| `POST /api/v1/actions/quant-study-run` | `preset_id`, `confirm: "RESEARCH_ONLY"` | WRITES: runs every member of a saved preset through the ordinary experiment path (each member becomes its own experiment) and records one study with its joint report in the quant register. A member an engine refuses is recorded as REFUSED with its reason, not dropped; the same preset and members return the stored study |
| `POST /api/v1/actions/candidate` | `action` (`import`, `verify-raw` or `reconcile`), `confirm: "RESEARCH_ONLY"` | WRITES to the separate review home, under its writer lock: the owner's CLI steps for the research-only price-candidate histories (import the package, check the raw evidence against the collector, reconcile sources). Refused before any lock in demo mode, without a review home, when the review home is the configured home, or (`verify-raw`) without a collector. Not a trade, not a report input |
| `POST /api/v1/actions/aer-sync` | `quotes_only?`, `news_only?`, `disclosures_only?` (booleans) | Real home only (refused in demo): runs `aer/pipeline/sync.py` in a single-writer subprocess that writes the AER DuckDB. **Makes live provider requests.** Never touches the ledger. |
| `POST /api/v1/agent/chat` | `message` (1-4000), `session_id?` (at most 80), `confirm_live_quota` (default false), `ui_context?` | Sends the message to the Hydrogen assistant (T-134), which calls Gemini only when `GEMINI_API_KEY` or `GOOGLE_API_KEY` is set and runs typed local tools; tools that spend a live provider quota run only with `confirm_live_quota: true`. Places no order. |
| `POST /api/v1/agent/reset` | `session_id?` | Clears that Hydrogen conversation session. |

The quant actions (`quant-run`, `quant-preset-save`, `quant-study-run`) write to the separate quant register through its own
writer lock, never to the ledger or a report home, and need `confirm: "RESEARCH_ONLY"` in the body (any other value is a 422).
A non-finite or oversized number in a quant request (JSON `Infinity`, `NaN`, an integer literal beyond float range, in `params` or in the panel's `n_assets` or `n_sessions`) is refused on `quant-run` and `quant-preset-save` with `ok: false` and a message that names the field; nothing is recorded (repaired in T-043).
The other actions each reuse the existing controlled writer (`egxlab.ui.actions`): it opens the writer lock only for the action, is
idempotent per `submission_id` (a retry answers "Already recorded"; the same id with different values is refused and
nothing is recorded), and returns `{ok, message, effect}`. If the daily job holds the lock, nothing is recorded and the
message says so. Entries are labelled DEMO in a demo home and MANUAL in a real one. A fill must be a whole number of shares
(at most 1,000,000,000), a price up to EGP 10,000,000, fees from 0, a trade date from 1990 to today and a settlement date
not before the trade date; a cash movement's date and amount are checked the same way. A second approval of the same
packet is refused inside the writer transaction. None of these places an order.

## Security headers on every response

`content-security-policy: default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self' blob:; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:;
font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'`,
`x-content-type-options: nosniff`, `referrer-policy: no-referrer`, `x-frame-options: DENY`,
`cross-origin-opener-policy: same-origin`, `cross-origin-resource-policy: same-origin`; API responses add
`cache-control: no-store`. No CORS headers are ever sent.

## Tests

`tests/unit/test_api_app.py` (19 tests): browsing every view changes nothing, holds no lock and makes no network
connection; foreign hosts and unauthorised writes are refused; report views are coherent snapshots and prices stop at the
report session, even when later sessions were already known; an old report's prices ignore corrections recorded after it was issued; forecasts state their semantics;
demo data never appears in real mode and staging never in demo; reports, ledger, strategies, packets and approvals of
another origin in the same database are not shown; the research collector is not shown in demo mode; entries recorded in
a demo home are labelled DEMO; recording is idempotent, a submission id is never reused for other values, implausible
fills are refused, and corrections append; a held writer lock refuses without recording; approval is re-checked on the
server and recorded once; malformed headers and parameters are refused, not crashed; the library cites within its
restrictions and validates input; layouts are saved per mode, survive a restart and refuse bad names and oversized bodies.

`tests/unit/test_quant_composition_independent.py` (T-035) fails if any route of `create_app` is missing from this document (reads above the Writes heading, writes below it), and checks the quant registry, composition and joint report behind the routes listed here.

### Official market notices and calendar renewal

The `official_notices` field on the market-status response serves the latest retained notices and the last check for each publisher. It is available when the price snapshot is missing. Retained notices are descriptive. Calendar and execution updates continue through the existing archived-source verification and confirmation workflows.

Use `python -m egxlab.market.official_notices --market-home <home> record <bundle.json>` to record one retained official metadata check. Use the same prefix with `status` to read it. Each bundle has `publisher` (EGX or FRA), an aware `checked_at`, `state` (READ, PARTIAL, REFUSED or FAILED), `detail` and optional `notices`. Each notice has `notice_id`, `kind`, `title`, and the official `source_url`. Keep unknown dates unset. Supply the exact ISIN for a security suspension or resumption. `effective_on` is a Cairo date. For timed events use an offset-bearing `effective_at` and optionally `ends_at`. A corrected item reuses its source ID or names a previously observed source ID in `replaces`. The first local retention time is recorded independently from the source check time. Repeating the same check preserves its original retention time. The app displays the last readable check when a source subsequently refuses access.

Extend the calendar by adding the next contiguous annual coverage range in `config/egx_calendar.csv`, with status UNVERIFIED until primary evidence is confirmed. Retain previous years and their exceptions. Attach dated primary EGX evidence to specific calendar changes through `staging calendar-confirm` and the existing owner-capture path where applicable. Review Data & system before each year-end and check that the next year's planning range is present.
