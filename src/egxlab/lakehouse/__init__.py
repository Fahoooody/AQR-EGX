"""Research-only DuckDB + Parquet lakehouse (T-143 Phase 1): append-only bitemporal store, as-of reads,
per-bar consensus, causal total returns and numeraire views. Never wired to the ledger or admission gates."""
from .asof import actions_asof, bars_asof, macro_asof
from .consensus import ConsensusRule, consensus
from .numeraire import return_views
from .returns import total_returns
from .schema import SCHEMA_VERSION, SCHEMAS, TABLE_KEYS
from .store import BatchReceipt, Lakehouse
from . import text_schema  # noqa: F401  registers text_sentiment so every connection sees it

__all__ = ["BatchReceipt", "ConsensusRule", "Lakehouse", "SCHEMAS", "SCHEMA_VERSION", "TABLE_KEYS", "actions_asof",
           "bars_asof", "consensus", "macro_asof", "return_views", "total_returns"]
