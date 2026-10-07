"""Read-only staging view: research-only histories from a separate review home (see ``staging.expansion``).

Contract: a permitted history is shown only as dated closing prices with its source, currency, coverage, lineage and an
UNKNOWN price-basis warning. Nothing here feeds ranked returns, signals, portfolio accounting, forecasts or strategy
evaluation, and no candle or low/high is reconstructed. The view is offered only when the application runs in real
mode, so fictional demo data and real staged data never share a screen. The review home is opened read-only."""
from __future__ import annotations

import json
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Any, Iterator

from egxlab.api import contracts as A
from egxlab.api.service import NotFound, ReadService, _date
from egxlab.config import load_settings
from egxlab.db.store import Store

WARNINGS = [
    "Research-only data: not admitted for recommendations, forecasts, portfolio values or strategy tests.",
    "Price basis UNKNOWN: the provider's closing prices may or may not be adjusted for dividends and splits.",
    "Closing prices only: no open, high, low or candles are shown, because none are admitted.",
    "Yahoo-derived copies from different packages share one upstream; they do not confirm each other.",
    "The security list is today's listing snapshot, not a point-in-time history of what was listed.",
]


class StagingService:
    def __init__(self, svc: ReadService, review_home: Path | None):
        self.svc = svc
        self.home = Path(review_home) if review_home else None

    def _check(self) -> Path:
        if self.svc.mode != "real":
            raise NotFound("The staging review shows real research-only data, so it is not offered in demo mode.")
        if self.home is None:
            raise NotFound("No review home is configured (start the app with --staging-home).")
        db = load_settings(None, mode="real", home=self.home).db_path
        if not db.exists():
            raise NotFound("The configured review home has no database yet (run `staging import-expansion`).")
        return db

    @contextmanager
    def store(self) -> Iterator[Store]:
        s = Store.open_readonly(self._check())
        try:
            yield s
        finally:
            s.close()

    def _decision(self) -> dict[str, Any] | None:
        d = self.home / "decisions" if self.home else None
        if not d or not d.is_dir():
            return None
        best = None
        for p in d.glob("expansion_review_*.json"):
            try:
                dec = json.loads(p.read_text(encoding="utf-8"))["decision"]
            except (OSError, ValueError, KeyError):
                continue
            if best is None or str(dec.get("decided_at")) > str(best.get("decided_at")):   # by recorded time, not name
                best = dec
        return best

    def summary(self) -> A.Envelope[A.StagingSummary]:
        from egxlab.staging.expansion import ADAPTER_VERSION, SOURCE

        with self.store() as s:
            n = s.conn.execute("SELECT COUNT(*) FROM staged_series WHERE source=?", (SOURCE,)).fetchone()[0]
            rej = [dict(r) for r in s.conn.execute("SELECT kind, isin, detail, evidence FROM staged_issues WHERE kind LIKE "
                                                    "'EXPANSION_%' ORDER BY kind")]
            span = s.conn.execute("SELECT MIN(first_session), MAX(last_session) FROM staged_series WHERE source=?",
                                  (SOURCE,)).fetchone()
        rejected = [{"symbol": json.loads(r["evidence"]).get("symbol"), "code": r["kind"].removeprefix("EXPANSION_"),
                     "detail": r["detail"], "isin": r["isin"]} for r in rej]
        data = A.StagingSummary(home_name=self.home.name if self.home else "", adapter=ADAPTER_VERSION, series=n,
                                rejected=rejected, first_session=_date(span[0]), last_session=_date(span[1]),
                                decision=self._decision(), warnings=WARNINGS)
        return A.Envelope[A.StagingSummary](meta=self.svc.meta("STAGING_DESCRIPTIVE", notes=WARNINGS[:1]), data=data)

    def series_list(self) -> A.Envelope[list[A.StagingSeriesRow]]:
        from egxlab.staging.expansion import SOURCE

        with self.store() as s:
            rows = [dict(r) for r in s.conn.execute(
                "SELECT series_id, source_symbol, isin, currency, first_session, last_session, n_rows, price_basis, payload "
                "FROM staged_series WHERE source=? ORDER BY source_symbol", (SOURCE,))]
        out = []
        for r in rows:
            ident = (json.loads(r["payload"]).get("provenance") or {}).get("identity") or {}
            out.append(A.StagingSeriesRow(series_id=r["series_id"], symbol=r["source_symbol"], isin=r["isin"],
                                          currency=r["currency"], first_session=_date(r["first_session"]),
                                          last_session=_date(r["last_session"]), n_rows=r["n_rows"],
                                          price_basis=r["price_basis"], listing_status=ident.get("listing_status")))
        return A.Envelope[list[A.StagingSeriesRow]](meta=self.svc.meta("STAGING_DESCRIPTIVE", notes=WARNINGS[:1]), data=out)

    def series(self, series_id: str) -> A.Envelope[A.StagingSeries]:
        from egxlab.staging.core import bars_of, issues
        from egxlab.staging.expansion import SOURCE

        with self.store() as s:
            r = s.conn.execute("SELECT * FROM staged_series WHERE series_id=? AND source=?", (series_id, SOURCE)).fetchone()
            if r is None:
                raise NotFound("No such staged series in the review home.")
            r = dict(r)
            bars = bars_of(s, series_id)
            open_issues = [{"kind": i["kind"], "severity": i["severity"], "detail": i["detail"]} for i in issues(s, r["isin"])]
        pay = json.loads(r["payload"])
        pts = [A.PricePoint(session=date.fromisoformat(b["session"]), close=float(b["close"])) for b in bars
               if b["close"] not in (None, "")]
        prov = pay.get("provenance") or {}
        data = A.StagingSeries(
            series_id=series_id, symbol=r["source_symbol"], isin=r["isin"], currency=r["currency"],
            price_basis=r["price_basis"], price_field=pay.get("price_field") or "close", points=pts,
            first_session=_date(r["first_session"]), last_session=_date(r["last_session"]), n_rows=r["n_rows"],
            source_url=pay.get("source_url"), observations=prov.get("observations") or [],
            derivation=pay.get("derivation") or {}, provider_events=list(pay.get("provider_actions") or []),
            notes=list(pay.get("notes") or []), issues=open_issues, identity=prov.get("identity") or {},
            provider_instrument_type=prov.get("instrument_type_reported_by_provider"), warnings=WARNINGS)
        return A.Envelope[A.StagingSeries](meta=self.svc.meta("STAGING_DESCRIPTIVE", notes=WARNINGS[:1]), data=data)


__all__ = ["StagingService", "WARNINGS"]
