-- Migration 004: acquisition occurrences of a staged series (append-only).
-- A staged series id identifies immutable DERIVED CONTENT (bars, metadata and every derivation input). The same content can
-- be staged from more than one occurrence (e.g. the collector's state folder read from another location). Each distinct
-- occurrence record is kept here; the series row itself is never rewritten. Nothing is ever updated or deleted.
CREATE TABLE IF NOT EXISTS staged_series_occurrence (
  series_id TEXT NOT NULL REFERENCES staged_series(series_id),
  occurrence_hash TEXT NOT NULL,
  occurrence TEXT NOT NULL,
  recorded_at TEXT NOT NULL,
  PRIMARY KEY (series_id, occurrence_hash)
);
CREATE TRIGGER IF NOT EXISTS staged_series_occurrence_no_update BEFORE UPDATE ON staged_series_occurrence
BEGIN SELECT RAISE(ABORT, 'staged_series_occurrence is append-only'); END;
CREATE TRIGGER IF NOT EXISTS staged_series_occurrence_no_delete BEFORE DELETE ON staged_series_occurrence
BEGIN SELECT RAISE(ABORT, 'staged_series_occurrence is append-only'); END;
