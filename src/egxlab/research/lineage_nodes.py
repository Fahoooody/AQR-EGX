"""Hamilton nodes wrapping the B8 characteristic library (T-148 B16).

``characteristics`` calls ``egx_factors.characteristics`` unchanged, and ``extract_columns`` turns each output column into
its own node, so every column has a traceable function lineage with no duplicated formulas.
"""
from datetime import datetime
from pathlib import Path

import pandas as pd
from hamilton.function_modifiers import extract_columns

from egxlab.quant import egx_factors as F


@extract_columns(*F.CHARS)
def characteristics(snapshot_dir: str, home: Path, knowledge_ts: datetime, min_tier: str) -> pd.DataFrame:
    return F.characteristics(snapshot_dir, home=home, knowledge_ts=knowledge_ts, min_tier=min_tier)


def forward_returns(snapshot_dir: str, min_tier: str) -> pd.DataFrame:
    return F.forward_returns(snapshot_dir, numeraire="excess", min_tier=min_tier)
