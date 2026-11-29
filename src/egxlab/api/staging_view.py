"""Read-only staging view: research-only histories from a separate review home (see ``staging.expansion``).

Contract: a permitted history is shown only as dated closing prices with its source, currency, coverage, lineage and an
UNKNOWN price-basis warning. Nothing here feeds ranked returns, signals, portfolio accounting, forecasts or strategy
evaluation, and no candle or low/high is reconstructed. The view is offered only when the application runs in real
mode, so fictional demo data and real staged data never share a screen. The review home is opened read-only."""
from __future__ import annotations

import json
import os
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Any, Iterator

from egxlab.api import contracts as A
from egxlab.api.service import NotFound, ReadService, _date
from egxlab.config import ROOT, load_settings
from egxlab.db.store import Store

WARNINGS = [
    "Research-only data: not admitted for recommendations, forecasts, portfolio values or strategy tests.",
    "Price basis UNKNOWN: the provider's closing prices may or may not be adjusted for dividends and splits.",
    "Closing prices only: no open, high, low or candles are shown, because none are admitted.",
    "Yahoo-derived copies from different packages share one upstream; they do not confirm each other.",
    "The security list is today's listing snapshot, not a point-in-time history of what was listed.",
]

CONTEXT_ONLY = [
    "Macro annual values (World Bank) are context for reading, not point-in-time features for any test or decision.",
    "The single FX reference snapshot is one dated rate, not an FX history; it converts nothing in this application.",
    "Index levels are not company prices; no index level is staged as a security history here.",
]

# Uses the application never serves from staged histories, whatever the package or a gate says: the review home is a
# separate database that the report, forecast, risk, portfolio and recommendation code never opens.
NEVER = [
    ("returns_and_rankings", "Returns, rankings and screens", "Staged closes never feed returns or rankings: the price "
     "basis is UNKNOWN and the review home is not read by any calculation."),
    ("forecasts", "Forecasts", "Forecast models read only admitted prices of the configured home, never the review home."),
    ("risk", "Risk measures", "Volatility, downside and liquidity measures read only admitted prices, never staged closes."),
    ("portfolio_values", "Portfolio values", "Holdings are valued only with admitted report prices."),
    ("orders", "Orders and execution", "This program never places orders; staged closes are not tradable fills."),
    ("execution_backtest", "Execution backtest", "Strategy tests read only admitted prices of the configured home; a staged "
     "close with an UNKNOWN basis is never a backtest input, whatever a review file records."),
    ("recommendation", "Recommendations", "Recommendations come only from the daily report's admitted data; a staged "
     "history is never a recommendation input, whatever a review file records."),
]

# Research uses decided by the review home's own gates (``staging review-expansion``), in display order.
DECIDED = [("research_close_only", "Close-only research", {"SUITABLE_LIMITED"}),
           ("research_ohlc", "OHLC research and candles", set())]
STALE = ("The review decision was recorded for an earlier import of this series (its sessions differ); run "
         "`staging review-expansion` again.")


DEFAULT_CANDIDATE_PACKAGE = Path(
    os.environ.get("EGXLAB_CANDIDATE_PACKAGE") or (ROOT / "data" / "egx_price_integration_candidate_v4_20261016")
)
CHART_LABEL = "Reported closes only - price basis UNKNOWN - no open/high/low, no candlesticks"
# detail "uses": (use, key of the application's matrix decision). Forbidden uses map to ``NEVER`` keys.
CANDIDATE_USES = [("close_only_research", "research_close_only"), ("ohlc_replay", "research_ohlc"),
                  ("recommendations", "recommendation")]
CANDIDATE_FORBIDDEN = [("portfolio_valuation", "portfolio_values"), ("orders", "orders"),
                       ("production_backtest", "execution_backtest")]


class StagingService:
    def __init__(self, svc: ReadService, review_home: Path | None, bridge_home: Path | None = None,
                 collector_root: Path | None = None):
        self.svc = svc
        self.home = Path(review_home) if review_home else None
        self.bridge_home = Path(bridge_home) if bridge_home else None
        self.collector_root = Path(collector_root) if collector_root else None

    def _home_db(self) -> Path:
        if self.svc.mode != "real":
            raise NotFound("The staging review shows real research-only data, so it is not offered in demo mode.")
        if self.home is None:
            raise NotFound("No review home is configured (start the app with --staging-home).")
        return load_settings(None, mode="real", home=self.home).db_path

    def _check(self) -> Path:
        db = self._home_db()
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

    def _decision_doc(self) -> dict[str, Any] | None:
        d = self.home / "decisions" if self.home else None
        if not d or not d.is_dir():
            return None
        best = None
        for p in d.glob("expansion_review_*.json"):
            try:
                doc = json.loads(p.read_text(encoding="utf-8"))
                dec = doc["decision"]
            except (OSError, ValueError, KeyError):
                continue
            if best is None or str(dec.get("decided_at")) > str(best["decision"].get("decided_at")):   # by recorded time
                best = doc
        return best

    def _decision(self) -> dict[str, Any] | None:
        doc = self._decision_doc()
        return doc["decision"] if doc else None

    def _decision_rows(self) -> dict[str, dict[str, Any]]:
        doc = self._decision_doc()
        return {r["series_id"]: r for r in (doc or {}).get("rows") or [] if isinstance(r, dict) and r.get("series_id")}

    def _master(self) -> dict[str, Any] | None:
        from egxlab.staging.expansion_master import load_master

        return load_master(self.home)

    @staticmethod
    def _display_block(master: dict[str, Any] | None, entry: dict[str, Any] | None, isin: str | None, currency: str | None,
                       provider_type: str | None) -> tuple[str, str] | None:
        """The one display decision used by both the summary and a series' detail: (kind, reason) when the dated line
        must be withheld, else None. Withheld: an index level (never shown as a company price), an unresolved identity
        conflict in the security master (prices are not attributed to an unresolved identity), or a currency that
        contradicts the master. A same-name pair with distinct ISINs is a relationship, not a conflict, and stays
        drawable. Provenance and conflict details are always returned; only the points are withheld."""
        from egxlab.staging.expansion_master import identity_notes

        if (provider_type or "").upper() == "INDEX":
            return "index", ("The provider reports this series as an index level, not a company's share price, so it is "
                             "not drawn as one.")
        conflicts = [n for n in identity_notes(master, isin) if n.get("kind") == "conflict"]
        if conflicts:
            detail = (conflicts[0].get("detail") or {})
            why = detail.get("detail") if isinstance(detail, dict) else None
            return "identity", ("Unresolved identity conflict in the security master for this ISIN"
                                + (f" ({why})" if why else "") + ". No prices are attributed to it until the conflict is "
                                "resolved; its provenance and the conflict stay shown.")
        if entry and entry.get("currency_code") and currency and entry["currency_code"] != currency:
            return "currency", (f"Currency conflict: the staged series is in {currency} but the security master records "
                                f"{entry['currency_code']} for this ISIN. Nothing is drawn until the conflict is resolved.")
        return None

    @staticmethod
    def _flag(master: dict[str, Any] | None, isin: str | None) -> str | None:
        from egxlab.staging.expansion_master import identity_notes

        notes = identity_notes(master, isin)
        if not notes:
            return None
        if any(n.get("kind") == "conflict" for n in notes):           # a conflict is never hidden behind a relationship
            return "Unresolved identity conflict in the security master"
        n = notes[0]
        others = [t for t in (n.get("tickers") or []) if t]
        return f"Same name as {', '.join(others)}: a different ISIN, kept separate (not merged)"

    @staticmethod
    def _current(row: dict[str, Any] | None, series: dict[str, Any]) -> bool:
        """A review decision applies only to the import it was made for (same number of sessions and last session)."""
        return row is not None and row.get("n_rows") == series.get("n_rows") and \
            str(row.get("last_session") or "")[:10] == str(series.get("last_session") or "")[:10]

    def _uses(self, row: dict[str, Any] | None, blocked: str | None, series: dict[str, Any]) -> list[dict[str, Any]]:
        out = [{"use": "descriptive_display", "label": "Dated chart of reported closes (research-only view)",
                "decision": "BLOCKED" if blocked else "ALLOWED_LABELLED", "recorded": None,
                "reasons": [blocked] if blocked else ["Shown only as dated historical reported closes with source, currency, "
                                                      "coverage and an UNKNOWN price-basis warning."]}]
        current = self._current(row, series)
        for key, label, ok in DECIDED:
            val = (row or {}).get(key)
            if row is None or not current:
                why = "No review decision is recorded for this series (run `staging review-expansion`)." if row is None else STALE
                out.append({"use": key, "label": label, "decision": "NOT_DECIDED", "recorded": val, "reasons": [why]})
                continue
            out.append({"use": key, "label": label, "decision": "ALLOWED_LIMITED" if val in ok else "NOT_ALLOWED",
                        "recorded": val, "reasons": list(((row.get("reasons") or {}).get(key)) or [])})
        out += [{"use": k, "label": label, "decision": "NEVER", "recorded": (row or {}).get(k) if current else None,
                 "reasons": [why]} for k, label, why in NEVER]
        return out

    def bridge(self) -> A.Envelope[A.BridgeStatus]:
        """The offline collector bridge's status, read only (no import is started from here)."""
        if self.svc.mode != "real":
            raise NotFound("The collector bridge holds real research data, so it is not offered in demo mode.")
        if self.bridge_home is None:
            data = A.BridgeStatus(available=False, reason="No bridge home is configured (start the app with --bridge-home).",
                                  status=None)
        else:
            from egxlab.staging.collector_bridge import status

            st = status(self.bridge_home)
            data = A.BridgeStatus(available=st.get("state") != "NO_BRIDGE_HOME",
                                  reason=None if st.get("state") != "NO_BRIDGE_HOME" else st.get("note"), status=st)
        return A.Envelope[A.BridgeStatus](meta=self.svc.meta("STAGING_DESCRIPTIVE", notes=WARNINGS[:1]), data=data)

    @staticmethod
    def _history_sources() -> tuple[str, ...]:
        from egxlab.staging.expansion import SOURCE
        from egxlab.staging.pilot import SRC_HISTORY, SRC_YAHOO

        return (SOURCE, SRC_HISTORY, SRC_YAHOO, "collector_egx", "collector_yahoo")

    @classmethod
    def _current_history_rows(cls, s: Store) -> list[dict[str, Any]]:
        from egxlab.staging.core import is_current

        sources = cls._history_sources()
        placeholders = ",".join("?" for _ in sources)
        rows = [
            dict(r)
            for r in s.conn.execute(
                f"SELECT * FROM staged_series WHERE source IN ({placeholders}) ORDER BY source_symbol, series_id",
                sources,
            )
        ]
        return [r for r in rows if is_current(s, r)]

    def summary(self) -> A.Envelope[A.StagingSummary]:
        from egxlab.staging.expansion import ADAPTER_VERSION

        with self.store() as s:
            listed = self._current_history_rows(s)
            n = len(listed)
            rej = [dict(r) for r in s.conn.execute("SELECT kind, isin, detail, evidence FROM staged_issues WHERE kind LIKE "
                                                    "'EXPANSION_%' ORDER BY kind")]
            firsts = [r["first_session"] for r in listed if r.get("first_session")]
            lasts = [r["last_session"] for r in listed if r.get("last_session")]
            span = (min(firsts) if firsts else None, max(lasts) if lasts else None)
        rejected = [{"symbol": json.loads(r["evidence"]).get("symbol"), "code": r["kind"].removeprefix("EXPANSION_"),
                     "detail": r["detail"], "isin": r["isin"]} for r in rej]
        master = self._master()
        secs = (master or {}).get("securities") or {}
        rows = self._decision_rows()
        no_entry, kind = [], []
        withheld: dict[str, list[str]] = {"index": [], "identity": [], "currency": []}
        for r in listed:
            e = secs.get(r["isin"] or "")
            if master and not e:
                no_entry.append(r["source_symbol"])
            reported = ((json.loads(r["payload"]).get("provenance") or {}).get("instrument_type_reported_by_provider"))
            block = self._display_block(master, e, r["isin"], r["currency"], reported)
            if block:
                withheld[block[0]].append(r["source_symbol"])
            if e and reported and e.get("instrument_type") and reported.upper() not in ("EQUITY",) and e["instrument_type"] == "equity":
                kind.append({"symbol": r["source_symbol"], "provider_says": reported, "master_says": e["instrument_type"]})
        ccy, index_levels = withheld["currency"], withheld["index"]
        blocked = sum(len(v) for v in withheld.values())
        uses = [{"use": "descriptive_display", "label": "Dated chart of reported closes (research-only view)",
                 "allowed": n - blocked, "not_allowed": blocked,
                 "decision": "ALLOWED_LABELLED" if n - blocked > 0 else "BLOCKED"}]
        current = {r["series_id"]: rows[r["series_id"]] for r in listed
                   if self._current(rows.get(r["series_id"]), r)}
        undecided = n - len(current)
        for key, label, ok in DECIDED:
            got = sum(1 for row in current.values() if row.get(key) in ok)
            uses.append({"use": key, "label": label, "allowed": got, "not_allowed": n - got - undecided,
                         "not_decided": undecided,
                         "decision": "ALLOWED_LIMITED" if got else ("NOT_DECIDED" if undecided == n else "NOT_ALLOWED")})
        uses += [{"use": k, "label": label, "allowed": 0, "not_allowed": n, "decision": "NEVER", "basis": why}
                 for k, label, why in NEVER]
        notes = ([{"kind": r.get("kind"), "tickers": r.get("tickers"), "isins": r.get("isins"),
                   "currencies": r.get("currency_short_codes"), "reading": r.get("reading"), "merged": False}
                  for r in (master or {}).get("relationships") or []]
                 + [{"kind": "conflict", "detail": c, "merged": False} for c in (master or {}).get("conflicts") or []])
        data = A.StagingSummary(
            home_name=self.home.name if self.home else "", adapter=ADAPTER_VERSION, series=n, rejected=rejected,
            first_session=_date(span[0]), last_session=_date(span[1]), decision=self._decision(), warnings=WARNINGS,
            master=None if master is None else {
                "verified": True, "master_version": master.get("master_version"), "manifest_sha256": master.get("manifest_sha256"),
                "files": master.get("files"), "securities": len(secs), "limitations": master.get("limitations"),
                "content_sha256": master.get("content_sha256")},
            identity_notes=notes,
            unresolved={"names_document": "verified" if master else "absent (run `staging import-expansion-master`)",
                        "series_without_master_entry": no_entry, "currency_conflicts": ccy,
                        "index_levels_withheld": index_levels, "identity_conflicts": withheld["identity"],
                        "provider_type_disagreements": kind,
                        "not_established": ["historical security master (listing/delisting, ticker changes)",
                                            "verified trading calendar for the staged sessions",
                                            "adjustment basis of the provider's closes",
                                            "complete corporate-action events (provider lists are unverified)",
                                            "reliable open/high/low (not staged)"]},
            uses=uses, context_only=CONTEXT_ONLY)
        return A.Envelope[A.StagingSummary](meta=self.svc.meta("STAGING_DESCRIPTIVE", notes=WARNINGS[:1]), data=data)

    def series_list(self) -> A.Envelope[list[A.StagingSeriesRow]]:
        with self.store() as s:
            rows = self._current_history_rows(s)
        master = self._master()
        secs = (master or {}).get("securities") or {}
        out = []
        for r in rows:
            ident = (json.loads(r["payload"]).get("provenance") or {}).get("identity") or {}
            e = secs.get(r["isin"] or "") or {}
            out.append(A.StagingSeriesRow(series_id=r["series_id"], symbol=r["source_symbol"], isin=r["isin"],
                                          currency=r["currency"], first_session=_date(r["first_session"]),
                                          last_session=_date(r["last_session"]), n_rows=r["n_rows"],
                                          price_basis=r["price_basis"], listing_status=ident.get("listing_status"),
                                          name_en=e.get("name_en"), name_ar=e.get("name_ar"),
                                          identity_flag=self._flag(master, r["isin"])))
        return A.Envelope[list[A.StagingSeriesRow]](meta=self.svc.meta("STAGING_DESCRIPTIVE", notes=WARNINGS[:1]), data=out)

    def series(self, series_id: str) -> A.Envelope[A.StagingSeries]:
        from egxlab.staging.core import bars_of, issue_applies, issues
        from egxlab.staging.expansion import SOURCE

        sources = self._history_sources()
        placeholders = ",".join("?" for _ in sources)
        with self.store() as s:
            r = s.conn.execute(
                f"SELECT * FROM staged_series WHERE series_id=? AND source IN ({placeholders})",
                (series_id, *sources),
            ).fetchone()
            if r is None:
                raise NotFound("No such staged series in the review home.")
            r = dict(r)
            bars = bars_of(s, series_id)
            open_issues = [
                {"kind": i["kind"], "severity": i["severity"], "detail": i["detail"]}
                for i in issues(s, r["isin"])
                if issue_applies(i, series_id)
            ]
            sel = s.conn.execute("SELECT derivation_hash, selected_at, raw_key FROM staged_series_selection WHERE series_id=? "
                                 "ORDER BY seq DESC LIMIT 1", (series_id,)).fetchone()
        from egxlab.staging.expansion_master import identity_notes

        pay = json.loads(r["payload"])
        master = self._master()
        entry = ((master or {}).get("securities") or {}).get(r["isin"] or "")
        block = self._display_block(master, entry, r["isin"], r["currency"],
                                    (pay.get("provenance") or {}).get("instrument_type_reported_by_provider"))
        blocked = block[1] if block else None
        pts = [] if blocked else [A.PricePoint(session=date.fromisoformat(b["session"]), close=float(b["close"]))
                                  for b in bars if b["close"] not in (None, "")]
        prov = pay.get("derivation") or {}
        derivation = dict(prov)
        if r["source"] != SOURCE:
            derivation["source"] = r["source"]
        prov = pay.get("provenance") or {}
        data = A.StagingSeries(
            series_id=series_id, symbol=r["source_symbol"], isin=r["isin"], currency=r["currency"],
            price_basis=r["price_basis"], price_field=pay.get("price_field") or "close", points=pts,
            first_session=_date(r["first_session"]), last_session=_date(r["last_session"]), n_rows=r["n_rows"],
            source_url=pay.get("source_url"), observations=prov.get("observations") or [],
            derivation=derivation, provider_events=list(pay.get("provider_actions") or []),
            notes=list(pay.get("notes") or []), issues=open_issues, identity=prov.get("identity") or {},
            provider_instrument_type=prov.get("instrument_type_reported_by_provider"), warnings=WARNINGS,
            names=entry, identity_notes=identity_notes(master, r["isin"]),
            selection=dict(sel) | {"derivation_index_sha256": prov.get("derivation_index_sha256")} if sel else None,
            uses=self._uses(self._decision_rows().get(series_id), blocked, r), display_blocked=blocked)
        return A.Envelope[A.StagingSeries](meta=self.svc.meta("STAGING_DESCRIPTIVE", notes=WARNINGS[:1]), data=data)


    # ----------------------------------------------------------------------------- price-candidate histories
    def _commands(self) -> list[str]:
        home = f"--review-home {self.home}"
        col = f"--collector-root {self.collector_root}" if self.collector_root else "--collector-root <collector>"
        base = "egxlab staging price-candidate"
        return [f"{base} import {home}", f"{base} verify-raw {home} {col}", f"{base} reconcile {home}",
                f"{base} status {home}"]

    def _candidate_status(self) -> dict[str, Any] | None:
        """``candidate_status`` of the review home, or None when the home has no database yet (read only)."""
        from egxlab.staging import candidate_integration as CI

        if not self._home_db().exists():
            return None
        with self.store() as s:
            return CI.candidate_status(s)

    def candidates(self) -> A.Envelope[A.CandidateList]:
        from egxlab.staging import price_candidate as PC

        st = self._candidate_status() or {"label": PC.LABEL, "package_version": PC.PACKAGE_VERSION,
                                          "manifest_sha256": PC.PINNED_MANIFEST_SHA256, "histories": [],
                                          "provenance_clarifications": [], "forbidden": []}
        data = A.CandidateList(
            imported=bool(st["histories"]), label=st["label"], package_version=st["package_version"],
            manifest_sha256=st["manifest_sha256"], histories=st["histories"],
            provenance_clarifications=st["provenance_clarifications"],
            forbidden=list(st["forbidden"]) + [label for _, label, _ in NEVER], commands=self._commands())
        return A.Envelope[A.CandidateList](meta=self.svc.meta("STAGING_DESCRIPTIVE", notes=WARNINGS[:1]), data=data)

    def candidate(self, series_id: str) -> A.Envelope[A.CandidateDetail]:
        from egxlab.staging import candidate_integration as CI
        from egxlab.staging import price_candidate as PC
        from egxlab.staging.core import bars_of

        none = NotFound("No such candidate history in the review home.")
        with self.store() as s:
            hist = next((h for h in CI.candidate_status(s)["histories"] if h["series_id"] == series_id), None)
            if hist is None:
                raise none
            bars = bars_of(s, series_id)
            returns, refused = None, None
            try:
                returns = PC.research_returns(s, series_id, PC.RESEARCH_USE)    # the only source of returns
            except PC.UseDenied as e:
                refused = str(e)
        never = {k: why for k, _, why in NEVER}
        uses = [{"use": "descriptive_charts", "package_decision": hist["package_eligibility"].get("descriptive_charts", "DENIED"),
                 "application_decision": "ALLOWED_LABELLED", "reasons": [CHART_LABEL]}]
        uses += [{"use": use, "package_decision": hist["package_eligibility"].get(use, "DENIED"),
                  "application_decision": hist["application_use"].get(key), "reasons": list(hist["application_reasons"].get(key) or [])}
                 for use, key in CANDIDATE_USES]
        uses += [{"use": use, "package_decision": "DENIED", "application_decision": "NEVER", "reasons": [never[key]]}
                 for use, key in CANDIDATE_FORBIDDEN]
        data = A.CandidateDetail(
            history=hist, chart_label=CHART_LABEL,
            points=[A.PricePoint(session=date.fromisoformat(b["session"]), close=float(b["close"])) for b in bars
                    if b["close"] not in (None, "")],
            volume=[A.VolumePoint(session=date.fromisoformat(b["session"]),
                                  volume=None if b["volume"] in (None, "") else int(b["volume"])) for b in bars],
            returns=returns, returns_refused=refused, uses=uses)
        return A.Envelope[A.CandidateDetail](meta=self.svc.meta("STAGING_DESCRIPTIVE", notes=WARNINGS[:1]), data=data)


__all__ = ["StagingService", "WARNINGS", "DEFAULT_CANDIDATE_PACKAGE"]
