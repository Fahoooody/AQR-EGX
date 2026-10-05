-- Migration 002: source staging (RESEARCH_ONLY until admitted). Nothing here is read by the daily lane directly.
CREATE TABLE IF NOT EXISTS staged_series (
  series_id TEXT PRIMARY KEY,          -- source + symbol + basis + raw hash
  source TEXT NOT NULL,                -- EGX_PUBLIC_BETA | YAHOO_CHART | KAGGLE:<owner/dataset>
  source_symbol TEXT NOT NULL,
  isin TEXT,
  currency TEXT,
  price_basis TEXT NOT NULL,           -- RAW | PROVIDER_ADJUSTED | UNKNOWN
  fields TEXT NOT NULL,                -- JSON list of populated fields
  first_session TEXT, last_session TEXT, n_rows INTEGER NOT NULL,
  raw_sha256 TEXT NOT NULL,
  fetched_at TEXT,
  admission TEXT NOT NULL DEFAULT 'RESEARCH_ONLY',
  payload TEXT NOT NULL,
  recorded_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS staged_bars (
  series_id TEXT NOT NULL REFERENCES staged_series(series_id),
  session TEXT NOT NULL,
  open TEXT, high TEXT, low TEXT, close TEXT, adj_close TEXT, volume TEXT, value_traded TEXT,
  source_date_label TEXT,              -- the date exactly as the source labelled it
  flags TEXT NOT NULL DEFAULT '[]',
  PRIMARY KEY (series_id, session)
);
CREATE INDEX IF NOT EXISTS ix_staged_bars_session ON staged_bars(session);
CREATE TABLE IF NOT EXISTS staged_issues (
  issue_id TEXT PRIMARY KEY,
  kind TEXT NOT NULL,                  -- DATE_CONFLICT | BASIS_INCOMPATIBLE | OHLC_INCONSISTENT | IDENTITY | STALE_QUOTE_METADATA | ...
  isin TEXT, session TEXT,
  severity TEXT NOT NULL,              -- BLOCKING | WARNING
  detail TEXT NOT NULL,
  evidence TEXT NOT NULL,              -- JSON (series ids, values, raw hashes)
  resolved INTEGER NOT NULL DEFAULT 0,
  recorded_at TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS staged_bars_no_update BEFORE UPDATE ON staged_bars
BEGIN SELECT RAISE(ABORT, 'staged_bars is append-only'); END;
CREATE TRIGGER IF NOT EXISTS staged_series_no_delete BEFORE DELETE ON staged_series
BEGIN SELECT RAISE(ABORT, 'staged_series is append-only'); END;
