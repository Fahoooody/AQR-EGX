"""EGX Quant Lab local dashboard (single user, 127.0.0.1).

Start:  uv run egxlab dashboard      (or: streamlit run src/egxlab/ui/app.py -- --mode demo [--home DIR])

Viewing uses a read-only store handle. Writes (manual ledger entries, research approval) open a
writer only for the duration of the action (see ``egxlab.ui.actions``). Report numbers are shown
exactly as stored in the DailyReport body; only the close-price history is read from bars.
"""
from __future__ import annotations

import os
import sys
from datetime import date
from pathlib import Path

import pandas as pd
import streamlit as st

from egxlab import contracts as C
from egxlab.config import load_settings
from egxlab.db.store import Store
from egxlab.ui import actions, charts, helpers as H

st.set_page_config(page_title="EGX Quant Lab", layout="wide")

PAGES = ["Daily report", "Data coverage", "Portfolio & ledger", "Research", "Operations"]
_CSS = """<style>
.egx-banner{padding:.6rem 1rem;border-radius:6px;font-weight:600;margin:0 0 .75rem 0}
.egx-banner.demo{background:#fab219;color:#0b0b0b}
.egx-banner.real{background:#184f95;color:#ffffff}
.egx-unexec{border-left:4px solid #ec835a;padding:.3rem .8rem;margin:.4rem 0}
.egx-paper{border-left:4px solid #898781;padding:.3rem .8rem;margin:.4rem 0}
</style>"""


# ------------------------------------------------------------------ settings / store
def _settings():
    args = H.parse_args(sys.argv[1:])
    mode = args.mode or os.environ.get("EGXLAB_UI_MODE")
    home = args.home or os.environ.get("EGXLAB_UI_HOME")
    kw = {}
    if mode:
        kw["mode"] = mode
    if home:
        kw["home"] = Path(home)
    return load_settings(args.config, **kw)


def df_show(rows, **kw) -> None:
    df = rows if isinstance(rows, pd.DataFrame) else pd.DataFrame(rows)
    if df.empty:
        st.caption("Nothing recorded yet.")
        return
    st.dataframe(df, hide_index=True, width="stretch", **kw)


def sid_for(key: str) -> str:
    if key not in st.session_state:
        st.session_state[key] = H.new_submission_id()
    return st.session_state[key]


def after_action(ok: bool, msg: str, key: str | None = None) -> None:
    (st.success if ok else st.error)(msg)
    if ok and key:
        st.session_state[key] = H.new_submission_id()  # fresh nonce; a retry of the same click stays idempotent


# ------------------------------------------------------------------ pages
def page_report(store: Store, cfg, origins) -> None:
    reps = H.list_reports(store)
    if not reps:
        st.info("No stored daily report. Run `egxlab daily` (or `egxlab --mode demo demo`) first.")
        return
    labels = [f"{r.as_of_session}  ({r.report_id})" for r in reps]
    choice = st.selectbox("Report (latest first)", labels, index=0)
    rep = reps[labels.index(choice)]
    b = rep.body
    st.caption(f"Issued {b['issued_at']} | run {b['run_id']} | profile {b['profile']['id']} v{b['profile']['version']} | "
               f"strategy: {b['strategy'] or 'none approved (baseline forecasts only)'} | clock: {b.get('clock', 'recorded')} | "
               f"numeric hash {rep.numeric_hash[:12]}")
    st.subheader(f"Coverage on {rep.as_of_session}")
    tiles = H.coverage_tiles(b)
    for row in (tiles[:4], tiles[4:]):
        for col, (label, value) in zip(st.columns(4), row):
            col.metric(label, value)
    for f in b["coverage"].get("flags", []):
        st.warning(f)

    st.subheader("Recommendations")
    primary = int(b["primary_horizon"])
    df_show(H.cards_table(b))
    st.caption(f"Median and interval are for the {primary}-session horizon. q05 to q95 is a central 90% predictive interval for the "
               "future quoted close (not a min/max, not a confidence interval for the mean). Where only quartiles exist the interval is "
               "marked 'not supported'. Confidence comes from each model's matured forward record. Manual execution only.")
    if b.get("narrative"):
        with st.expander(f"Summary (source: {b['narrative']['source']})"):
            st.write(b["narrative"]["text"])

    st.subheader("Card detail")
    cards = b["cards"]
    names = [f"{c['ticker']}: {c.get('name_en') or ''}" for c in cards]
    c = cards[names.index(st.selectbox("Security", names))]
    st.markdown(f"**{c['ticker']}** | {c.get('name_en') or ''} | {c.get('name_ar') or ''} | action **{c['action']}** | {c['reason']}")
    if c.get("proposed_qty_change"):
        st.markdown(f"<div class='egx-unexec'>Proposed quantity change {c['proposed_qty_change']}: <b>unexecuted</b>; manual execution only.</div>",
                    unsafe_allow_html=True)
    st.markdown("**Forecasts by horizon**")
    df_show(H.horizon_rows(c))
    st.caption("The Interval column states what each horizon supports: q05 to q95 is a central 90% predictive interval; "
               "where only quartiles exist it is a central 50% interval and q05/q95 are not supported.")
    hist = H.price_history(store, c["security_id"], rep.as_of_session, origins)
    st.plotly_chart(charts.price_fan_figure(hist, H.fan_quantiles(c, primary), primary, c["ticker"]), width="stretch")
    st.caption("History: stored closes up to the report session. Fan: the report's stored quantiles at the horizon only; its edges are "
               "straight lines from the anchor close for display, not a modelled path. Unsupported quantiles are not drawn.")
    left, right = st.columns(2)
    with left:
        st.markdown("**Risk components**")
        df_show(pd.DataFrame(H.risk_rows(c), columns=["Component", "Value"]))
    with right:
        st.markdown("**Exit / reevaluation conditions**")
        for e in c.get("exit_conditions") or ["none stored"]:
            st.markdown(f"- {e}")
    st.markdown("**News (source-linked)**")
    news = H.news_rows(c)
    if not news:
        st.caption("No news in the report window for this security.")
    for n in news:
        links = ", ".join(f"[{u}]({u})" if u.startswith(("http://", "https://")) else u for u in n["sources"]) or "no source"
        st.markdown(f"- {n['fact']}  \n  direction: {n['direction']} | uncertainty: {n['uncertainty']} | mechanism: {n['mechanism']} | "
                    f"assumptions: {n['assumptions']} | sources: {links}")
    st.markdown("**Coverage flags**")
    for f in c.get("coverage_flags") or ["none"]:
        st.markdown(f"- {f}")
    with st.expander("Record integrity"):
        st.json({"numeric_hash": rep.numeric_hash, "inputs": b["inputs"], "ai_usage": b["ai_usage"]})


def page_coverage(store: Store, cfg, origins) -> None:
    from egxlab.ingest.coverage import coverage_report
    from egxlab.marketdata import sessions as market_sessions

    cal = market_sessions(store, origins=sorted(origins, key=lambda o: o.value))
    if not cal:
        st.info("No price bars in this store.")
        return
    opts = {"Last 20 sessions": 20, "Last 60 sessions": 60, "Last 120 sessions": 120, "Everything": None}
    n = opts[st.selectbox("Window", list(opts), index=1)]
    start = H.window_start(cal, n)
    covs = coverage_report(store, start, cal[-1], origins=sorted(origins, key=lambda o: o.value))
    st.caption(f"Window {start} to {cal[-1]} over {len([d for d in cal if d >= start])} observed sessions (calendar taken from the data). "
               "Latest session = newest session with any bar.")
    rows = H.coverage_rows(covs, H.security_origins(store), cal[-1])
    n_stale = sum(1 for r in rows if r["Stale"] == "STALE")
    c1, c2, c3 = st.columns(3)
    c1.metric("Securities", len(rows))
    c2.metric("Stale (last bar older than latest session)", n_stale)
    c3.metric("With gaps", sum(1 for r in rows if r["Gaps"] != H.DASH))
    df_show(rows)
    st.subheader("Open quarantine items")
    q = H.quarantine_rows(store)
    if q:
        df_show(q)
    else:
        st.success("No unresolved quarantine items.")
    st.subheader("Source registry")
    st.caption("Only CERTIFIED sources with a tested adapter may feed real evidence. Live adapters are disabled stubs.")
    df_show(H.source_rows())


def page_portfolio(store: Store, cfg, origins) -> None:
    reps = H.list_reports(store)
    if not reps:
        st.info("No stored daily report yet; the book below comes from the latest report.")
        return
    rep = reps[0]
    b = rep.body
    bk = b["book"]
    st.subheader(f"Actual lane: book at {rep.as_of_session} (latest report)")
    st.caption("Manually entered fills and cash only. New entries appear in the event list at once and in this book at the next daily run.")
    tiles = [("Settled cash", bk["cash_settled"]), ("Available to buy", bk["available_cash"]), ("Pending settlement", bk["pending_net"]),
             ("Dividend receivables", bk["receivables"]), ("Holdings value", bk["holdings_value"]), ("Equity", bk["equity"]),
             ("Realized P&L", bk.get("realized_pnl")), ("Fees paid", bk.get("fees_total"))]
    for row in (tiles[:4], tiles[4:]):
        for col, (label, v) in zip(st.columns(4), row):
            col.metric(label + " (EGP)", H.fmt_num(v))
    for w in bk.get("warnings", []):
        st.warning(w)
    st.markdown("**Holdings**")
    df_show(H.position_rows(b))

    st.markdown("**Proposal** (unexecuted)")
    prop = b.get("proposal")
    if prop:
        st.markdown(f"<div class='egx-unexec'>Proposal from {prop.get('method')} for {prop.get('as_of_session')}: "
                    "<b>not executed</b>. The owner decides and enters real fills by hand.</div>", unsafe_allow_html=True)
        df_show(H.proposal_rows(prop))
    else:
        st.caption("No proposal in this report.")

    st.markdown("**Paper lane** (simulation; separate from your actual holdings)")
    paper = b.get("paper")
    if paper:
        st.markdown(f"<div class='egx-paper'>Paper account <code>{paper['account']}</code>: simulated fills only, not money held. "
                    f"Equity {H.fmt_num(paper['equity'])} | settled cash {H.fmt_num(paper['cash_settled'])} | events {paper['events']} | "
                    f"fills this run {paper['fills_appended']} | rebalanced: {paper['rebalanced']}</div>", unsafe_allow_html=True)
        df_show([{"Security": k, "Paper shares": H.fmt_num(v, "qty")} for k, v in sorted(paper["positions"].items())])
        for r in paper.get("rejections", []):
            st.caption(f"Rejected paper order: {r}")
    else:
        st.caption("No paper lane in this report (no approved strategy).")

    acct = cfg.account_id
    evs = []
    secs = {c["security_id"]: f"{c['ticker']} ({c['security_id']})" for c in b["cards"]}
    from egxlab.ledger.writer import events

    evs = events(store, C.Lane.ACTUAL, acct)
    st.subheader("Record an entry (actual lane)")
    st.caption("Each form carries a submission id; a double click or retry never duplicates. Corrections are new events; nothing is overwritten.")
    t_fill, t_cash, t_corr = st.tabs(["Fill", "Cash movement", "Correction"])
    with t_fill:
        with st.form("form_fill"):
            c1, c2, c3 = st.columns(3)
            sec = c1.selectbox("Security", list(secs), format_func=secs.get)
            side = c2.selectbox("Side", ["BUY", "SELL"])
            td = c3.date_input("Trade date", value=rep.as_of_session)
            c4, c5, c6 = st.columns(3)
            qty = c4.text_input("Quantity (shares)")
            px = c5.text_input("Price (EGP)")
            fees = c6.text_input("Fees (EGP)", value="0")
            has_sd = st.checkbox("Add settlement date")
            sd = st.date_input("Settlement date", value=rep.as_of_session)
            note = st.text_input("Note", key="fill_note")
            if st.form_submit_button("Record fill"):
                try:
                    ok, msg = actions.submit_fill(
                        cfg.db_path, account_id=acct, side=side, security_id=sec, trade_date=td, quantity=H.parse_decimal(qty),
                        price=H.parse_decimal(px), fees=H.parse_decimal(fees or "0", positive=False), settlement_date=sd if has_sd else None,
                        submission_id=sid_for("sid_fill"), note=note)
                except ValueError as e:
                    ok, msg = False, f"Refused: {e}"
                after_action(ok, msg, "sid_fill")
    with t_cash:
        with st.form("form_cash"):
            c1, c2, c3 = st.columns(3)
            kind = c1.selectbox("Kind", ["DEPOSIT", "WITHDRAWAL", "FEE", "DIVIDEND_PAYMENT"])
            on = c2.date_input("Date", value=rep.as_of_session, key="cash_date")
            amt = c3.text_input("Amount (EGP)")
            csec = st.selectbox("Security (dividends/fees only; optional)", [""] + list(secs), format_func=lambda s: secs.get(s, "none"))
            cnote = st.text_input("Note", key="cash_note")
            if st.form_submit_button("Record cash movement"):
                try:
                    ok, msg = actions.submit_cash(cfg.db_path, account_id=acct, kind=kind, on=on, amount=H.parse_decimal(amt),
                                                  submission_id=sid_for("sid_cash"), security_id=csec or None, note=cnote)
                except ValueError as e:
                    ok, msg = False, f"Refused: {e}"
                after_action(ok, msg, "sid_cash")
    with t_corr:
        targets = [e for e in evs if e.event_type != C.LedgerEventType.CORRECTION]
        if not targets:
            st.caption("No events to correct.")
        else:
            with st.form("form_corr"):
                tgt = st.selectbox("Event to correct", [e.event_id for e in targets],
                                   format_func=lambda i: next(f"{e.event_date} {e.event_type.value} {e.security_id or ''} [{e.event_id}]"
                                                              for e in targets if e.event_id == i))
                con = st.date_input("Correction date", value=rep.as_of_session, key="corr_date")
                reason = st.text_input("Reason (required)")
                if st.form_submit_button("Record correction"):
                    ok, msg = actions.submit_correction(cfg.db_path, account_id=acct, corrects_event_id=tgt, on=con, reason=reason,
                                                        submission_id=sid_for("sid_corr"))
                    after_action(ok, msg, "sid_corr")
    # re-read after any write so the list shows the new event in the same run
    evs = events(store, C.Lane.ACTUAL, acct)
    st.subheader(f"Actual-lane ledger events ({len(evs)})")
    st.caption("Append-only and hash-chained. Corrected events stay visible and are marked; the correcting event links back to them.")
    df_show(H.ledger_rows(evs))


def page_research(store: Store, cfg, origins) -> None:
    from egxlab.research import registry

    st.subheader("Hypothesis queue")
    df_show(H.queue_rows(store))
    st.caption("Trial counts include failed, errored and abandoned trials of the whole family.")
    packets = store.query(registry.PromotionPacket)
    st.subheader(f"Promotion packets ({len(packets)})")
    if not packets:
        st.caption("No promotion packets recorded.")
    for p in packets:
        label = f"{p.packet_id} | {p.strategy_version} | gates {'ALL PASSED' if p.all_passed else 'FAILED'} | {p.origin.value}"
        with st.expander(label):
            if p.origin in (C.Origin.DEMO, C.Origin.FIXTURE):
                st.warning("Origin DEMO/FIXTURE: not evidence.")
            st.markdown(f"Family `{p.family}`, hypothesis `{p.hypothesis_id}`, {p.n_trials_family} trials in family, "
                        f"{len(p.holdout_accesses)} holdout access(es).")
            st.markdown("**Gate results** (computed by software; judge notes cannot change them)")
            df_show(H.gate_rows(p))
            st.markdown("**Trials**")
            df_show([{"#": t.get("trial_number"), "Status": t.get("status"), "Holdout": t.get("used_holdout"), "Error": t.get("error") or "",
                      "Metrics": str(t.get("metrics"))} for t in p.trials])
            if p.judge_notes:
                st.markdown("**Judge notes**")
                df_show(p.judge_notes)
            with st.form(f"approve_{p.packet_id}"):
                who = st.text_input("Owner name", key=f"who_{p.packet_id}")
                stmt = st.text_area("Explicit approval statement (at least 10 characters)", key=f"stmt_{p.packet_id}")
                ok_box = st.checkbox("I explicitly approve this strategy for the daily lane", key=f"ok_{p.packet_id}")
                if st.form_submit_button("Approve"):
                    ok, msg = actions.submit_approval(cfg.db_path, packet_id=p.packet_id, approved_by=who, statement=stmt, confirmed=ok_box)
                    (st.success if ok else st.error)(msg)
    st.subheader("Approvals")
    df_show(H.approval_rows(store))
    act = registry.active_approval(store, origins=set(origins))
    st.caption(f"Active approval for this mode: {act.approval_id if act else 'none (baseline forecasts only)'}")


def page_ops(store: Store, cfg, origins) -> None:
    from egxlab.ledger.writer import verify_chain

    st.subheader("Ledger chain check")
    ok, bad = verify_chain(store)
    (st.success if ok else st.error)("Ledger hash chain verified." if ok else f"Ledger chain BROKEN at seq {bad}.")
    st.subheader("Runs")
    df_show(H.run_rows(store))
    st.subheader("AI usage")
    df_show(H.usage_rows(store))
    st.subheader("Backups")
    st.caption(f"Directory: {cfg.backups_dir}")
    rows = H.backup_rows(cfg.backups_dir)
    if rows:
        df_show(rows)
    else:
        st.warning("No backups found in the backups directory.")


PAGE_FNS = {"Daily report": page_report, "Data coverage": page_coverage, "Portfolio & ledger": page_portfolio,
            "Research": page_research, "Operations": page_ops}


# ------------------------------------------------------------------ main
def main() -> None:
    cfg = _settings()
    st.markdown(_CSS, unsafe_allow_html=True)
    if not cfg.db_path.exists():
        kind, text = H.banner(cfg.mode)
        st.markdown(f"<div class='egx-banner {kind}'>{text}</div>", unsafe_allow_html=True)
        st.error(f"No database at {cfg.db_path}. Build the demo with `egxlab --mode demo demo --replay 40` or run the daily job.")
        return
    store = Store.open_readonly(cfg.db_path)
    try:
        reps = H.list_reports(store)
        kind, text = H.banner(cfg.mode, reps[0].body.get("clock") if reps else None)
        st.markdown(f"<div class='egx-banner {kind}'>{text}</div>", unsafe_allow_html=True)
        st.sidebar.title("EGX Quant Lab")
        st.sidebar.caption(f"mode: {cfg.mode} | account: {cfg.account_id}")
        page = st.sidebar.radio("Page", PAGES)
        from egxlab.pipeline import origins_for

        st.title(page)
        PAGE_FNS[page](store, cfg, origins_for(cfg.mode))
    finally:
        store.close()


main()
