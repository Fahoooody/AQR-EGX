"""Coverage quantification: how much of the observed market calendar each security has bars for.

The calendar is *observed* (sessions on which at least one security in the selected origins has a
bar); weekday arithmetic is never assumed. A security is only expected to have a bar on sessions
where a non-DELISTED version of it is valid, so pre-listing and post-delisting days are not
reported as missing, but suspended sessions are (no bars exist for them).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date
from typing import Sequence

from egxlab import contracts as C
from egxlab.db.store import Store
from egxlab.identity import master
from egxlab.marketdata import bars_asof


@dataclass(frozen=True)
class Gap:
    start: date
    end: date
    n_sessions: int


@dataclass(frozen=True)
class SecurityCoverage:
    security_id: str
    ticker: str | None              # ticker valid at the last expected session in the window (None = no identity rows)
    n_expected: int                 # market sessions where the security should have a bar
    n_bars: int                     # of those, sessions with a bar
    pct: float | None               # 100 * n_bars / n_expected (None if nothing expected)
    first_bar: date | None
    last_bar: date | None
    missing_sessions: tuple[date, ...]
    gaps: tuple[Gap, ...]           # runs of consecutive missing expected sessions
    stale_sessions: int             # expected sessions after last_bar up to `end`
    zero_volume_days: int

    def as_dict(self) -> dict:
        d = asdict(self)
        d["missing_sessions"] = [x.isoformat() for x in self.missing_sessions]
        d["gaps"] = [{"start": g.start.isoformat(), "end": g.end.isoformat(), "n_sessions": g.n_sessions} for g in self.gaps]
        d["first_bar"] = self.first_bar.isoformat() if self.first_bar else None
        d["last_bar"] = self.last_bar.isoformat() if self.last_bar else None
        return d


def coverage_report(store: Store, start: date, end: date, *, security_ids: Sequence[str] | None = None,
                    origins: Sequence[C.Origin] | None = None) -> list[SecurityCoverage]:
    """Per-security coverage of the observed market calendar in ``[start, end]`` (inclusive)."""
    df = bars_asof(store, None, origins=origins, start=start, end=end)
    calendar = sorted(set(df["session"])) if not df.empty else []
    bars: dict[str, dict[date, float | None]] = {}
    for sid, ses, vol in (zip(df["security_id"], df["session"], df["volume"]) if not df.empty else []):
        bars.setdefault(sid, {})[ses] = vol
    ids = set(security_ids) if security_ids else set(bars) | {
        r[0] for r in store.conn.execute("SELECT DISTINCT security_id FROM security_versions")}
    out: list[SecurityCoverage] = []
    for sid in sorted(ids):
        vers = master.versions_for(store, sid)
        have = bars.get(sid, {})

        def expected(d: date) -> bool:
            if not vers:
                return True
            return any(v.valid_from <= d and (v.valid_to is None or d < v.valid_to) and v.status != C.ListingStatus.DELISTED
                       for v in vers)

        exp = [d for d in calendar if expected(d)]
        missing = tuple(d for d in exp if d not in have)
        got = [d for d in exp if d in have]
        gaps: list[Gap] = []
        run: list[date] = []
        miss_set = set(missing)
        for d in exp:
            if d in miss_set:
                run.append(d)
            elif run:
                gaps.append(Gap(run[0], run[-1], len(run)))
                run = []
        if run:
            gaps.append(Gap(run[0], run[-1], len(run)))
        last_bar = max(have) if have else None
        ticker = None
        if vers:
            ref = exp[-1] if exp else end
            cur = [v for v in vers if v.valid_from <= ref and (v.valid_to is None or ref < v.valid_to)]
            ticker = (cur[-1] if cur else vers[-1]).ticker
        out.append(SecurityCoverage(
            security_id=sid, ticker=ticker, n_expected=len(exp), n_bars=len(got),
            pct=round(100.0 * len(got) / len(exp), 2) if exp else None,
            first_bar=min(have) if have else None, last_bar=last_bar, missing_sessions=missing, gaps=tuple(gaps),
            stale_sessions=sum(1 for d in exp if last_bar is None or d > last_bar),
            zero_volume_days=sum(1 for d in got if have[d] == 0)))
    return out
