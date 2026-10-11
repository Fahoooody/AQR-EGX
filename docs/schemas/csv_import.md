# CSV import route (`csv:owner`)

Code: `src/egxlab/ingest/csv_import.py` · headers: `templates/*.csv` · provenance template: `templates/provenance.template.json`.

Five dataset kinds: `securities`, `prices`, `corporate_actions`, `market_rules`, `ledger`.
Encoding UTF-8 (BOM tolerated), comma separated, header row required (names case-insensitive).
Numbers are plain decimals (`12.34`); a comma inside a number (`1,234.5`) is rejected as ambiguous.
Dates are ISO `YYYY-MM-DD` unless provenance declares `date_format` (a `strptime` pattern); `12/03/2025`
without a declared format is quarantined, never guessed. Datetimes need an explicit offset.

## Provenance (mandatory)

Either a sidecar `<file>.provenance.json` (wins if present) or a header block of `# key: value` lines at the
top of the CSV. **No provenance -> the import is refused and nothing is written** (`ProvenanceError`).

| field | required | meaning |
|---|---|---|
| `origin` | yes | `REAL`, `MANUAL`, `FIXTURE` or `DEMO`. Ledger files may not be `REAL`. |
| `source_identity` | yes | who/what produced the file |
| `source_url` | no | where it came from, if anywhere |
| `retrieved_at` | yes | when you obtained the file; **timezone-aware** |
| `published_at_policy` | yes | `unknown` or `column:<name>` (a column holding the source-certified publication time, prices only) |
| `retention_basis` | yes | why you may retain it |
| `notes`, `source_id` (default `csv:owner`), `date_format`, `default_currency`, `dataset` | no | |

The observation id is a hash of file bytes + provenance, so re-importing the same file is a no-op, while
changing only the provenance creates a new observation.

## available_at (prices)

* `published_at_policy = column:<name>` and the row's cell holds a tz-aware time that is on/after the
  session date and not after `retrieved_at` -> `available_at` = that time (source-certified).
* Otherwise (policy `unknown`, empty cell) -> **conservative** `available_at = retrieved_at`.
* A published time before the session or after retrieval quarantines the row.
* `recorded_at` is always when this system stored the row (never backdated).

## Columns

**securities**: `security_id`*, `valid_from`*, `valid_to`, `ticker`*, `isin`, `name_en`, `name_ar`, `issuer_id`, `sector`,
`currency` (EGP), `status` (LISTED/SUSPENDED/DELISTED), `aliases` (`;`-separated extra names). Versions of one security may not
overlap; a different row for an existing (security_id, valid_from) is quarantined.

**prices** (raw, unadjusted daily bars): `security_ref`* (ticker/ISIN/name, resolved as of the bar date), `date`*, `open`*, `high`*, `low`*,
`close`*, `volume`* (shares), `value_traded`, `trades`, `currency`, `unit`, `published_at` (or the column named in the policy).
`currency` must be EGP (column or `default_currency`); a `unit` other than EGP per share (piasters, thousands) is quarantined.
Identical duplicate rows collapse; conflicting duplicates are quarantined. A value change on an existing
(security, session) becomes a new bar version (`revised`).

**corporate_actions**: `action_id`*, `security_ref`*, `action_type`* (CASH_DIVIDEND, STOCK_SPLIT, BONUS_SHARES, RIGHTS_ISSUE,
REVERSE_SPLIT, DELISTING, RENAME), `announced_at`, `ex_date`, `record_date`, `payment_date`, `ratio_new`, `ratio_old`,
`cash_per_share`, `currency`, `subscription_price`. Same `action_id` with different content is quarantined (corrections need a new id).

**market_rules**: `rule_id`*, `rule_type`*, `scope`*, `value_json`* (JSON object, see `RuleType` in contracts), `effective_from`*,
`effective_to`, `adopted_at`, `published_at`, `verification` (`VERIFIED`/`UNVERIFIED`), `primary_source`, `notes`. Rules imported with origin FIXTURE/DEMO stay labelled; unknown rules are never invented.
**Real mode uses only `VERIFIED` rules**; `VERIFIED` requires `primary_source` (the FRA/EGX/MCDR notice or your broker's tariff document). Keep adoption, publication and effective dates separate.
Value formats: `SETTLEMENT_LAG_SESSIONS {"sessions": 2}`, `COMMISSION`/`EXCHANGE_FEE {"rate": "0.001", "min": "0"}`, `TAX {"buy_rate": "0", "sell_rate": "0.0005"}`, `TICK_SIZE {"bands": [[upper_or_null, tick], ...]}`, `LOT_SIZE {"lot": 1}`, `PRICE_LIMIT {"up": "0.2", "down": "0.2"}`, `MAX_PARTICIPATION {"cap": "0.1"}` (simulation assumption). The numbers here are format examples only, not Egyptian rules.

**ledger**: `event_id`* (stable per entry), `account_id`*, `event_type`*, `event_date`*, `lane` (ACTUAL only), `security_ref`,
`quantity`, `price`, `amount`, `fees`, `currency`, `settlement_date`, `reference_id`, `note`. Written through a caller-supplied
`ledger_sink`; `egxlab import` uses `ops.entry.append_imported_event`: the same boundary as an owner entry (the hash-chained writer
in one store transaction, the origin scope of the home's mode, and the rebuild check of the account's effective ledger, so an
oversell or a sale before its purchase is quarantined). Re-importing the same file appends nothing (an event with the same id and
the same values is `unchanged`); an `event_id` already recorded with different content is quarantined and nothing is written
(record a correction instead). The paper lane is written by the daily run, not by an owner file.

## Outcomes

`ImportReport`: `rows_read`, `counts` (`inserted`, `unchanged`, `revised`, `quarantined`, `duplicate_rows_collapsed`),
`quarantine_ids`, and for prices `coverage[security_id]` = first/last bar, expected sessions vs the observed market
calendar of that origin, missing sessions and gaps. Quarantined rows (unknown/ambiguous security, bad date/unit/currency/number,
OHLC inconsistency, conflicts) are kept with their reason and the original row in the `quarantine` table.

Schema-level problems (missing required column, unknown kind) raise `CsvSchemaError` and write nothing.
`coverage_report(store, start, end)` (`ingest/coverage.py`) gives the same coverage numbers store-wide for the dashboard.
