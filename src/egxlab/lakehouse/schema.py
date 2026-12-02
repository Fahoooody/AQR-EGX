"""Arrow schemas for the lakehouse tables (lakehouse/3 added insider_trades, market_flows, index_levels, fundamentals_snapshot; lakehouse/4 adds fundamentals). Every table carries the audit columns
source_id, available_at (when the fact became public: for a bar, session close + publish lag; for macro, publication),
observed_at (when this lab fetched it from the source, nullable; orders competing versions of one source's row),
recorded_at (ingest time), batch_id and row_sha256. A vendor's later correction of an old bar cannot be dated
historically: the as-of read returns the most recently observed version (limitation recorded in T-143).
Data columns (everything except recorded_at, batch_id, row_sha256) are what a caller supplies and what is hashed."""
import pyarrow as pa

SCHEMA_VERSION = "lakehouse/4"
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

# securities: status ACTIVE | INACTIVE (no bar for 60+ sessions) | DELISTED (only from a source that says so) | UNKNOWN; delisted names stay in.
SECURITIES = _table([
    ("isin", S), ("ticker", S), ("name", S), ("first_trade_date", D), ("last_trade_date", D), ("status", S)])

# insider_trades: one EGX insider bulletin row. position_group INSIDER_BOARD (Insider, Major Shareholder) or CONNECTED_GROUP
# (related parties); side BUY/SELL; isin NULL when the company name has no exact security-master match (ISIN_UNMATCHED).
INSIDER_TRADES = _table([
    ("session_date", D), ("company_name", S), ("isin", S), ("position_raw", S), ("position_group", S), ("side", S),
    ("shares", _dec(24, 4)), ("pct_of_company", _dec(18, 8)), ("document_sha256", S), ("page", pa.int32()),
    ("row", pa.int32()), ("source_flags", S)])

# market_flows: investor flows of one daily report; scope = "<market scope>/<institution|individual>", metric buy | sell |
# net_buy | buy_plus_sell, value in EGP (the report prints EGP million).
MARKET_FLOWS = _table([
    ("session_date", D), ("scope", S), ("nationality", S), ("metric", S), ("value_egp", _dec(30, 4)),
    ("document_sha256", S)])

# index_levels: daily index close (open/high/low nullable), index_id such as EGX30.
INDEX_LEVELS = _table([
    ("index_id", S), ("trade_date", D), ("close", _dec(18, 6)), ("open", _dec(18, 6)), ("high", _dec(18, 6)),
    ("low", _dec(18, 6))])

# fundamentals_snapshot: a vendor's current figure; available_at is the snapshot's fetch time, never earlier.
FUNDAMENTALS_SNAPSHOT = _table([
    ("isin", S), ("ticker", S), ("field", S), ("value", _dec(30, 6)), ("unit", S), ("as_of_date", D)])

# fundamentals: one statement line from a filed PDF (T-144). value is the figure AS PRINTED; EGP = value * unit_multiplier
# (1, 1000 or 1000000 from the statement header). check_status: IDENTITY_CHECKED / IDENTITY_FAILED (assets vs liabilities +
# equity, balance-sheet lines only) or UNCHECKED. available_at = filing date when the cover says so, else period end + 90 days
# (FY) / 45 days (other periods) at 00:00 Cairo with flag AVAILABILITY_ASSUMED. consolidated NULL when the page does not say.
FUNDAMENTALS = _table([
    ("isin", S), ("ticker", S), ("fiscal_period_end", D), ("period_type", S), ("statement", S), ("line_item", S),
    ("value", _dec(30, 6)), ("currency", S), ("unit_multiplier", pa.int64()), ("consolidated", pa.bool_()),
    ("document_sha256", S), ("page", pa.int32()), ("source_label", S), ("extraction_method", S), ("check_status", S),
    ("source_flags", S)])

SCHEMAS = {"bars_raw": BARS_RAW, "corporate_actions": CORPORATE_ACTIONS, "macro_series": MACRO_SERIES,
           "securities": SECURITIES, "insider_trades": INSIDER_TRADES, "market_flows": MARKET_FLOWS,
           "index_levels": INDEX_LEVELS, "fundamentals_snapshot": FUNDAMENTALS_SNAPSHOT, "fundamentals": FUNDAMENTALS}
TABLE_KEYS = {"bars_raw": ["source_id", "isin", "trade_date"],
              "corporate_actions": ["source_id", "isin", "ex_date", "kind"],
              "macro_series": ["source_id", "series_id", "period_date"],
              "securities": ["source_id", "isin"],
              "insider_trades": ["source_id", "session_date", "document_sha256", "page", "row"],
              "market_flows": ["source_id", "session_date", "scope", "nationality", "metric"],
              "index_levels": ["source_id", "index_id", "trade_date"],
              "fundamentals_snapshot": ["source_id", "isin", "field", "as_of_date"],
              "fundamentals": ["source_id", "isin", "fiscal_period_end", "period_type", "line_item", "consolidated",
                               "document_sha256", "page"]}
NOT_SUPPLIED = {"recorded_at", "batch_id", "row_sha256"}
