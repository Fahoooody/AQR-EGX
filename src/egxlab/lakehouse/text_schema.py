"""text_sentiment table (T-144 B6), registered into the shared schema dicts at import so schema.py stays untouched.
Import this module before Lakehouse.create/connect (sentiment_build does). Rows are qualitative model outputs about
public text, never prices or figures. available_at = when the text was public (capture time for disclosures, the post's
modified time for news): a score is not usable before it."""
import pyarrow as pa

from .schema import S, SCHEMAS, TABLE_KEYS, TS, _table

F = pa.float64()

# source_id CAMELBERT_SENTIMENT | FINBERT; label positive | negative | neutral; published_at NULL when the source gives no
# certified time; isin NULL when the ticker in the heading has no security-master match.
TEXT_SENTIMENT = _table([
    ("document_id", S), ("isin", S), ("published_at", TS), ("language", S), ("text_sha256", S), ("label", S),
    ("score_pos", F), ("score_neg", F), ("score_neu", F), ("model_id", S), ("model_revision", S)])

SCHEMAS["text_sentiment"] = TEXT_SENTIMENT
TABLE_KEYS["text_sentiment"] = ["source_id", "document_id"]
