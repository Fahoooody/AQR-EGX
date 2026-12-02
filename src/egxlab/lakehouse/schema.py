"""Arrow schemas for the four lakehouse tables. Every table carries the audit columns
source_id, available_at (when the fact became public: for a bar, session close + publish lag; for macro, publication),
observed_at (when this lab fetched it from the source, nullable; orders competing versions of one source's row),
recorded_at (ingest time), batch_id and row_sha256. A vendor's later correction of an old bar cannot be dated
historically: the as-of read returns the most recently observed version (limitation recorded in T-143).
Data columns (everything except recorded_at, batch_id, row_sha256) are what a caller supplies and what is hashed."""
import pyarrow as pa

SCHEMA_VERSION = "lakehouse/2"
TS = pa.timestamp("us", tz="UTC")
D = pa.date32()
S = pa.string()


def _dec(p: int, s: int) -> pa.DataType:
    return pa.decimal128(p, s)


def _table(source_cols: list[tuple[str, pa.DataType]]) -> pa.Schema:
    tail = [("available_at", TS), ("observed_at", TS), ("recorded_at", TS), ("batch_id", S), ("row_sha256", S)]
    return pa.schema([("source_id", S)] + source_cols + tail)


# bars_raw: one source's daily bar on a raw (unadjusted) basis. ticker/volume/value/source_flags are nullable.
# price_basis says how the row reached the raw basis: RAW (vendor close is unadjusted) or UNADJUSTED_FROM_SPLIT_ADJUSTED
# (vendor close was split-adjusted and was multiplied back by that vendor's later split factors, see the adapter).
# source_flags keeps the vendor's or collector's own quality labels (comma-joined) for disclosure; nothing is dropped.
BARS_RAW = _table([
    ("isin", S), ("ticker", S), ("trade_date", D),
    ("open", _dec(18, 6)), ("high", _dec(18, 6)), ("low", _dec(18, 6)), ("close", _dec(18, 6)),
    ("volume", pa.int64()), ("value", _dec(24, 4)), ("currency", S), ("price_basis", S), ("source_flags", S)])

# corporate_actions: kind SPLIT (split_factor = new shares per old share, e.g. 2 for 2:1) or
# DIVIDEND (cash_amount per post-action share). The other amount column is NULL.
CORPORATE_ACTIONS = _table([
    ("isin", S), ("ex_date", D), ("kind", S),
    ("split_factor", _dec(18, 8)), ("cash_amount", _dec(18, 6)), ("currency", S), ("source_flags", S)])

# macro_series: series_id such as EG.TBILL.91D.YIELD (annual decimal), EG.CPI.INDEX, EG.USDEGP.CBE (EGP per USD).
MACRO_SERIES = _table([("series_id", S), ("period_date", D), ("value", _dec(24, 8)), ("unit", S)])

# securities: status ACTIVE | DELISTED | UNKNOWN; delisted names stay in.
SECURITIES = _table([
    ("isin", S), ("ticker", S), ("name", S), ("first_trade_date", D), ("last_trade_date", D), ("status", S)])

SCHEMAS = {"bars_raw": BARS_RAW, "corporate_actions": CORPORATE_ACTIONS, "macro_series": MACRO_SERIES,
           "securities": SECURITIES}
TABLE_KEYS = {"bars_raw": ["source_id", "isin", "trade_date"],
              "corporate_actions": ["source_id", "isin", "ex_date", "kind"],
              "macro_series": ["source_id", "series_id", "period_date"],
              "securities": ["source_id", "isin"]}
NOT_SUPPLIED = {"recorded_at", "batch_id", "row_sha256"}
