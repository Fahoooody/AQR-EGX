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
| `/api/v1/session` | session token for writes, mode, home folder name, API version, write actions; `home_id` and (since 8 Oct 2026) `config_id`, a hash of the home together with the staging, bridge and collector folders it serves, which the launcher compares before reusing a running interface |
| `/api/v1/reports` | stored reports of this home's origins, newest first; `excluded_other_origin` counts the rest |
| `/api/v1/reports/{report_id}/overview` | counts, all-blocked flag, notes, news (as stored) |
| `/api/v1/reports/{report_id}/securities` | one card per security as stored |
| `/api/v1/reports/{report_id}/securities/{security_id}` | details, forecasts with their stated semantics, risk, reasons. Since 8 Oct 2026 each horizon has `interval_basis` (`historical_return_quantiles`: the security's own past moves, in sample; `lognormal_model`: nominal under that model; `model_estimate`: anything else) and the 90%/50% ranges are model-estimated intervals with nominal coverage, never a measured record. `calibration` is measured coverage from matured, scored forecasts only, with `scope` (`pooled_all_followed_securities`), `model`, `interval`, `horizon` (the primary horizon only) and sample sizes; it is `null` when nothing has been scored |
| `/api/v1/reports/{report_id}/securities/{security_id}/prices?n=250\|all` | closing prices up to the report session (no OHLC unless stored) |
| `/api/v1/reports/{report_id}/portfolio` | book, positions and proposal as stored in that report |
| `/api/v1/reports/{report_id}/export.md\|html\|json` | the stored report as a download (file name marks DEMO) |
| `/api/v1/portfolio/history` | equity per stored report |
| `/api/v1/ledger` | ledger rows now, which entries can still be corrected |
| `/api/v1/risk-profiles?report=` | available profiles; which one a report used (changing it never changes issued reports) |
| `/api/v1/research` | campaigns, strategies, packets with server-computed approvability, approvals |
| `/api/v1/system?report=` | blockers, sources, quarantine, runs, collector runs and the scheduled task (partial runs shown as partial), health, AI settings |
| `/api/v1/system/freshness?window=60\|all` | price freshness per security |
| `/api/v1/staging/summary`, `/staging/series`, `/staging/series/{series_id}` | real mode only and only when started with `--staging-home`; dated closes, lineage, warnings, the program's per-use decision. Since 7 Oct 2026 also: names from the verified master document (`name_en`, `name_ar`, `names`), `identity_flag`/`identity_notes` (relationships and conflicts, never merged), `selection` (derivation hash, time, derivation-index hash), `uses` per series (descriptive display, close-only and OHLC research from the review decision, and the uses the application never serves: returns/rankings, forecasts, risk, portfolio values, orders, execution backtests, recommendations), `display_blocked` (points withheld for an index level, an unresolved identity conflict in the master (since 8 Oct 2026) or a currency conflict); the summary adds `master`, `unresolved` (including `identity_conflicts`, the series withheld for one), `uses` counts and `context_only` |
| `/api/v1/staging/bridge` | real mode only; the offline collector bridge's read-only status (`available`, `reason`, `status`) when started with `--bridge-home`; never imports and never creates a home |
| `/api/v1/library` | catalogue: versions, permission, sensitivity, origin; assistant state; campaigns for scoping |
| `/api/v1/library/ask?q=&as_of=YYYY-MM-DD&campaign=` | cited passages or an abstention, with what was left out before searching and why |
| `/api/v1/layouts/{name}` | a saved layout of this mode (`name`: `^[a-z0-9][a-z0-9-]{0,39}$`) |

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

Each action reuses the existing controlled writer (`egxlab.ui.actions`): it opens the writer lock only for the action, is
idempotent per `submission_id` (a retry answers "Already recorded"; the same id with different values is refused and
nothing is recorded), and returns `{ok, message, effect}`. If the daily job holds the lock, nothing is recorded and the
message says so. Entries are labelled DEMO in a demo home and MANUAL in a real one. A fill must be a whole number of shares
(at most 1,000,000,000), a price up to EGP 10,000,000, fees from 0, a trade date from 1990 to today and a settlement date
not before the trade date; a cash movement's date and amount are checked the same way. A second approval of the same
packet is refused inside the writer transaction. None of these places an order.

## Security headers on every response

`content-security-policy: default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:;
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
