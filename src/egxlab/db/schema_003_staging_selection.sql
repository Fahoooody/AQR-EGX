-- Migration 003: explicit current-derivative selection for staged series (append-only).
-- A raw source (source + symbol + raw sha256 + price field) can have several derived series over time (different
-- determination, parser, mapping, event or staged-row inputs). Every derived series is kept; the CURRENT one per raw source
-- is the latest selection row. Nothing is ever updated or deleted.
CREATE TABLE IF NOT EXISTS staged_series_selection (
  seq INTEGER PRIMARY KEY AUTOINCREMENT,
  raw_key TEXT NOT NULL,
  series_id TEXT NOT NULL REFERENCES staged_series(series_id),
  derivation_hash TEXT NOT NULL,
  selected_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_staged_series_selection_raw ON staged_series_selection(raw_key, seq);
CREATE TRIGGER IF NOT EXISTS staged_series_selection_no_update BEFORE UPDATE ON staged_series_selection
BEGIN SELECT RAISE(ABORT, 'staged_series_selection is append-only'); END;
CREATE TRIGGER IF NOT EXISTS staged_series_selection_no_delete BEFORE DELETE ON staged_series_selection
BEGIN SELECT RAISE(ABORT, 'staged_series_selection is append-only'); END;
