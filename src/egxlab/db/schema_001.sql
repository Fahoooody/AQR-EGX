-- EGX Quant Lab canonical store, migration 001.
-- Append-only tables are protected by triggers; corrections are new rows.
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS observations (
  observation_id TEXT PRIMARY KEY,
  origin TEXT NOT NULL,
  source_id TEXT NOT NULL,
  source_url TEXT,
  published_at TEXT,
  fetched_at TEXT NOT NULL,
  content_hash TEXT NOT NULL,
  parser_version TEXT NOT NULL,
  verification TEXT NOT NULL,
  payload TEXT NOT NULL,
  recorded_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_obs_hash ON observations(content_hash);

CREATE TABLE IF NOT EXISTS security_versions (
  security_id TEXT NOT NULL,
  valid_from TEXT NOT NULL,
  valid_to TEXT,
  ticker TEXT NOT NULL,
  isin TEXT,
  name_en TEXT,
  name_ar TEXT,
  status TEXT NOT NULL,
  origin TEXT NOT NULL,
  payload TEXT NOT NULL,
  recorded_at TEXT NOT NULL,
  PRIMARY KEY (security_id, valid_from)
);
CREATE INDEX IF NOT EXISTS ix_secv_ticker ON security_versions(ticker);
CREATE INDEX IF NOT EXISTS ix_secv_isin ON security_versions(isin);

CREATE TABLE IF NOT EXISTS security_aliases (
  alias_norm TEXT NOT NULL,
  alias TEXT NOT NULL,
  lang TEXT NOT NULL,
  security_id TEXT NOT NULL,
  valid_from TEXT NOT NULL,
  valid_to TEXT,
  origin TEXT NOT NULL,
  PRIMARY KEY (alias_norm, security_id, valid_from)
);

CREATE TABLE IF NOT EXISTS price_bars (
  security_id TEXT NOT NULL,
  session TEXT NOT NULL,            -- YYYY-MM-DD trading session
  open TEXT, high TEXT, low TEXT, close TEXT,
  volume TEXT, value_traded TEXT, trades INTEGER,
  currency TEXT NOT NULL DEFAULT 'EGP',
  adjusted INTEGER NOT NULL DEFAULT 0,   -- 0 = raw quoted prices (canonical)
  origin TEXT NOT NULL,
  observation_id TEXT NOT NULL REFERENCES observations(observation_id),
  available_at TEXT NOT NULL,
  recorded_at TEXT NOT NULL,
  verification TEXT NOT NULL,
  version INTEGER NOT NULL DEFAULT 1,     -- revisions append a higher version
  PRIMARY KEY (security_id, session, version)
);
CREATE INDEX IF NOT EXISTS ix_bars_session ON price_bars(session);

CREATE TABLE IF NOT EXISTS docs (
  kind TEXT NOT NULL,               -- contract class name
  id TEXT NOT NULL,
  security_id TEXT,
  as_of TEXT,                       -- session/date the record is about
  origin TEXT NOT NULL,
  payload TEXT NOT NULL,
  payload_hash TEXT NOT NULL,
  recorded_at TEXT NOT NULL,
  PRIMARY KEY (kind, id)
);
CREATE INDEX IF NOT EXISTS ix_docs_kind_asof ON docs(kind, as_of);
CREATE INDEX IF NOT EXISTS ix_docs_kind_sec ON docs(kind, security_id);

CREATE TABLE IF NOT EXISTS quarantine (
  quarantine_id TEXT PRIMARY KEY,
  record_kind TEXT NOT NULL,
  observation_id TEXT,
  reason TEXT NOT NULL,
  payload TEXT NOT NULL,
  created_at TEXT NOT NULL,
  resolution TEXT,                  -- NULL until reviewed (resolution is a new row in docs)
  resolved_at TEXT
);

CREATE TABLE IF NOT EXISTS ledger_events (
  seq INTEGER PRIMARY KEY AUTOINCREMENT,
  event_id TEXT NOT NULL UNIQUE,
  lane TEXT NOT NULL,
  account_id TEXT NOT NULL,
  event_type TEXT NOT NULL,
  event_date TEXT NOT NULL,
  security_id TEXT,
  origin TEXT NOT NULL,
  payload TEXT NOT NULL,
  payload_hash TEXT NOT NULL,
  prev_hash TEXT NOT NULL,
  chain_hash TEXT NOT NULL,
  recorded_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_ledger_acct ON ledger_events(lane, account_id, event_date);

CREATE TABLE IF NOT EXISTS runs (
  run_id TEXT PRIMARY KEY,
  kind TEXT NOT NULL,               -- daily_report | ingest | research_batch | backup
  as_of TEXT,
  status TEXT NOT NULL,             -- STARTED | PARTIAL | COMPLETE | FAILED
  started_at TEXT NOT NULL,
  finished_at TEXT,
  detail TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS usage (
  usage_id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id TEXT,
  role TEXT NOT NULL,
  provider TEXT NOT NULL,
  model TEXT,
  input_tokens INTEGER, output_tokens INTEGER,
  cost_usd TEXT,                    -- NULL = unknown, never invented
  status TEXT NOT NULL,
  created_at TEXT NOT NULL
);

-- Append-only enforcement ---------------------------------------------------------
CREATE TRIGGER IF NOT EXISTS ledger_no_update BEFORE UPDATE ON ledger_events
BEGIN SELECT RAISE(ABORT, 'ledger_events is append-only'); END;
CREATE TRIGGER IF NOT EXISTS ledger_no_delete BEFORE DELETE ON ledger_events
BEGIN SELECT RAISE(ABORT, 'ledger_events is append-only'); END;
CREATE TRIGGER IF NOT EXISTS docs_no_update BEFORE UPDATE ON docs
BEGIN SELECT RAISE(ABORT, 'docs is append-only'); END;
CREATE TRIGGER IF NOT EXISTS docs_no_delete BEFORE DELETE ON docs
BEGIN SELECT RAISE(ABORT, 'docs is append-only'); END;
CREATE TRIGGER IF NOT EXISTS bars_no_update BEFORE UPDATE ON price_bars
BEGIN SELECT RAISE(ABORT, 'price_bars is append-only; add a new version'); END;
CREATE TRIGGER IF NOT EXISTS bars_no_delete BEFORE DELETE ON price_bars
BEGIN SELECT RAISE(ABORT, 'price_bars is append-only'); END;
CREATE TRIGGER IF NOT EXISTS obs_no_update BEFORE UPDATE ON observations
BEGIN SELECT RAISE(ABORT, 'observations are append-only'); END;
