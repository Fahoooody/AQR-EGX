"""Pure helpers for the dashboard: formatting, table shaping, read-only queries.

Nothing here imports streamlit. Report numbers are taken from the stored report body exactly as
written; the only computed view is the close-price history used by the chart.
"""
from __future__ import annotations

import argparse
import json
import uuid
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Sequence

import pandas as pd

from egxlab import contracts as C
from egxlab.db.store import Store
from egxlab.marketdata import bars_asof

DEMO_BANNER = "DEMO MODE: fictional fixture securities and assumed rules. Not evidence."
REAL_BANNER = "REAL MODE: certified or owner-imported data only. Manual execution; no orders are placed."
DASH = "—"
MINUS = "−"


# ------------------------------------------------------------------ arguments / banner
def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(add_help=False)
    p.add_argument("--mode", choices=["demo", "real"], default=None)
    p.add_argument("--home", default=None)
    p.add_argument("--config", default=None)
    ns, _ = p.parse_known_args(list(argv))
    return ns


def banner(mode: str, clock: str | None = None) -> tuple[str, str]:
    """(kind, text). kind is 'demo' or 'real'. The clock note appears unless the clock is 'recorded'."""
    text = DEMO_BANNER if mode == "demo" else REAL_BANNER
    if clock and clock != "recorded":
        text += (f" Report clock: '{clock}' (retrospective replay on source availability times; "
                 "not what the system knew when it ran).")
    return ("demo" if mode == "demo" else "real"), text


# ------------------------------------------------------------------ formatting
def fmt_num(v: Any, kind: str = "px") -> str:
    if v is None:
        return DASH
    try:
        x = float(v)
    except (TypeError, ValueError):
        return str(v)
    if kind == "pct":
        return f"{x:+.2%}".replace("-", MINUS)
    if kind == "pct0":
        return f"{x:.1%}"
    if kind == "qty":
        return f"{x:,.0f}"
    return f"{x:,.2f}"


def parse_decimal(text: str, *, positive: bool = True) -> Decimal:
    """Parse owner-typed numbers (accepts thousands commas). Raises ValueError with a readable message."""
    try:
        d = Decimal(str(text).strip().replace(",", ""))
    except (InvalidOperation, ValueError):
        raise ValueError(f"'{text}' is not a number") from None
    if not d.is_finite():
        raise ValueError(f"'{text}' is not a finite number")
    if positive and d <= 0:
        raise ValueError("must be greater than zero")
    return d


def new_submission_id() -> str:
    return uuid.uuid4().hex


# ------------------------------------------------------------------ report access
def list_reports(store: Store) -> list[Any]:
    """Stored DailyReports, newest session first (ties by issue time)."""
    from egxlab.pipeline import DailyReport

    reps = store.query(DailyReport)
    return sorted(reps, key=lambda r: (r.as_of_session, r.issued_at), reverse=True)


def coverage_tiles(body: dict[str, Any]) -> list[tuple[str, str]]:
    c = body["coverage"]
    ai = str(c.get("ai_status", DASH))
    return [("Universe", str(c["universe"])), ("Fresh", str(c["fresh"])), ("Stale", str(c["stale"])),
            ("No price", str(c["no_price"])), ("Forecasts supported", str(c["forecast_supported"])),
            ("Abstentions", str(c["abstentions"])), ("Quarantine open", str(c["quarantine_open"])),
            ("AI status", ai.split(" (")[0] if len(ai) > 24 else ai)]


def card_row(card: dict[str, Any], primary: int) -> dict[str, Any]:
    fp = (card.get("forecasts") or {}).get(str(primary)) or {}
    sess = card.get("price_session") or DASH
    price = fmt_num(card.get("price"))
    if card.get("stale"):
        price_txt = f"{price} ({sess}) STALE"
    else:
        price_txt = f"{price} ({sess})"
    interval = (f"{fmt_num(fp.get('q05'))} {DASH} {fmt_num(fp.get('q95'))}" if fp.get("q05") is not None and fp.get("q95") is not None
                else "not supported")
    held = card.get("held_shares")
    return {
        "Ticker": card["ticker"], "Name (EN)": card.get("name_en") or "", "Name (AR)": card.get("name_ar") or "",
        "Last price (session)": price_txt, "Held": fmt_num(held, "qty") if held else DASH,
        "Action": card["action"],
        f"Median {primary}s": fmt_num(fp.get("q50")), f"90% interval {primary}s": interval,
        "Net opportunity": fmt_num(card.get("net_opportunity"), "pct"), "Risk": card["risk"]["level"],
        "Confidence": card.get("confidence") or DASH, "Reason": card["reason"],
    }


def cards_table(body: dict[str, Any]) -> pd.DataFrame:
    primary = int(body["primary_horizon"])
    return pd.DataFrame([card_row(c, primary) for c in body["cards"]])


_Q_ORDER = ["q05", "q25", "q50", "q75", "q95"]


def interval_kind(fc: dict[str, Any]) -> str:
    """Honest label for what the stored quantiles support."""
    if fc.get("abstain_reason"):
        return "abstained"
    qs = fc.get("quantiles") or {}
    if qs.get("q05") is not None and qs.get("q95") is not None:
        return "central 90% predictive interval (q05 to q95)"
    if qs.get("q25") is not None and qs.get("q75") is not None:
        return "quartiles only: central 50% interval (q25 to q75); q05/q95 not supported"
    return "median only" if qs.get("q50") is not None else "no supported quantiles"


def horizon_rows(card: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for h, fc in sorted((card.get("forecasts") or {}).items(), key=lambda kv: int(kv[0])):
        qs = fc.get("quantiles") or {}
        row = {"Horizon (sessions)": int(h), "Interval": interval_kind(fc)}
        for q in _Q_ORDER:
            row[q] = fmt_num(qs.get(q)) if qs.get(q) is not None else DASH
        row.update({"Model": fc.get("model_id", DASH), "Evidence": fc.get("evidence_status", DASH),
                    "Target": fc.get("target", DASH), "Anchor": fmt_num(fc.get("anchor_price")),
                    "Note": fc.get("abstain_reason") or fc.get("interval_label") or ""})
        rows.append(row)
    return rows


def fan_quantiles(card: dict[str, Any], horizon: int) -> dict[str, float]:
    """Supported (non-null) quantiles of the stored forecast for one horizon; empty if abstained."""
    fc = (card.get("forecasts") or {}).get(str(horizon)) or {}
    if fc.get("abstain_reason"):
        return {}
    return {q: float(v) for q, v in (fc.get("quantiles") or {}).items() if v is not None}


def risk_rows(card: dict[str, Any]) -> list[tuple[str, str]]:
    r = card["risk"]
    dte = r.get("days_to_exit")
    return [("Risk level", str(r["level"])), ("Volatility (annualised)", fmt_num(r.get("volatility_ann"), "pct0")),
            ("20-session q05 return", fmt_num(r.get("downside_q05_20d"), "pct")),
            ("Days to exit", DASH if dte is None else f"{float(dte):.1f}"),
            ("Concentration weight", fmt_num(r.get("concentration"), "pct0")),
            ("Vetoes", ", ".join(r.get("vetoes") or []) or "none"),
            ("Event exposure", ", ".join(map(str, r.get("events") or [])) or "none")]


def news_rows(card: dict[str, Any]) -> list[dict[str, str]]:
    out = []
    for n in card.get("news") or []:
        srcs = [s.get("url") or s.get("source") or "" for s in n.get("sources") or []]
        out.append({"fact": str(n.get("fact", "")), "direction": str(n.get("direction", "")),
                    "uncertainty": str(n.get("uncertainty", "")), "mechanism": str(n.get("mechanism", "")),
                    "assumptions": str(n.get("assumptions", "")), "sources": [s for s in srcs if s]})
    return out


# ------------------------------------------------------------------ price history (only computed view)
def price_history(store: Store, security_id: str, as_of: date, origins: Sequence[C.Origin], n: int = 120) -> pd.DataFrame:
    """Closes from ``bars_asof`` up to and including the report session, last ``n`` sessions."""
    df = bars_asof(store, None, security_ids=[security_id], origins=list(origins), end=as_of)
    if df.empty:
        return pd.DataFrame(columns=["session", "close"])
    df = df.dropna(subset=["close"]).sort_values("session")
    return df[["session", "close"]].tail(n).reset_index(drop=True)


# ------------------------------------------------------------------ coverage page
def security_origins(store: Store) -> dict[str, str]:
    """security_id -> comma-joined origins of its bars."""
    rows = store.conn.execute("SELECT security_id, GROUP_CONCAT(DISTINCT origin) FROM price_bars GROUP BY security_id").fetchall()
    return {r[0]: r[1] for r in rows}


def origin_label(origins: str | None) -> str:
    if not origins:
        return DASH
    parts = set(origins.split(","))
    if parts <= {"DEMO", "FIXTURE"}:
        return "DEMO/FIXTURE (not evidence)"
    if "REAL" in parts and not parts & {"DEMO", "FIXTURE"}:
        return "REAL"
    return "MIXED " + "/".join(sorted(parts))


def coverage_rows(covs: Sequence[Any], origin_by_sec: dict[str, str], latest_session: date | None) -> list[dict[str, Any]]:
    rows = []
    for c in covs:
        gaps = "; ".join(f"{g.start}..{g.end} ({g.n_sessions})" if g.n_sessions > 1 else str(g.start) for g in c.gaps)
        rows.append({
            "Ticker": c.ticker or DASH, "Security": c.security_id, "Origin": origin_label(origin_by_sec.get(c.security_id)),
            "Coverage %": c.pct, "Bars": c.n_bars, "Expected": c.n_expected,
            "First bar": c.first_bar, "Last bar": c.last_bar,
            "Stale": "STALE" if (c.last_bar is None or (latest_session and c.last_bar < latest_session)) else "ok",
            "Stale sessions": c.stale_sessions, "Missing": len(c.missing_sessions), "Gaps": gaps or DASH,
            "Zero-volume days": c.zero_volume_days})
    return rows


def window_start(sessions: Sequence[date], n: int | None) -> date | None:
    """Start of a window covering the last ``n`` observed sessions (None = everything)."""
    if not sessions:
        return None
    s = sorted(sessions)
    return s[0] if n is None or n >= len(s) else s[-n]


def source_rows() -> list[dict[str, Any]]:
    from egxlab.ingest.sources import REGISTRY

    return [{"Source": e.source_id, "Kind": e.kind, "Status": e.status.value, "Usable": "yes" if e.usable else "no",
             "Reason": e.reason, "Terms note": e.terms_note, "URL": e.url or DASH} for e in REGISTRY.values()]


def quarantine_rows(store: Store) -> list[dict[str, Any]]:
    out = []
    for q in store.quarantined(unresolved_only=True):
        out.append({"ID": q["quarantine_id"], "Kind": q["record_kind"], "Reason": q["reason"], "Created": q["created_at"],
                    "Payload": (q["payload"] or "")[:160]})
    return out


# ------------------------------------------------------------------ ledger page
def ledger_rows(evs: Sequence[C.LedgerEvent]) -> list[dict[str, Any]]:
    corrected_by: dict[str, list[str]] = {}
    for e in evs:
        if e.event_type == C.LedgerEventType.CORRECTION and e.reference_id:
            corrected_by.setdefault(e.reference_id, []).append(e.event_id)
    rows = []
    for e in evs:
        if e.event_type == C.LedgerEventType.CORRECTION:
            status = f"CORRECTION of {e.reference_id}"
        elif e.event_id in corrected_by:
            status = "CORRECTED by " + ", ".join(corrected_by[e.event_id])
        else:
            status = ""
        rows.append({"Date": e.event_date, "Type": e.event_type.value, "Security": e.security_id or DASH,
                     "Qty": None if e.quantity is None else float(e.quantity), "Price": None if e.price is None else float(e.price),
                     "Amount": None if e.amount is None else float(e.amount), "Fees": float(e.fees),
                     "Settles": e.settlement_date, "Status": status, "Note": e.note or "", "Origin": e.origin.value,
                     "Recorded at": e.recorded_at.isoformat(timespec="seconds"), "Event ID": e.event_id})
    return rows


def proposal_rows(proposal: dict[str, Any] | None) -> list[dict[str, Any]]:
    if not proposal:
        return []
    return [{"Security": p["security_id"], "Current qty": p.get("current_qty"), "Target qty": p.get("target_qty"),
             "Est. price": p.get("est_price"), "Est. value": p.get("est_value"), "Est. cost": p.get("est_cost"),
             "Reason": p.get("reason", "")} for p in proposal.get("positions", [])]


def position_rows(body: dict[str, Any]) -> list[dict[str, Any]]:
    cards = {c["security_id"]: c for c in body["cards"]}
    out = []
    for sid, q in sorted((body["book"].get("positions") or {}).items()):
        c = cards.get(sid, {})
        out.append({"Security": c.get("ticker", sid), "Name": c.get("name_en") or "", "Shares": fmt_num(q, "qty"),
                    "Avg cost": fmt_num(c.get("avg_cost")), "Last price": fmt_num(c.get("price")),
                    "Price session": c.get("price_session") or DASH, "Stale": "STALE" if c.get("stale") else ""})
    return out


# ------------------------------------------------------------------ research page
def queue_rows(store: Store) -> list[dict[str, Any]]:
    from egxlab.research import registry

    out = []
    for h, st in registry.queue(store):
        trials = registry.family_trials(store, h.family)
        by = {}
        for t in trials:
            by[t.status.value] = by.get(t.status.value, 0) + 1
        failed = sum(by.get(k, 0) for k in ("FAILED", "ERROR", "ABANDONED"))
        out.append({"Hypothesis": h.hypothesis_id, "Title": h.title, "Family": h.family,
                    "Status": (st.value if st else h.status.value), "Trial budget": h.trial_budget,
                    "Trials (family)": len(trials), "Failed/error trials": failed,
                    "Trial status mix": ", ".join(f"{k}:{v}" for k, v in sorted(by.items())) or DASH,
                    "Horizon": h.horizon_sessions, "Created by": h.created_by})
    return out


def gate_rows(packet: Any) -> list[dict[str, Any]]:
    return [{"Gate": g.name, "Result": "PASS" if g.passed else "FAIL", "Value": g.value, "Threshold": g.threshold, "Note": g.note}
            for g in packet.gates]


def approval_rows(store: Store) -> list[dict[str, Any]]:
    from egxlab.research import registry

    retired = {r.approval_id: r.at for r in store.query(registry.RetirementRecord)}
    rows = []
    for a in store.query(registry.ApprovalRecord):
        o = a.origin.value
        rows.append({"Approval": a.approval_id, "Strategy": a.strategy_version, "Origin": o + (" (not evidence)" if o in ("DEMO", "FIXTURE") else ""),
                     "Approved by": a.approved_by, "At": a.approved_at.isoformat(timespec="seconds"), "Packet": a.packet_id,
                     "Retired": retired[a.approval_id].isoformat(timespec="seconds") if a.approval_id in retired else "",
                     "Statement": a.statement})
    return rows


# ------------------------------------------------------------------ operations page
def run_rows(store: Store, limit: int = 200) -> list[dict[str, Any]]:
    rows = store.conn.execute("SELECT run_id,kind,as_of,status,started_at,finished_at,detail FROM runs ORDER BY started_at DESC LIMIT ?",
                              (limit,)).fetchall()
    out = []
    for r in rows:
        try:
            d = json.loads(r["detail"] or "{}")
        except ValueError:
            d = {}
        out.append({"Run": r["run_id"], "Kind": r["kind"], "As of": r["as_of"], "Status": r["status"], "Started": r["started_at"],
                    "Finished": r["finished_at"], "Flags": len(d.get("flags", [])), "Stage errors": len(d.get("stage_errors", []))})
    return out


def usage_rows(store: Store, limit: int = 200) -> list[dict[str, Any]]:
    return [dict(r) for r in store.conn.execute(
        "SELECT usage_id,run_id,role,provider,model,input_tokens,output_tokens,cost_usd,status,created_at FROM usage "
        "ORDER BY usage_id DESC LIMIT ?", (limit,))]


def latest_backup_age_days(rows: Sequence[dict[str, Any]], today: date) -> int | None:
    """Days since the newest backup's recorded creation date (None when unknown)."""
    for r in rows:
        try:
            return (today - date.fromisoformat(str(r.get("Created", ""))[:10])).days
        except ValueError:
            continue
    return None


# ------------------------------------------------------------------ redesigned pages (pure; values read as stored)
ACTIONABLE = ("BUY", "SELL", "REDUCE", "AVOID")


def card_label(card: dict[str, Any]) -> str:
    return f"{card['ticker']} · {card.get('name_en') or card['security_id']}"


def browse_rows(body: dict[str, Any]) -> list[dict[str, Any]]:
    """One row per security for the search table. Values are the stored ones; nothing is computed."""
    primary = str(body["primary_horizon"])
    rows = []
    for c in body["cards"]:
        fc = (c.get("forecasts") or {}).get(primary) or {}
        has_fc = bool(fc) and not fc.get("abstain_reason") and (fc.get("quantiles") or {}).get("q50") is not None
        rows.append({"security_id": c["security_id"], "Ticker": c["ticker"], "Company": c.get("name_en") or "",
                     "Action": c["action"], "Price (EGP)": c.get("price"), "Price date": c.get("price_session") or None,
                     "Price status": "No price" if c.get("price") is None else ("Stale" if c.get("stale") else "Current"),
                     "Held": "Yes" if c.get("held_shares") else "", "Risk": (c.get("risk") or {}).get("level") or DASH,
                     "Forecast": "Available" if has_fc else "Unavailable"})
    return rows


def filter_rows(rows: Sequence[dict[str, Any]], text: str = "", actions: Sequence[str] = (), statuses: Sequence[str] = (),
                held_only: bool = False) -> list[dict[str, Any]]:
    """Case-insensitive search over ticker and company name, plus optional action / price-status / held filters."""
    t = (text or "").strip().lower()
    out = []
    for r in rows:
        if t and t not in r["Ticker"].lower() and t not in r["Company"].lower():
            continue
        if actions and r["Action"] not in actions:
            continue
        if statuses and r["Price status"] not in statuses:
            continue
        if held_only and not r["Held"]:
            continue
        out.append(r)
    return out


def opportunities(body: dict[str, Any]) -> list[dict[str, Any]]:
    """Cards with a buy/sell-type suggestion, buys first by their stored net opportunity, then reduce/sell/avoid."""
    cards = [c for c in body["cards"] if c["action"] in ACTIONABLE]
    order = {a: i for i, a in enumerate(ACTIONABLE)}
    return sorted(cards, key=lambda c: (order[c["action"]], -(c.get("net_opportunity") or 0.0), c["ticker"]))


def news_items(body: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for c in body["cards"]:
        for n in news_rows(c):
            out.append({"ticker": c["ticker"], "security_id": c["security_id"], "company": c.get("name_en") or "", **n})
    return out


def link_or_text(src: str) -> tuple[str, bool]:
    """(label, is_web_link). Only http(s) sources are rendered as links; fixture and file sources stay plain text."""
    return src, src.startswith(("http://", "https://"))


def status_counts(body: dict[str, Any]) -> dict[str, int]:
    cov = body["coverage"]
    return {k: int(cov.get(k) or 0) for k in ("universe", "fresh", "stale", "no_price", "forecast_supported", "abstentions",
                                               "quarantine_open")}


def forecast_view(card: dict[str, Any], horizon: int) -> dict[str, Any]:
    """What the stored forecast for one horizon supports, for the plain-language explanation. Never fills gaps."""
    fc = (card.get("forecasts") or {}).get(str(horizon))
    if not fc:
        return {"kind": "none", "reason": "No forecast was stored for this horizon."}
    if fc.get("abstain_reason"):
        return {"kind": "abstained", "reason": str(fc["abstain_reason"]), "model": fc.get("model_id")}
    q = fc.get("quantiles") or {}
    v = {"median": q.get("q50"), "low90": q.get("q05"), "high90": q.get("q95"), "low50": q.get("q25"), "high50": q.get("q75"),
         "anchor": fc.get("anchor_price"), "model": fc.get("model_id"), "evidence": fc.get("evidence_status"),
         "label": fc.get("interval_label") or ""}
    if v["low90"] is not None and v["high90"] is not None:
        v["kind"] = "90"
    elif v["low50"] is not None and v["high50"] is not None:
        v["kind"] = "50"
    elif v["median"] is not None:
        v["kind"] = "median"
    else:
        v["kind"] = "none"
        v["reason"] = "The stored forecast has no usable values."
    return v


def proposal_changes(proposal: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Proposal rows whose target differs from the current quantity (rows that keep the quantity are not suggestions),
    plus every buy target settled cash does not fully fund yet (shown as conditional, never dropped)."""
    out = []
    for p in (proposal or {}).get("positions") or []:
        try:
            same = Decimal(str(p.get("target_qty"))) == Decimal(str(p.get("current_qty")))
        except (InvalidOperation, ValueError):
            same = False
        if not same or p.get("funding") in ("PARTLY_FUNDED", "UNFUNDED"):
            out.append(p)
    return out


FUNDING_LABEL = {"FUNDED": "Executable: settled cash covers it", "PARTLY_FUNDED": "Partly funded: the rest is conditional",
                 "UNFUNDED": "Conditional: no settled cash yet"}


def funding_label(p: dict[str, Any]) -> str:
    """Plain-language funding state of a proposal row ("" when the proposal does not report funding)."""
    return FUNDING_LABEL.get(p.get("funding") or "", "")


def equity_series(reports: Sequence[Any]) -> pd.DataFrame:
    """Total value (equity) exactly as recorded in each stored daily report's book, oldest first; one point per session
    (the newest issued report of that session)."""
    newest: dict[Any, Any] = {}
    for r in reports:
        if r.as_of_session not in newest or r.issued_at > newest[r.as_of_session].issued_at:
            newest[r.as_of_session] = r
    rows = [{"session": r.as_of_session, "equity": r.body["book"].get("equity")} for r in newest.values()]
    df = pd.DataFrame(rows, columns=["session", "equity"]).dropna()
    return df.sort_values("session").reset_index(drop=True)


_EVENT_VERB = {"BUY_FILL": "Bought", "SELL_FILL": "Sold", "CASH_DEPOSIT": "Cash deposit", "CASH_WITHDRAWAL": "Cash withdrawal",
               "FEE": "Fee", "DIVIDEND_ENTITLEMENT": "Dividend due", "DIVIDEND_PAYMENT": "Dividend received",
               "SHARE_ADJUSTMENT": "Share adjustment", "RIGHTS_SUBSCRIPTION": "Rights subscription",
               "SETTLEMENT_CONFIRMATION": "Settlement confirmed", "CORRECTION": "Correction", "OPENING_POSITION": "Opening position"}


def ledger_plain_rows(evs: Sequence[C.LedgerEvent], names: dict[str, str]) -> list[dict[str, Any]]:
    """Recorded transactions in plain words, newest first. Amounts are the recorded ones; corrections are marked, never hidden."""
    corrected_by: dict[str, str] = {}
    for e in evs:
        if e.event_type == C.LedgerEventType.CORRECTION and e.reference_id:
            corrected_by[e.reference_id] = e.event_id
    rows = []
    for e in evs:
        t = e.event_type.value
        sec = names.get(e.security_id or "", e.security_id or "")
        what = _EVENT_VERB.get(t, t.replace("_", " ").capitalize())
        if t in ("BUY_FILL", "SELL_FILL", "OPENING_POSITION") and e.quantity is not None:
            what = f"{what} {fmt_num(e.quantity, 'qty')} {sec}" + (f" at {fmt_num(e.price)} EGP" if e.price is not None else "")
        elif sec:
            what = f"{what}: {sec}"
        if t == "CORRECTION":
            status = "Correction of an earlier entry"
        elif e.event_id in corrected_by:
            status = "Cancelled by a correction (record the right entry separately)"
        else:
            status = ""
        rows.append({"Date": e.event_date, "What happened": what, "Amount (EGP)": None if e.amount is None else float(e.amount),
                     "Fees (EGP)": float(e.fees), "Status": status, "Note": e.note or "", "Type": t, "Event ID": e.event_id})
    return sorted(rows, key=lambda r: (r["Date"], r["Event ID"]), reverse=True)


def blocker_summary(body: dict[str, Any], split: Any) -> list[tuple[str, int]]:
    """How many securities each stored blocker applies to (tokens from the abstaining cards' coverage flags), most common
    first. ``split`` is ``plain.split_blockers``."""
    from collections import Counter

    cnt: Counter[str] = Counter()
    for c in body["cards"]:
        if c["action"] != "ABSTAIN":
            continue
        toks: set[str] = set()
        for f in c.get("coverage_flags") or []:
            if not f.startswith("FEATURE:"):
                toks.update(split(f))
        cnt.update(toks)
    return cnt.most_common()


def risk_profiles() -> list[Any]:
    from egxlab.portfolio.risk import load_profiles

    return sorted(load_profiles().values(), key=lambda p: (p.profile_id, p.version))


def backup_rows(backups_dir: Path) -> list[dict[str, Any]]:
    out = []
    if not backups_dir.exists():
        return out
    for d in sorted((p for p in backups_dir.iterdir() if p.is_dir()), reverse=True):
        mf = d / "manifest.json"
        info: dict[str, Any] = {"Backup": d.name, "Created": DASH, "Files": DASH, "Ledger head seq": DASH, "Integrity": "no manifest"}
        if mf.exists():
            try:
                m = json.loads(mf.read_text(encoding="utf-8"))
                info.update({"Created": m.get("created_at", DASH), "Files": len(m.get("files", {})),
                             "Ledger head seq": (m.get("ledger_head") or {}).get("seq", DASH),
                             "Integrity": m.get("integrity_check", DASH)})
            except (OSError, ValueError):
                info["Integrity"] = "manifest unreadable"
        out.append(info)
    return out
