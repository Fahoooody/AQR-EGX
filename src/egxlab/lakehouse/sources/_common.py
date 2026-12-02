"""Small shared helpers of the bar adapters: exact decimals, hashing of the files actually read."""
import hashlib
from decimal import Decimal, InvalidOperation
from pathlib import Path

BAR_COLUMNS = ["source_id", "isin", "ticker", "trade_date", "open", "high", "low", "close", "volume", "value", "currency",
               "price_basis", "source_flags", "available_at", "observed_at"]
Q6 = Decimal("0.000001")


def dec(v) -> Decimal | None:
    """A finite Decimal from text, or None (blank or unparsable: the caller decides whether that is a problem)."""
    try:
        d = Decimal(str(v).strip())
    except (InvalidOperation, ValueError):
        return None
    return d if d.is_finite() else None


def sha_files(root: Path, files: list[Path]) -> list[tuple[str, str]]:
    return sorted((f.relative_to(root).as_posix(), hashlib.sha256(f.read_bytes()).hexdigest()) for f in files)


def combined_sha(pairs: list[tuple[str, str]]) -> str:
    return hashlib.sha256("\n".join(f"{p}\t{h}" for p, h in sorted(pairs)).encode()).hexdigest()
