"""Read models for the local API. Values come from the existing services and stored records; nothing here computes a
financial number. Report-scoped views copy the stored ``DailyReport`` body; price history is read up to the report's own
session only; wording comes from ``ui.plain`` (which never invents numbers).

Every read opens a read-only store handle for the duration of the call (no writer lock, ``query_only``)."""
from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Iterator

from egxlab import contracts as C
from egxlab.api import contracts as A
from egxlab.config import ROOT, Settings
from egxlab.db.store import Store
from egxlab.ui import helpers as H
from egxlab.ui import plain

DASH = H.DASH


class NotFound(Exception):
    pass


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _plain(items: list[dict[str, str]]) -> list[A.Plain]:
    return [A.Plain(category=i.get("category", ""), text=i.get("text", ""), raw=i.get("raw", "")) for i in items]


def _num(v: Any) -> A.Num:
    if v is None or isinstance(v, (int, float, str)):
        return v
    return str(v)


def _date(v: Any) -> date | None:
    if v in (None, "", DASH):
        return None
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def _nonzero(v: Any) -> bool:
    try:
        return Decimal(str(v)) != 0
    except (InvalidOperation, ValueError):
        return False


class ReadService:
    """One home, one mode. ``settings`` is fixed at server start: no request can choose another path."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.mode: str = settings.mode
        from egxlab.pipeline import origins_for

        self.origins = origins_for(self.mode)
        self._lock = threading.Lock()
        self._reports_key: tuple[Any, ...] | None = None
        self._reports: list[Any] = []

    # ------------------------------------------------------------------ plumbing
    @contextmanager
    def store(self) -> Iterator[Store]:
        if not self.settings.db_path.exists():
            raise NotFound(f"no database in this home yet ({self.settings.db_path.name})")
        s = Store.open_readonly(self.settings.db_path)
        try:
            yield s
        finally:
            s.close()

    def meta(self, context: A.Context, report: A.ReportRef | None = None, notes: list[str] | None = None) -> A.Meta:
        return A.Meta(mode=self.mode, demo=self.mode == "demo", origins=sorted(o.value for o in self.origins),
                      context=context, generated_at=_now(), report=report, notes=notes or [])

    def _all_reports(self, s: Store) -> list[Any]:
        """Stored reports newest first. Cached on (count, newest recorded_at): reports are append-only and immutable."""
        row = s.conn.execute("SELECT COUNT(*), MAX(recorded_at) FROM docs WHERE kind='DailyReport'").fetchone()
        key = (str(self.settings.db_path), row[0], row[1])
        with self._lock:
            if key != self._reports_key:
                self._reports = H.list_reports(s)
                self._reports_key = key
            return list(self._reports)

    def _visible(self, s: Store) -> tuple[list[Any], int]:
        allowed = {o.value for o in self.origins}
        reps = self._all_reports(s)
        vis = [r for r in reps if r.origin.value in allowed]
        return vis, len(reps) - len(vis)

    def _ref(self, r: Any, vis: list[Any]) -> A.ReportRef:
        prof = r.body.get("profile") or {}
        same = [x for x in vis if (x.body.get("profile") or {}).get("id") == prof.get("id")]
        return A.ReportRef(report_id=r.report_id, as_of_session=r.as_of_session, issued_at=r.issued_at,
                           origin=r.origin.value, profile_id=prof.get("id"), profile_label=prof.get("label"),
                           profile_version=str(prof["version"]) if prof.get("version") is not None else None,
                           strategy=r.body.get("strategy"), clock=r.body.get("clock"),
                           is_latest=bool(same) and same[0].report_id == r.report_id)

    def _report(self, s: Store, report_id: str) -> tuple[Any, A.ReportRef]:
        vis, _ = self._visible(s)
        for r in vis:
            if r.report_id == report_id:
                return r, self._ref(r, vis)
        raise NotFound(f"report {report_id} is not stored in this home (or belongs to another data origin)")

    # ------------------------------------------------------------------ reports
    def reports(self) -> A.Envelope[A.ReportList]:
        with self.store() as s:
            vis, excluded = self._visible(s)
            refs = [self._ref(r, vis) for r in vis]
        profiles = sorted({r.profile_label or r.profile_id or "" for r in refs} - {""})
        notes = [f"{excluded} stored reports belong to another data origin and are not shown in {self.mode} mode."] if excluded else []
        return A.Envelope[A.ReportList](meta=self.meta("REPORT_SNAPSHOT", notes=notes),
                                        data=A.ReportList(reports=refs, profiles=profiles, excluded_other_origin=excluded))

    @staticmethod
    def _brief(c: dict[str, Any], primary: int, n_reasons: int = 3) -> A.CardBrief:
        a = plain.action_info(c.get("action"))
        fc = (c.get("forecasts") or {}).get(str(primary)) or {}
        has_fc = bool(fc) and not fc.get("abstain_reason") and (fc.get("quantiles") or {}).get("q50") is not None
        status = "NONE" if c.get("price") is None else ("STALE" if c.get("stale") else "CURRENT")
        name = c.get("name_en") or c.get("name_ar") or c["ticker"]
        reasons = plain.reason_points(c.get("reason") or "", c.get("coverage_flags")) if n_reasons else []
        return A.CardBrief(security_id=c["security_id"], ticker=c["ticker"], name_en=c.get("name_en") or None,
                           name_ar=c.get("name_ar") or None, display_name=name, action=c.get("action") or "ABSTAIN",
                           action_label=a["label"], action_explain=a["explain"], price=_num(c.get("price")),
                           price_session=_date(c.get("price_session")), price_status=status,
                           held_shares=_num(c.get("held_shares")) if _nonzero(c.get("held_shares")) else None,
                           net_opportunity=_num(c.get("net_opportunity")), forecast_available=has_fc,
                           risk_level=(c.get("risk") or {}).get("level"), reasons=_plain(reasons[:n_reasons]))

    @staticmethod
    def _book(bk: dict[str, Any]) -> A.Book:
        return A.Book(equity=_num(bk.get("equity")), available_cash=_num(bk.get("available_cash")),
                      holdings_value=_num(bk.get("holdings_value")), cash_settled=_num(bk.get("cash_settled")),
                      pending_net=_num(bk.get("pending_net")), receivables=_num(bk.get("receivables")),
                      realized_pnl=_num(bk.get("realized_pnl")), fees_total=_num(bk.get("fees_total")),
                      positions=len(bk.get("positions") or {}), warnings=[str(w) for w in bk.get("warnings") or []])

    @staticmethod
    def _news(c: dict[str, Any]) -> list[A.NewsItem]:
        out = []
        for n in H.news_rows(c):
            mech = n["mechanism"]
            ai = bool(mech) and not mech.lower().startswith("ai interpretation unavailable")
            out.append(A.NewsItem(security_id=c["security_id"], ticker=c["ticker"],
                                  company=c.get("name_en") or c.get("name_ar") or "", fact=n["fact"],
                                  sources=n["sources"], interpretation=mech if ai else None))
        return out

    def overview(self, report_id: str) -> A.Envelope[A.Overview]:
        with self.store() as s:
            r, ref = self._report(s, report_id)
        b = r.body
        primary = int(b["primary_horizon"])
        counts = counts_of(b)
        attention = [c for c in b["cards"] if _nonzero(c.get("held_shares")) and (c.get("action") == "ABSTAIN" or c.get("stale"))]
        narr = b.get("narrative") or {}
        data = A.Overview(
            counts=counts, all_blocked=bool(counts.in_report) and counts.abstentions >= counts.in_report,
            notes=_plain([plain.report_flag_info(f) for f in b["coverage"].get("flags", [])]),
            opportunities=[self._brief(c, primary, 1) for c in H.opportunities(b)],
            book=self._book(b["book"]), holdings_need_attention=[self._brief(c, primary, 3) for c in attention],
            news=[n for c in b["cards"] for n in self._news(c)],
            cost_model_label=(b.get("cost_model") or {}).get("label", ""), narrative=narr.get("text"),
            narrative_source=narr.get("source"), primary_horizon=primary)
        return A.Envelope[A.Overview](meta=self.meta("REPORT_SNAPSHOT", ref), data=data)

    # ------------------------------------------------------------------ securities
    def securities(self, report_id: str) -> A.Envelope[A.SecurityList]:
        with self.store() as s:
            r, ref = self._report(s, report_id)
        primary = int(r.body["primary_horizon"])
        cards = [self._brief(c, primary, 1) for c in r.body["cards"]]
        return A.Envelope[A.SecurityList](meta=self.meta("REPORT_SNAPSHOT", ref),
                                          data=A.SecurityList(securities=cards, total=len(cards)))

    @staticmethod
    def _horizon(c: dict[str, Any], h: int) -> A.HorizonForecast:
        v = H.forecast_view(c, h)
        kind = v["kind"]
        if kind in ("none", "abstained"):
            reason = v.get("reason") or ""
            return A.HorizonForecast(horizon=h, kind=kind, model=v.get("model"),
                                     semantics="No forecast is stored for this horizon; nothing is filled in.",
                                     reasons=_plain([plain.explain_item(x) for x in plain.split_blockers(reason)] if reason else []))
        model = str(v.get("model") or "")
        basis = ("historical_return_quantiles" if ".empirical." in model else "lognormal_model" if ".lognormal." in model
                 else "model_estimate")
        source = {
            "historical_return_quantiles": (f"taken from this security's own past {h}-session price moves (historical-return "
                                            "quantiles, measured in sample). They describe how its price moved before, not "
                                            "how often these forecasts were right"),
            "lognormal_model": ("estimated by a lognormal model of recent daily returns; their coverage is nominal, holding "
                                "only if the model's assumptions (no fat tails, steady volatility) are right"),
            "model_estimate": "model-estimated; their coverage is nominal, as the model intends it",
        }[basis]
        record = ("Measured coverage, where any exists, comes only from matured scored forecasts and is shown separately. "
                  "Not limits or guarantees, and not a path.")
        sem = {"90": (f"Middle estimate (median) of the price {h} sessions after the report, with a central 90% interval "
                      f"(q05 to q95) and a central 50% interval (q25 to q75) {source}. {record}"),
               "50": (f"Middle estimate of the price {h} sessions after the report with a central 50% interval (q25 to q75) "
                      f"{source}. A 90% interval is not supported by enough independent history, so none is shown. {record}"),
               "median": f"Only a middle estimate of the price {h} sessions after the report is stored; no range is supported."}[kind]
        return A.HorizonForecast(horizon=h, kind=kind, median=_num(v["median"]), low90=_num(v["low90"]),
                                 high90=_num(v["high90"]), low50=_num(v["low50"]), high50=_num(v["high50"]),
                                 anchor=_num(v["anchor"]), model=v.get("model"), evidence=v.get("evidence"), semantics=sem,
                                 interval_basis=basis if kind in ("90", "50") else None)

    @staticmethod
    def _calibration(cb: dict[str, Any], primary: int) -> A.Calibration | None:
        """Measured coverage from matured, scored forecasts only (``confidence_basis`` of the report), or None. It is pooled
        across every followed security for the primary model at the primary horizon; it says so, and it is never
        presented as this security's record or as applying to other horizons."""
        if not cb.get("n_scored"):
            return None
        from egxlab.pipeline import PRIMARY_MODEL

        nominal = cb.get("nominal")
        interval = str(cb.get("interval") or "").removeprefix("coverage_") or None
        return A.Calibration(
            horizon=primary, nominal=None if nominal is None else float(nominal),
            empirical_coverage=None if cb.get("empirical_coverage") is None else float(cb["empirical_coverage"]),
            n_scored=int(cb["n_scored"]), n_effective=_num(cb.get("n_effective")),
            scope="pooled_all_followed_securities", model=PRIMARY_MODEL, interval=interval,
            sample=(f"Measured on matured, scored forecasts pooled across all followed securities, for the {primary}-session "
                    f"horizon only ({PRIMARY_MODEL}): {cb['n_scored']} scored forecasts, about {cb.get('n_effective', '?')} "
                    "independent because their windows overlap. It describes how often the stored range contained the "
                    "outcome: not this security alone, not other horizons, and not the direction of the price."))

    def security(self, report_id: str, security_id: str) -> A.Envelope[A.SecurityDetail]:
        with self.store() as s:
            r, ref = self._report(s, report_id)
        b = r.body
        c = next((x for x in b["cards"] if x["security_id"] == security_id), None)
        if c is None:
            raise NotFound(f"security {security_id} is not in report {report_id}")
        primary = int(b["primary_horizon"])
        horizons = sorted({int(h) for h in (c.get("forecasts") or {})} | {int(h) for h in b.get("horizons") or []})
        cb = b["coverage"].get("confidence_basis") or {}
        calib = self._calibration(cb, primary)
        conf = plain.confidence_info(c.get("confidence"))
        label = conf["label"]
        if cb.get("n_scored") and (c.get("confidence") or "NONE") == "NONE":
            label = "Not rated for this security (no main-horizon forecast)"
        risk = c.get("risk") or {}
        ri = plain.risk_info(risk.get("level"))
        data = A.SecurityDetail(
            card=self._brief(c, primary, 0),
            recommendation_reasons=_plain(plain.reason_points(c.get("reason") or "", c.get("coverage_flags"))),
            proposed_qty_change=_num(c.get("proposed_qty_change")) if _nonzero(c.get("proposed_qty_change")) else None,
            modeled_round_trip=c.get("modeled_round_trip"), cost_model_label=(b.get("cost_model") or {}).get("label", ""),
            primary_horizon=primary, forecasts=[self._horizon(c, h) for h in horizons],
            forecast_note=("Forecasts are endpoint estimates for each horizon. No path between today's price and the "
                           "horizon is forecast or drawn."),
            calibration=calib, confidence_label=label, confidence_explain=conf["explain"],
            risk=A.Risk(level=risk.get("level"), label=ri["label"], explain=ri["explain"],
                        volatility_ann=_num(risk.get("volatility_ann")), downside_q05_20d=_num(risk.get("downside_q05_20d")),
                        concentration=_num(risk.get("concentration")), days_to_exit=_num(risk.get("days_to_exit")),
                        vetoes=_plain([plain.explain_item(v) for v in risk.get("vetoes") or []])),
            exit_conditions=[str(e) for e in c.get("exit_conditions") or []], news=self._news(c),
            technical={"security_id": c["security_id"], "recommendation_id": c.get("recommendation_id"),
                       "reason": c.get("reason"), "coverage_flags": c.get("coverage_flags"), "net_basis": c.get("net_basis"),
                       "forecasts": H.horizon_rows(c)})
        return A.Envelope[A.SecurityDetail](meta=self.meta("REPORT_SNAPSHOT", ref), data=data)

    def prices(self, report_id: str, security_id: str, n: int = 250) -> A.Envelope[A.PriceHistory]:
        from egxlab.marketdata import bars_asof

        n = max(1, min(int(n), 2000))
        with self.store() as s:
            r, ref = self._report(s, report_id)
            if not any(c["security_id"] == security_id for c in r.body["cards"]):
                raise NotFound(f"security {security_id} is not in report {report_id}")
            # what the report could know: bars up to its session, as known when it was issued (by its own clock), so a
            # later correction of an earlier session never changes an old report's chart
            knowledge = "available" if r.body.get("clock") == "available" else "recorded"
            df = bars_asof(s, r.issued_at, knowledge=knowledge, security_ids=[security_id], origins=list(self.origins),
                           end=r.as_of_session)
            origins = H.security_origins(s).get(security_id)
        fields: list[str] = []
        points: list[A.PricePoint] = []
        if not df.empty:
            fields = [f for f in ("open", "high", "low", "close", "volume") if f in df.columns and df[f].notna().any()]
            d = df.dropna(subset=["close"]).sort_values("session").tail(n)
            points = [A.PricePoint(session=_date(row.session), close=float(row.close)) for row in d.itertuples()]
        note = (f"Closing prices from admitted price records up to the report session {r.as_of_session}; later prices are "
                "not read for this report. Shown as a dated line: no candles are drawn"
                + (" because only closing prices are stored." if fields and not {"open", "high", "low"} <= set(fields) else "."))
        return A.Envelope[A.PriceHistory](
            meta=self.meta("STORED_HISTORY", ref),
            data=A.PriceHistory(security_id=security_id, currency="EGP", until=r.as_of_session, fields=fields,
                                points=points, origin_label=H.origin_label(origins), note=note))

    # ------------------------------------------------------------------ portfolio
    def portfolio(self, report_id: str) -> A.Envelope[A.Portfolio]:
        with self.store() as s:
            r, ref = self._report(s, report_id)
        b = r.body
        cards = {c["security_id"]: c for c in b["cards"]}
        pos = []
        for sid, q in sorted((b["book"].get("positions") or {}).items()):
            c = cards.get(sid, {})
            pos.append(A.PositionRow(security_id=sid, ticker=c.get("ticker", sid),
                                     display_name=c.get("name_en") or c.get("name_ar") or c.get("ticker", sid),
                                     shares=_num(q), last_price=_num(c.get("price")), price_session=_date(c.get("price_session")),
                                     price_status="NONE" if c.get("price") is None else ("STALE" if c.get("stale") else "CURRENT")))
        prop = b.get("proposal") or {}
        rows = [A.ProposalRow(security_id=p["security_id"], ticker=cards.get(p["security_id"], {}).get("ticker", p["security_id"]),
                              current_qty=_num(p.get("current_qty")), target_qty=_num(p.get("target_qty")),
                              est_price=_num(p.get("est_price")), est_cost=_num(p.get("est_cost")), reason=str(p.get("reason", "")),
                              funding=p.get("funding"), target_value=_num(p.get("target_value")),
                              unfunded_value=_num(p.get("unfunded_value")))
                for p in H.proposal_changes(prop)]
        paper = b.get("paper")
        data = A.Portfolio(
            book=self._book(b["book"]), positions=pos, proposal=rows, constraints=list(prop.get("constraints_applied") or []),
            conditions=list(prop.get("blocked") or []),
            cost_model_label=(b.get("cost_model") or {}).get("label", ""),
            practice=None if not paper else {"simulation": True, "equity": paper.get("equity"),
                                             "cash_settled": paper.get("cash_settled"), "events": paper.get("events"),
                                             "positions": paper.get("positions") or {}},
            profile=b.get("profile") or {},
            entries_note=("Totals here are as recorded in this report. Trades and cash you record now appear in the history "
                          "at once and in these totals after the next daily report."))
        return A.Envelope[A.Portfolio](meta=self.meta("REPORT_SNAPSHOT", ref), data=data)

    def equity_history(self) -> A.Envelope[list[A.EquityPoint]]:
        with self.store() as s:
            vis, _ = self._visible(s)
        newest: dict[Any, Any] = {}
        for r in vis:
            if r.as_of_session not in newest or r.issued_at > newest[r.as_of_session].issued_at:
                newest[r.as_of_session] = r
        pts = [A.EquityPoint(session=r.as_of_session, equity=float(r.body["book"]["equity"]), report_id=r.report_id)
               for r in sorted(newest.values(), key=lambda x: x.as_of_session) if r.body["book"].get("equity") is not None]
        return A.Envelope[list[A.EquityPoint]](
            meta=self.meta("REPORT_SNAPSHOT", notes=["Total value exactly as recorded in each stored report (the newest "
                                                     "report of each session)."]), data=pts)

    def ledger(self) -> A.Envelope[A.Ledger]:
        from egxlab.ledger.writer import events

        with self.store() as s:
            evs = [e for e in events(s, C.Lane.ACTUAL, self.settings.account_id) if e.origin in self.origins]
            vis, _ = self._visible(s)
        names: dict[str, str] = {}
        for r in vis[:1]:
            names = {c["security_id"]: c["ticker"] for c in r.body["cards"]}
        corrected_by = {e.reference_id: e.event_id for e in evs
                        if e.event_type == C.LedgerEventType.CORRECTION and e.reference_id}
        plain_rows = {r["Event ID"]: r for r in H.ledger_plain_rows(evs, names)}
        rows = []
        for e in evs:
            pr = plain_rows[e.event_id]
            rows.append(A.LedgerRow(event_id=e.event_id, date=e.event_date, type=e.event_type.value, what=pr["What happened"],
                                    amount=_num(e.amount), fees=_num(e.fees), status=pr["Status"], note=e.note or "",
                                    corrects=e.reference_id if e.event_type == C.LedgerEventType.CORRECTION else None,
                                    corrected_by=corrected_by.get(e.event_id)))
        rows.sort(key=lambda x: (x.date, x.event_id), reverse=True)
        correctable = [{"event_id": x.event_id, "label": f"{x.date} · {x.what}" + (f" · {x.note}" if x.note else "")}
                       for x in rows if x.type != "CORRECTION" and x.corrected_by is None]
        return A.Envelope[A.Ledger](
            meta=self.meta("LIVE_RECORDS", notes=["Live records: new entries change report totals only at the next report."]),
            data=A.Ledger(rows=rows, correctable=correctable, account_id=self.settings.account_id,
                          note="Recording is not ordering. Corrections are added as new entries; nothing is overwritten."))

    def risk_profiles(self, report_id: str | None) -> A.Envelope[A.RiskProfiles]:
        ref = None
        prof = None
        if report_id:
            with self.store() as s:
                r, ref = self._report(s, report_id)
            prof = r.body.get("profile")
        rows = [A.RiskProfileRow(profile_id=p.profile_id, label=p.label, version=str(p.version), max_positions=p.max_positions,
                                 max_weight_per_name=f"{float(p.max_weight_per_name):.0%}",
                                 cash_reserve_pct=f"{float(p.cash_reserve_pct):.0%}", max_days_to_exit=str(p.max_days_to_exit),
                                 min_forecast_confidence=str(p.min_forecast_confidence).capitalize(),
                                 allow_new_buys=bool(p.allow_new_buys)) for p in H.risk_profiles()]
        return A.Envelope[A.RiskProfiles](
            meta=self.meta("REPORT_SNAPSHOT" if ref else "SYSTEM", ref),
            data=A.RiskProfiles(profiles=rows, report_profile=prof, change_supported=False,
                                change_note=("A profile is chosen when a daily report is produced (`egxlab daily --profile "
                                             "<name>`). Changing it never alters an issued report, and a riskier profile "
                                             "does not promise higher returns. Requesting a new report from this screen is "
                                             "not available yet.")))

    # ------------------------------------------------------------------ engine settings (read only)
    def fee_profiles(self) -> A.Envelope[A.FeeProfiles]:
        """Every modeled-fee profile with the identity results bind to and the run paths that can apply it: the shipped
        ``config/fee_profiles.json`` plus this home's saved SCENARIO profiles (T-060), read through a read-only handle
        (no store is created). Never changes which profile a run uses."""
        from egxlab.execution.definition import cost_identity
        from egxlab.execution import fees as F

        ro = Store.open_readonly(self.settings.db_path) if self.settings.db_path.exists() else None
        try:
            if ro is not None:
                try:
                    ro = F.pin_home_profiles(ro)   # one read, so identities and version counts agree
                except sqlite3.OperationalError as e:
                    if "no such table" not in str(e):  # locked or damaged: a fault, never "no home profiles"
                        raise
                    ro.close()                         # a file without the store's tables yet holds no home profiles
                    ro = None
            try:
                profiles = F.load_profiles(store=ro)
            except F.CostProfileError as e:    # a broken shipped config is a server fault, not a bad request
                raise RuntimeError(f"fee profile configuration is invalid: {e}") from None
            identities = {pid: cost_identity(pid, store=ro) for pid in profiles}
            versions = {pid: len(F.home_versions(ro, pid)) for pid in profiles if pid.startswith(F.HOME_PREFIX)} if ro else {}
        finally:
            if ro is not None:
                ro.close()
        # empty means the default, exactly as execution.fees.cost_model_for resolves it
        configured = str(getattr(self.settings, "cost_profile", None) or F.DEFAULT_PROFILE)
        known = configured in profiles
        replay_note = {
            "flat_per_order": "Applied per executed order ID by replay, research runs and daily reports.",
            "scenario": ("Applied per executed order ID by replay, research runs and daily reports; a trade before the "
                         "effective date or in another currency is an unknown term and blocks."),
            "rule_schedule": ("Prices from RuleBook cost rules usable in the run's mode (REAL needs VERIFIED primary "
                              "evidence; demo may use FIXTURE or DEMO rules); any missing required component blocks the "
                              "run instead of costing zero."),
        }
        rows = []
        for pid in sorted(profiles):
            p = profiles[pid]
            flat = p.kind == "flat_per_order" and p.fixed_per_order is not None
            qp_supported = flat or p.kind == "scenario"
            if flat:
                qp_note = "The quant panel simulators charge this fixed amount per executed order."
            elif p.kind == "scenario":
                qp_note = ("The quant panel simulators price notional-dependent scenario terms "
                           "(fixed + percentage, min/max per executed order).")
            else:
                qp_note = ("Refused by the quant panel simulators, which lack per-security rulebook tax/commission "
                           "context; use replay or a research run.")
            rows.append(A.FeeProfileRow(
                source="home" if pid.startswith(F.HOME_PREFIX) else "shipped", versions=versions.get(pid),
                profile_id=pid, kind=p.kind, status=p.status, label=p.label, identity=identities[pid],
                is_configured_default=pid == configured, requires_context=list(p.requires_context),
                description=p.describe(),
                usable_in={"replay": A.RunPathSupport(supported=True, note=replay_note[p.kind]),
                           "quant_panel": A.RunPathSupport(supported=qp_supported, note=qp_note)}))
        return A.Envelope[A.FeeProfiles](meta=self.meta("SYSTEM"), data=A.FeeProfiles(
            profiles=rows, configured_profile=configured, configured_known=known,
            configured_note=(
                (f"This home's daily report and its strategy checks use {configured}. Research runs and replays use "
                 f"the profile named in their own configuration (default {F.DEFAULT_PROFILE}).") if known else
                (f"This home is configured with {configured!r}, which is not a known fee profile: the daily report "
                 f"refuses to start rather than fall back to a default. Research runs and replays use the profile "
                 f"named in their own configuration (default {F.DEFAULT_PROFILE}).")),
            editable=True,
            edit_note=("Shipped profiles change only by editing config/fee_profiles.json. Scenario profiles named home-... "
                       "are saved in this home: each change adds a new version and keeps the earlier ones. Every edit "
                       "changes a profile's identity, and saved results keep the identity they ran with.")))

    def execution_profiles(self) -> A.Envelope[A.ExecutionProfiles]:
        """Shipped and home-saved execution scenario profiles (spread, slippage, impact, reserves, settlement)."""
        from egxlab.execution import scenarios as ES

        ro = Store.open_readonly(self.settings.db_path) if self.settings.db_path.exists() else None
        try:
            if ro is not None:
                try:
                    ro = ES.pin_home_execution_profiles(ro)
                except sqlite3.OperationalError as e:
                    if "no such table" not in str(e):
                        raise
                    ro.close()
                    ro = None
            profiles = ES.load_execution_profiles(store=ro)
            versions = (
                {pid: len(ES.home_execution_versions(ro, pid)) for pid in profiles if pid.startswith(ES.HOME_EXEC_PREFIX)}
                if ro is not None
                else {}
            )
        finally:
            if ro is not None:
                ro.close()
        rows = []
        for pid in sorted(profiles):
            p = profiles[pid]
            desc = p.describe()
            rows.append(
                A.ExecutionProfileRow(
                    profile_id=pid,
                    basis=p.basis,
                    label=p.label,
                    identity=p.identity(),
                    effective_from=desc["effective_from"],
                    fee_profile=desc["fee_profile"],
                    version=p.version,
                    half_spread_bps=desc["half_spread_bps"],
                    slippage_bps=desc["slippage_bps"],
                    impact_bps_at_full_volume=desc["impact_bps_at_full_volume"],
                    linear_impact_bps=desc["linear_impact_bps"],
                    cash_reserve_pct=desc["cash_reserve_pct"],
                    min_trade_egp=desc["min_trade_egp"],
                    settlement_days=p.settlement_days,
                    excluded=list(p.excluded),
                    provenance=p.provenance,
                    source="home" if pid.startswith(ES.HOME_EXEC_PREFIX) else "shipped",
                    versions=versions.get(pid),
                    description=desc,
                )
            )
        return A.Envelope[A.ExecutionProfiles](
            meta=self.meta("SYSTEM"),
            data=A.ExecutionProfiles(
                profiles=rows,
                default_profile=ES.DEFAULT_EXECUTION_PROFILE,
                editable=True,
                edit_note=(
                    "Shipped scenarios stay read-only; saving a home-exec-* scenario appends an immutable version in "
                    "this home's store without altering earlier runs."
                ),
            ),
        )

    def shorting_profiles(self) -> A.Envelope[A.ShortingProfiles]:
        """Default long-only baseline plus opt-in hypothetical competition shorting profiles (T-101)."""
        from egxlab.execution import shorting as SH

        ro = Store.open_readonly(self.settings.db_path) if self.settings.db_path.exists() else None
        try:
            if ro is not None:
                try:
                    ro = SH.pin_home_shorting_profiles(ro)
                except sqlite3.OperationalError as e:
                    if "no such table" not in str(e):
                        raise
                    ro.close()
                    ro = None
            profiles = SH.load_shorting_profiles(store=ro)
            versions = (
                {pid: len(SH.home_shorting_versions(ro, pid)) for pid in profiles if pid.startswith(SH.HOME_SHORT_PREFIX)}
                if ro is not None
                else {}
            )
        finally:
            if ro is not None:
                ro.close()
        rows = []
        for pid in sorted(profiles):
            p = profiles[pid]
            desc = p.describe()
            rows.append(
                A.ShortingProfileRow(
                    profile_id=pid,
                    label=p.label,
                    enabled=p.enabled,
                    basis=p.basis,
                    effective_from=desc["effective_from"],
                    annual_borrow_bps=desc["annual_borrow_bps"],
                    short_rebate_bps_annual=desc["short_rebate_bps_annual"],
                    locate_fee_egp=desc["locate_fee_egp"],
                    initial_cash_margin_pct=desc["initial_cash_margin_pct"],
                    maintenance_coverage_pct=desc["maintenance_coverage_pct"],
                    cure_days=p.cure_days,
                    max_short_exposure_pct=desc["max_short_exposure_pct"],
                    max_single_position_pct=desc["max_single_position_pct"],
                    uptick_rule_required=p.uptick_rule_required,
                    dividend_in_lieu_multiplier=desc["dividend_in_lieu_multiplier"],
                    eligible_strategies=list(p.eligible_strategies),
                    version=p.version,
                    real_market_execution_allowed=False,
                    rule7_status=p.rule7_status,
                    provenance=p.provenance,
                    source="home" if pid.startswith(SH.HOME_SHORT_PREFIX) else "shipped",
                    versions=versions.get(pid),
                    identity=p.identity(),
                    description=desc,
                )
            )
        return A.Envelope[A.ShortingProfiles](
            meta=self.meta("SYSTEM"),
            data=A.ShortingProfiles(
                profiles=rows,
                default_profile=SH.DEFAULT_SHORTING_PROFILE,
                real_market_blocked=True,
                real_market_reason=(
                    "UNVERIFIED_EGX_SHORT_RULES: real EGX shorting remains blocked until Rule 7 is amended by the "
                    "owner, official launch & eligible ISIN list are confirmed, and primary broker tariffs exist."
                ),
                editable=True,
                edit_note=(
                    "All default runs remain strictly long-only (short-disabled-long-only). Opt-in home-short-* "
                    "profiles append immutable versions for hypothetical competition research only."
                ),
            ),
        )

    def compare_shorting(self, p: A.ShortCompareIn) -> A.Envelope[A.ShortCompareOut]:
        """In-memory long-only vs hypothetical short comparison (never writes to DB or unlocks real trading)."""
        from egxlab.execution import shorting as SH

        ro = Store.open_readonly(self.settings.db_path) if self.settings.db_path.exists() else None
        try:
            if ro is not None:
                try:
                    ro = SH.pin_home_shorting_profiles(ro)
                except sqlite3.OperationalError as e:
                    if "no such table" not in str(e):
                        raise
                    ro.close()
                    ro = None
            prof = SH.get_shorting_profile(p.profile_id, store=ro)
        finally:
            if ro is not None:
                ro.close()
        res = SH.compare_long_only_vs_short(
            prof,
            strategy=p.strategy,
            sessions=[s.model_dump(mode="json") for s in p.sessions],
            initial_equity_egp=p.initial_equity_egp,
        )
        return A.Envelope[A.ShortCompareOut](meta=self.meta("RESEARCH"), data=A.ShortCompareOut(**res))
    @staticmethod
    def _parse_as_of_cutoff(as_of: str | None) -> datetime | None:
        from egxlab.extract.common import end_of_day_cairo

        raw = (as_of or "").strip()
        if not raw:
            return None
        if len(raw) == 10 and raw[4] == "-" and raw[7] == "-":
            try:
                return end_of_day_cairo(date.fromisoformat(raw))
            except ValueError:
                raise ValueError("as_of must be an ISO date (YYYY-MM-DD) or timezone-aware ISO datetime") from None
        try:
            dt = datetime.fromisoformat(raw)
        except ValueError:
            raise ValueError("as_of must be an ISO date (YYYY-MM-DD) or timezone-aware ISO datetime") from None
        if dt.tzinfo is None or dt.utcoffset() is None:
            raise ValueError("as_of datetime must include a timezone offset (e.g. +02:00 or Z)")
        return dt

    # ------------------------------------------------------------------ forward scorecards (T-085, read only)
    def scorecards(self, *, as_of: str | None = None, scorecard_id: str | None = None) -> A.Envelope[A.ScorecardsOut]:
        """Frozen dated forward-scorecard selections evaluated strictly as of ``as_of`` (or now), read only.

        Filters by this home's allowed origins, counts excluded other-origin records, excludes selections stored after
        ``as_of``, never invents missing prices or returns, and states calendar verification and evidence limits."""
        from egxlab.research import scorecard as SC
        from egxlab.staging.core import EgxCalendar

        eval_at = self._parse_as_of_cutoff(as_of) or _now()

        def _entry_out(outcome: SC.EntryOutcome, frozen: SC.SelectionEntry | None) -> A.ScorecardEntryOut:
            return A.ScorecardEntryOut(
                security_id=outcome.security_id,
                direction=outcome.direction,
                status=outcome.status,
                reason=outcome.reason,
                abstain_reason=frozen.abstain_reason if frozen is not None else None,
                input_bar_version=frozen.input_bar_version if frozen is not None else None,
                input_recorded_at=frozen.input_recorded_at if frozen is not None else None,
                entry_bar_version=outcome.entry_bar_version,
                exit_bar_version=outcome.exit_bar_version,
                gross_return=_num(outcome.gross_return),
                net_return=_num(outcome.net_return),
                forward_status=outcome.forward_status,
                forward_reasons=list(outcome.forward_reasons),
                forward_version=outcome.forward_version,
                bar_origins=list(outcome.bar_origins),
                bars_verified=outcome.bars_verified,
            )

        cal = EgxCalendar.load()
        sc_filter = scorecard_id.strip() if isinstance(scorecard_id, str) and scorecard_id.strip() else None
        items: list[A.ScorecardItemOut] = []
        excluded = 0
        with self.store() as s:
            try:
                all_sels = SC.list_scorecards(s, scorecard_id=sc_filter)
            except sqlite3.OperationalError as e:
                if "no such table" not in str(e):
                    raise
                all_sels = []
            visible = [sel for sel in all_sels if sel.origin in self.origins]
            excluded = len(all_sels) - len(visible)
            for sel in visible:
                try:
                    rep = SC.evaluate(s, sel.selection_id, as_of=eval_at, calendar=cal)
                except ValueError as e:
                    if str(e).startswith("NOT_YET_STORED:"):
                        continue
                    raise
                frozen_by_sec = {e.security_id: e for e in sel.entries}
                base_by_sec = {e.security_id: e for e in sel.baseline_entries}
                items.append(A.ScorecardItemOut(
                    contract_version=rep.contract_version,
                    selection_id=sel.selection_id,
                    scorecard_id=sel.scorecard_id,
                    revision=sel.revision,
                    supersedes=sel.supersedes,
                    correction_reason=sel.correction_reason,
                    superseded_by=rep.superseded_by,
                    origin=sel.origin.value,
                    process_frozen_at=sel.process_frozen_at,
                    issued_at=sel.issued_at,
                    anchor_session=sel.anchor_session,
                    horizon_sessions=sel.horizon_sessions,
                    model_id=sel.model_id,
                    model_config_hash=sel.model_config_hash,
                    engine_version=sel.engine_version,
                    baseline_model_id=sel.baseline_model_id,
                    cost=A.ScorecardCostOut(
                        round_trip_bps=_num(sel.cost.round_trip_bps),
                        basis=sel.cost.basis,
                        profile_id=sel.cost.profile_id,
                        profile_version=sel.cost.profile_version,
                    ),
                    as_of=rep.as_of,
                    entry_session=rep.entry_session,
                    exit_session=rep.exit_session,
                    matures_at=rep.matures_at,
                    counts=dict(rep.counts),
                    mean_net_return=_num(rep.mean_net_return),
                    baseline_mean_net_return=_num(rep.baseline_mean_net_return),
                    evidence_class=rep.evidence_class,
                    evidence_reasons=list(rep.evidence_reasons),
                    historical_evaluation=rep.historical_evaluation,
                    limitations=list(rep.limitations),
                    entries=[_entry_out(e, frozen_by_sec.get(e.security_id)) for e in rep.entries],
                    baseline_entries=[_entry_out(e, base_by_sec.get(e.security_id)) for e in rep.baseline_entries],
                ))

        notes = [
            "As-of evaluation only: outcomes exclude price bars and revisions recorded after the queried as_of timestamp.",
            f"EGX calendar status is {cal.verification}: REAL forward results stay FORWARD_WITHHELD until the calendar is verified.",
            "FIXTURE and DEMO scorecards represent software verification only, never forward investment performance.",
        ]
        return A.Envelope[A.ScorecardsOut](
            meta=self.meta("RESEARCH", notes=notes),
            data=A.ScorecardsOut(
                scorecards=items,
                excluded_other_origin=excluded,
                as_of=eval_at,
                calendar_verification=cal.verification,
                notes=notes,
            ),
        )

    # ------------------------------------------------------------------ what each run pinned (T-070, read only)
    def run_pins(self) -> A.Envelope[A.RunPinsOut]:
        """The newest 30 daily reports and 30 research trials with exactly what each stored record pinned about its engine
        and settings. Every value is read from the record; nothing comes from today's settings or profiles. A field the
        record lacks is ``not_pinned`` (value None), an explicit "unknown" is ``unknown``, and the fee identity is
        ``derived`` from the recorded fee terms with the hash ``execution.definition.cost_identity`` uses."""
        from egxlab.pipeline import DailyReport

        def pin(v: Any, note: str | None = None) -> A.PinField:
            if v is None or (isinstance(v, (str, list, dict)) and not v):
                return A.PinField(value=None, state="not_pinned", note=note)
            return A.PinField(value=str(v), state="unknown" if str(v).strip().lower() in ("unknown", "unavailable") else "pinned",
                              note=note)

        def lacking(note: str) -> A.PinField:
            return A.PinField(value=None, state="not_pinned", note=note)

        def lines(d: Any) -> str | None:
            return "; ".join(f"{k}={v}" for k, v in sorted(d.items())) if isinstance(d, dict) and d else None

        def unknown_note(d: Any) -> str | None:
            """A rules-in-force set holding UNKNOWN entries stays pinned (the record really holds it) but says so."""
            n = sum(1 for v in d.values() if str(v).strip().upper() == "UNKNOWN") if isinstance(d, dict) else 0
            return f"{n} rule(s) recorded as UNKNOWN when the run started" if n else None

        reports: list[A.ReportPinRow] = []
        trials: list[A.TrialPinRow] = []
        if self.settings.db_path.exists():
            with self.store() as s:
                try:
                    recs = sorted(s.query(DailyReport), key=lambda r: r.issued_at, reverse=True)[:30]
                    # newest first by started_at (the trial's own start time; trial_number only orders within a family)
                    ts = sorted(s.query(C.TrialRecord), key=lambda t: (t.started_at, t.trial_id), reverse=True)[:30]
                except sqlite3.OperationalError as e:
                    if "no such table" not in str(e):   # locked or damaged: a fault, never "no runs"
                        raise
                    recs, ts = [], []
            for r in recs:
                b = r.body
                prof = b.get("profile") or {}
                cm = b.get("cost_model") or {}
                inputs = b.get("inputs") or {}
                pid = cm.get("profile_id")
                rules = inputs.get("rule_ids")
                risk = None
                if prof.get("id"):
                    risk = f"{prof['id']}@{prof['version']}" if prof.get("version") is not None else prof["id"]
                rif_body = b.get("rules_in_force")
                rv = lines(rif_body)
                reports.append(A.ReportPinRow(
                    report_id=r.report_id, run_id=r.run_id, as_of_session=r.as_of_session, issued_at=r.issued_at, mode=r.mode,
                    risk_profile=pin(risk),
                    fee_profile=pin(pid, cm.get("label")),
                    fee_identity=(A.PinField(value=f"{pid}@{C.content_hash(cm)[:16]}", state="derived",
                                             note="derived from the recorded fee terms; compare with the fee-profile list")
                                  if pid else lacking("the report recorded no fee terms")),
                    rule_ids=pin(", ".join(map(str, rules)) if rules else None, "ids only, versions not pinned"),
                    rule_versions=pin(rv, unknown_note(rif_body)) if rv else lacking("a daily report does not record rule versions"),
                    code_revision=pin(b.get("code_revision"), None if b.get("code_revision") else
                                      "a daily report does not record a code revision"),
                    approval_id=pin(inputs.get("approval_id")),
                    numeric_hash=pin(r.numeric_hash)))
            for t in ts:
                cfg = t.config or {}
                rif = lines(cfg.get("rules_in_force"))   # persisted in the continuous_policy trial's config (DR-009)
                broker = cfg.get("broker")
                trials.append(A.TrialPinRow(
                    trial_id=t.trial_id, family=t.family, trial_number=t.trial_number, started_at=t.started_at,
                    config_hash=pin(t.config_hash), code_revision=pin(t.code_revision), data_hash=pin(t.data_hash),
                    universe_version=pin(t.universe_version), rule_versions=pin(", ".join(t.rule_versions)),
                    cost_profile=pin(cfg.get("cost_profile")),
                    broker_plan=pin(cfg.get("broker_plan"), f"broker {broker}" if broker else None),
                    seed=pin(t.seed),
                    rules_in_force=pin(rif, unknown_note(cfg.get("rules_in_force"))) if rif
                    else lacking("only continuous policy trials record the rules in force")))
        return A.Envelope[A.RunPinsOut](meta=self.meta("SYSTEM"), data=A.RunPinsOut(
            reports=reports, trials=trials,
            notes=["Every value is read from the stored record; nothing is recomputed from today's settings."]))

    # ------------------------------------------------------------------ broker fee estimate (T-063)
    def fee_estimate(self, *, broker: str | None, plan: str | None, trade_date: str | None, side: str | None,
                     fills: str | None, source: str | None) -> A.Envelope[A.FeeEstimateOut]:
        """Itemized fees of one order for a broker, plan and trade date, read only. ``source=home`` (default) prices with
        this home's stored rule versions usable in its mode (exactly the set runs use); ``source=catalogue`` shows the
        research rows of ``config/market_rules_public.csv``, which are never imported here and stay UNVERIFIED unless
        they carry primary evidence. ``fills`` is ``qty@price`` separated by commas, all in the trade-date session."""
        from egxlab.config import ROOT
        from egxlab.execution import fee_estimate as FE

        src = (source or "home").strip().lower()
        if src not in ("home", "catalogue"):
            raise ValueError("source must be home or catalogue")
        sd = (side or "BUY").strip().upper()
        if sd not in ("BUY", "SELL"):
            raise ValueError("side must be BUY or SELL")
        if not (trade_date or "").strip():
            raise ValueError("trade_date is required (YYYY-MM-DD)")
        try:
            day = date.fromisoformat((trade_date or "").strip())
        except ValueError:
            raise ValueError("trade_date must be YYYY-MM-DD") from None
        execs: list[tuple[Decimal, Decimal, date]] = []
        for part in [p for p in (fills or "").split(",") if p.strip()]:
            q, sep, px = part.partition("@")
            try:
                qd, pd_ = Decimal(q.strip()), Decimal(px.strip())
            except InvalidOperation:
                raise ValueError(f"fill {part.strip()!r} must be quantity@price") from None
            if not sep or not qd.is_finite() or not pd_.is_finite() or qd <= 0 or pd_ <= 0:
                raise ValueError(f"fill {part.strip()!r} must be a positive quantity@price")
            # bounds keep every amount inside Decimal's money quantization (a 1E30 quantity would fail there, a 500)
            if qd > Decimal("1e12") or pd_ > Decimal("1e7") or qd.as_tuple().exponent < -6 or pd_.as_tuple().exponent < -6:  # type: ignore[operator]
                raise ValueError(f"fill {part.strip()!r} is out of range (quantity up to 10^12, price up to 10^7, "
                                 "at most 6 decimal places)")
            execs.append((qd, pd_, day))
        if not execs or len(execs) > 50:
            raise ValueError("give between 1 and 50 fills as quantity@price, separated by commas")
        allow = {C.Origin.FIXTURE, C.Origin.DEMO} if self.settings.mode == "demo" else {C.Origin.REAL}
        if src == "catalogue":
            rules = FE.catalogue_rules(ROOT / "config" / "market_rules_public.csv")
            allow_est = {C.Origin.REAL}
            note = ("Research catalogue (config/market_rules_public.csv): candidate rows, not imported into this home and "
                    "never used by a run. A row counts as VERIFIED only with archived primary evidence (egxlab rules confirm).")
        else:
            rules = []
            if self.settings.db_path.exists():
                ro = Store.open_readonly(self.settings.db_path)
                try:
                    rules = [r for r in ro.query(C.MarketRuleVersion) if r.origin in allow]
                except sqlite3.OperationalError as e:
                    if "no such table" not in str(e):   # locked or damaged: a fault, never "no rules"
                        raise
                finally:
                    ro.close()
            allow_est = allow
            note = (f"This home's rule versions usable in {self.settings.mode} mode: the set research runs and replays "
                    "price with. " + ("Demo homes hold FIXTURE rules, which are labelled and never verified."
                                      if self.settings.mode == "demo" else
                                      "REAL rules count only with VERIFIED primary evidence."))
        b = (broker or self.settings.broker or "").strip() or None
        p = (plan or self.settings.broker_plan or "").strip() or None
        est = FE.estimate(rules, side=sd, executions=execs, broker=b, plan=p, trade_date=day,  # type: ignore[arg-type]
                          allow_origins=allow_est)
        d = est.as_dict()
        unsupported = ["Same-session stamp duty adjustment (a buy and a sell of the same security in one session are taxed "
                       "at a lower per-side rate): a cross-order adjustment this per-order estimate does not represent.",
                       "Subscription plans: monthly fees and per-month commission refunds (for example a number of "
                       "commission-free trades a month) need a monthly trade count and are not represented.",
                       "Custody and other charges billed per period rather than per order are not represented.",
                       "VAT on brokerage commission: no evidenced term (not shown, and not assumed to be zero)."]
        return A.Envelope[A.FeeEstimateOut](meta=self.meta("SYSTEM"), data=A.FeeEstimateOut(
            source=src, source_note=note, mode=self.settings.mode, broker=b, plan=p,  # type: ignore[arg-type]
            configured_broker=self.settings.broker, configured_plan=self.settings.broker_plan,
            options=[A.BrokerPlan(broker=x, plan=y) for x, y in FE.broker_plans(rules)],
            trade_date=day, side=sd, executions=d["executions"], notional=d["notional"],  # type: ignore[arg-type]
            components=d["components"], usable_total=d["usable_total"], complete=d["complete"],
            unresolved=d["unresolved"], what_if_low=d["what_if_low"], what_if_high=d["what_if_high"],
            identity=d["identity"], unsupported=unsupported))

    # ------------------------------------------------------------------ source-verified financial figures (T-092)
    def numeric_facts(self, *, as_of: str | None = None, security_id: str | None = None) -> A.Envelope[A.NumericFactsOut]:
        """Source-verified disclosure figures and pending/rejected extraction proposals within allowed origins."""
        from egxlab.extract import numeric_gate as NG

        cutoff = self._parse_as_of_cutoff(as_of)
        sec = (security_id or "").strip() or None
        allowed = set(self.origins)
        with self.store() as s:
            all_props = s.query(NG.NumericProposalRecord)
            excluded = sum(1 for r in all_props if r.origin not in allowed)
            confirmed_rows = NG.list_confirmed_facts(s, origins=allowed, cutoff_ts=cutoff, security_id=sec)
            proposal_rows = NG.list_proposals(s, origins=allowed, cutoff_ts=cutoff, security_id=sec)
            event_rows = NG.list_fact_events(s, origins=allowed, cutoff_ts=cutoff, security_id=sec)

        confirmed = [
            A.ConfirmedNumericFactOut(
                **{
                    **r.fact.model_dump(mode="python"),
                    "reporting_basis": r.fact.reporting_basis.value,
                    "extraction_method": r.fact.extraction_method.value,
                },
                origin=r.origin.value,
                recorded_at=r.recorded_at,
            )
            for r in confirmed_rows
        ]
        proposals = [
            A.NumericFactProposalOut(
                fact_id=r.fact_id,
                issuer_id=r.issuer_id,
                security_id=r.security_id,
                metric_name=r.proposal.metric_name,
                period_start=r.proposal.period_start,
                period_end=r.proposal.period_end,
                fiscal_period_label=r.proposal.fiscal_period_label,
                reporting_basis=r.proposal.reporting_basis.value,
                currency=r.proposal.currency,
                unit_multiplier=r.proposal.unit_multiplier,
                raw_numeric_value=r.proposal.raw_numeric_value,
                sign=r.proposal.sign,
                extraction_method=r.proposal.extraction_method.value,
                document_id=r.proposal.source_anchor.document_id,
                document_revision=r.proposal.source_anchor.document_revision,
                page_number=r.proposal.source_anchor.page_number,
                table_or_section_id=r.proposal.source_anchor.table_or_section_id,
                row_label=r.proposal.source_anchor.row_label,
                column_label=r.proposal.source_anchor.column_label,
                raw_cell_text=r.proposal.source_anchor.raw_cell_text,
                release_ts=r.proposal.source_anchor.release_ts,
                source_release_date=r.proposal.source_anchor.source_release_date,
                observed_ts=r.proposal.source_anchor.observed_ts,
                source_url=r.proposal.source_anchor.source_url,
                document_sha256=r.proposal.source_anchor.document_sha256,
                revision_number=r.proposal.revision_number,
                supersedes_fact_id=r.proposal.supersedes_fact_id,
                status=r.status.value,
                reasons=r.reasons,
                origin=r.origin.value,
                recorded_at=r.recorded_at,
                benchmark_raw_cell_text=r.benchmark.raw_cell_text,
                benchmark_expected_signed_value=r.benchmark.expected_signed_value,
                second_checker_id=r.second_checker_id,
            )
            for r in proposal_rows
        ]
        events = [
            A.NumericDecisionEventOut(
                event_id=e.event_id,
                fact_id=e.fact_id,
                security_id=e.security_id,
                origin=e.origin.value,
                recorded_at=e.recorded_at,
                status=e.status.value,
                reasons=e.reasons,
                checker_id=e.checker_id,
            )
            for e in event_rows
        ]
        notes = [
            "Point-in-time verified disclosure figures: only CONFIRMED facts with a verified source anchor and independent second check are exported.",
            "CONFIRMED rows show the latest non-superseded revision observed on or before as_of; prior revisions remain in the proposal & audit trail.",
        ]
        return A.Envelope[A.NumericFactsOut](
            meta=self.meta("RESEARCH"),
            data=A.NumericFactsOut(
                as_of=cutoff,
                excluded_other_origin=excluded,
                notes=notes,
                confirmed=confirmed,
                proposals=proposals,
                events=events,
            ),
        )

    # ------------------------------------------------------------------ export
    def export(self, report_id: str, fmt: str) -> tuple[bytes, str, str]:
        from egxlab.report.render import to_html, to_markdown

        with self.store() as s:
            r, _ = self._report(s, report_id)
        tag = "DEMO" if r.origin.value in ("DEMO", "FIXTURE") else r.origin.value
        name = f"egx-report-{r.as_of_session}-{tag}-{r.report_id[-8:]}"
        if fmt == "md":
            return to_markdown(r.body).encode("utf-8"), "text/markdown; charset=utf-8", name + ".md"
        if fmt == "html":
            return to_html(r.body).encode("utf-8"), "text/html; charset=utf-8", name + ".html"
        if fmt == "json":
            return (json.dumps(r.model_dump(mode="json"), ensure_ascii=False, indent=1).encode("utf-8"),
                    "application/json", name + ".json")
        raise NotFound(f"unknown export format {fmt!r}")

    def paper_readiness(self) -> A.Envelope[A.PaperReadinessOut]:
        """Read-only summary of research-paper readiness packet, lineage, and disclosed limitations (T-104)."""
        from egxlab.api.quant_view import quant_home_folder
        from egxlab.quant.experiments import QuantHome
        from egxlab.research import paper_readiness as PR

        qfolder = quant_home_folder(self.settings.home, self.settings.mode)
        qh = QuantHome(qfolder) if (qfolder / "quant.sqlite").exists() else None
        if self.settings.db_path.exists():
            with self.store() as s:
                pkt = PR.build_paper_packet(s, quant_home=qh)
        else:
            pkt = PR.build_paper_packet(None, quant_home=qh)
        c = pkt["content"]
        lin = c["data_lineage"]
        return A.Envelope[A.PaperReadinessOut](
            meta=self.meta("RESEARCH"),
            data=A.PaperReadinessOut(
                packet_version=pkt["packet_version"],
                manifest_sha256=pkt["manifest_sha256"],
                code_revision=c["code_revision"],
                methods_count=len(c["methods_inventory"]),
                experiments_count=len(c["experiments"]),
                trials_count=len(c["trials"]),
                promotion_packets_count=len(c["promotion_packets"]),
                scorecards_count=lin["scorecards_count"],
                synthetic_or_demo_count=lin["synthetic_or_demo_count"],
                manual_records_count=lin["manual_records_count"],
                staged_research_count=lin["staged_research_count"],
                real_records_count=lin["real_records_count"],
                real_market_validated=lin["real_market_validated"],
                origin_counts=lin["origin_counts"],
                non_equivalence_statement=c["non_equivalence_statement"],
                disclosed_limitations=c["disclosed_limitations"],
            ),
        )


def counts_of(b: dict[str, Any]) -> A.Counts:
    """Stored coverage counts, plus the number of securities in the report as the explicit denominator."""
    sc = H.status_counts(b)
    n = len(b.get("cards") or [])
    return A.Counts(in_report=n, universe=sc["universe"], fresh=sc["fresh"], stale=sc["stale"], no_price=sc["no_price"],
                    abstentions=sc["abstentions"], recommendations=max(0, n - sc["abstentions"]),
                    forecast_supported=sc["forecast_supported"], quarantine_open=sc["quarantine_open"])


def home_name(settings: Settings) -> str:
    """A friendly label for display only (the folder name); two different homes can share it."""
    return Path(settings.home).name or str(settings.home)


def home_identity(settings: Settings) -> str:
    """Opaque identity of the home an interface serves: the fully resolved, case-normalised database path plus the fixed
    mode and account. Two folders with the same name, or a different mode/account, never match; aliases of the same
    folder (relative paths, symbolic links, letter case on Windows) do."""
    import hashlib
    import os
    db = os.path.normcase(os.path.realpath(os.path.abspath(settings.db_path)))
    return hashlib.sha256("\0".join([db, settings.mode, settings.account_id]).encode("utf-8")).hexdigest()[:32]


def config_identity(settings: Settings, staging_home: Path | str | None, bridge_home: Path | str | None,
                    collector_root: Path | str | None, market_home: Path | str | None = None,
                    macro_home: Path | str | None = None, disclosure_home: Path | str | None = None,
                    enrichment_home: Path | str | None = None, aer_db_path: Path | str | None = None) -> str:
    """Opaque identity of everything an interface serves: the home (as ``home_identity``) plus the resolved staging review
    home, collector-bridge home, collector, market snapshot folder and build. A launcher reuses a
    running interface only when this matches, so a request for other data folders is never silently answered by a server
    that shows different ones."""
    import hashlib
    import os

    def norm(p: Path | str | None) -> str:
        return os.path.normcase(os.path.realpath(os.path.abspath(p))) if p else "none"
    build_file = ROOT / "BUILD_COMMIT"
    build = build_file.read_text(encoding="utf-8-sig").strip() if build_file.is_file() else "source:" + norm(ROOT)
    parts = [home_identity(settings), norm(staging_home), norm(bridge_home), norm(collector_root), norm(market_home), build]
    if any(p is not None for p in (macro_home, disclosure_home, enrichment_home)):
        parts.extend([norm(macro_home), norm(disclosure_home), norm(enrichment_home)])
    if aer_db_path is not None:
        parts.append(norm(aer_db_path))
    return hashlib.sha256("\0".join(parts).encode("utf-8")).hexdigest()[:32]


__all__ = ["ReadService", "NotFound", "home_name", "home_identity", "config_identity"]
