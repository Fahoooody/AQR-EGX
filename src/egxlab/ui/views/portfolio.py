"""Portfolio: what you hold and your cash (as recorded in the selected report), suggested changes (never executed), history,
and forms to RECORD trades you already made at your broker. Recording is not ordering: nothing here places an order."""
from __future__ import annotations

import streamlit as st

from egxlab import contracts as C
from egxlab.ui import actions, charts
from egxlab.ui import components as UI
from egxlab.ui import helpers as H

SIDE = {"BUY": "Bought (purchase)", "SELL": "Sold (sale)"}
CASH = {"DEPOSIT": "Deposit into my account", "WITHDRAWAL": "Withdrawal from my account", "FEE": "Fee charged",
        "DIVIDEND_PAYMENT": "Dividend received"}


def _entry_origin(ctx: UI.Ctx) -> C.Origin:
    """Entries are labelled by the home: DEMO in a demo home, MANUAL (owner-entered) in a real one."""
    return C.Origin.DEMO if ctx.cfg.mode == "demo" else C.Origin.MANUAL


def _sid(key: str) -> str:
    if key not in st.session_state:
        st.session_state[key] = H.new_submission_id()
    return st.session_state[key]


def _gen(name: str) -> int:
    return int(st.session_state.get(f"gen_{name}", 0))


def _after(ok: bool, msg: str, key: str) -> None:
    """On success: a fresh submission id and a fresh (empty) form, so a later click cannot record the same entry again.
    On failure: same id and the typed values kept, so a retry stays idempotent."""
    if ok:
        st.session_state[key] = H.new_submission_id()
        st.session_state[f"gen_{key}"] = _gen(key) + 1
        st.session_state["last_record_msg"] = msg
        st.rerun()
    st.error(msg)


def _forms(ctx: UI.Ctx, secs: dict[str, str], evs: list) -> None:
    st.subheader("Record a transaction")
    st.markdown("<div class='egx-note order'><b>Recording is not ordering.</b> These forms only write your own record of something "
                "you already did at your broker, so the books stay right. EGX Quant Lab never sends orders anywhere.</div>",
                unsafe_allow_html=True)
    st.caption("A retry after a failed or interrupted submit never records twice, and each form empties after a successful "
               "record. Mistakes are fixed with a correction; nothing is overwritten or deleted.")
    if st.session_state.get("last_record_msg"):
        st.success(st.session_state.pop("last_record_msg"))
    acct, day = ctx.cfg.account_id, ctx.report.as_of_session
    t_trade, t_cash, t_corr = st.tabs(["Purchase or sale", "Cash", "Correct an entry"])
    with t_trade:
        if not secs:
            st.caption("No securities in this report to record against.")
        else:
            with st.form(f"form_fill_{_gen('sid_fill')}"):
                c1, c2, c3 = st.columns(3)
                sec = c1.selectbox("Security", list(secs), format_func=secs.get)
                side = c2.selectbox("Bought or sold", list(SIDE), format_func=SIDE.get)
                td = c3.date_input("Trade date", value=day)
                c4, c5, c6 = st.columns(3)
                qty = c4.text_input("Quantity (shares)")
                px = c5.text_input("Price per share (EGP)")
                fees = c6.text_input("Fees paid (EGP)", value="0")
                has_sd = st.checkbox("I know the settlement date")
                sd = st.date_input("Settlement date", value=day)
                note = st.text_input("Note (optional)", key=f"fill_note_{_gen('sid_fill')}")
                if st.form_submit_button("Record this trade", icon=":material/edit_note:"):
                    try:
                        ok, msg = actions.submit_fill(
                            ctx.cfg.db_path, account_id=acct, side=side, security_id=sec, trade_date=td, quantity=H.parse_decimal(qty),
                            price=H.parse_decimal(px), fees=H.parse_decimal(fees or "0", positive=False),
                            settlement_date=sd if has_sd else None, submission_id=_sid("sid_fill"), note=note,
                            origin=_entry_origin(ctx), mode=ctx.cfg.mode)
                    except ValueError as e:
                        ok, msg = False, f"Not recorded: {e}"
                    _after(ok, msg, "sid_fill")
    with t_cash:
        with st.form(f"form_cash_{_gen('sid_cash')}"):
            c1, c2, c3 = st.columns(3)
            kind = c1.selectbox("Type", list(CASH), format_func=CASH.get)
            on = c2.date_input("Date", value=day, key=f"cash_date_{_gen('sid_cash')}")
            amt = c3.text_input("Amount (EGP)")
            csec = st.selectbox("Security (only for dividends or fees; optional)", [""] + list(secs), format_func=lambda s: secs.get(s, "none"))
            cnote = st.text_input("Note (optional)", key=f"cash_note_{_gen('sid_cash')}")
            if st.form_submit_button("Record cash movement", icon=":material/payments:"):
                try:
                    ok, msg = actions.submit_cash(ctx.cfg.db_path, account_id=acct, kind=kind, on=on, amount=H.parse_decimal(amt),
                                                  submission_id=_sid("sid_cash"), security_id=csec or None, note=cnote,
                                                  origin=_entry_origin(ctx), mode=ctx.cfg.mode)
                except ValueError as e:
                    ok, msg = False, f"Not recorded: {e}"
                _after(ok, msg, "sid_cash")
    with t_corr:
        targets = [e for e in evs if e.event_type != C.LedgerEventType.CORRECTION]
        if not targets:
            st.caption("No recorded entries to correct yet.")
        else:
            labels = {r["Event ID"]: f"{r['Date']} · {r['What happened']}" for r in H.ledger_plain_rows(targets, secs)}
            with st.form(f"form_corr_{_gen('sid_corr')}"):
                tgt = st.selectbox("Entry to correct", list(labels), format_func=labels.get)
                con = st.date_input("Correction date", value=day, key=f"corr_date_{_gen('sid_corr')}")
                reason = st.text_input("Why (required)")
                if st.form_submit_button("Record correction", icon=":material/undo:"):
                    ok, msg = actions.submit_correction(ctx.cfg.db_path, account_id=acct, corrects_event_id=tgt, on=con, reason=reason,
                                                        submission_id=_sid("sid_corr"), origin=_entry_origin(ctx),
                                                        mode=ctx.cfg.mode)
                    _after(ok, msg, "sid_corr")


def render(ctx: UI.Ctx) -> None:
    from egxlab.ledger.writer import events

    b = ctx.body
    bk = b["book"]
    UI.header("Portfolio", f"Your holdings and cash as recorded in the report for <b>{ctx.report.as_of_session}</b>.")
    st.info("EGX Quant Lab never places orders. You buy and sell at your broker; then record what happened below so these figures "
            "stay accurate. New records show in the history at once and in the totals after the next daily report.",
            icon=":material/handshake:")
    positions = bk.get("positions") or {}
    UI.tiles([("Total value (EGP)", UI.amount(bk.get("equity")), "Cash plus holdings at the report's prices."),
              ("Available cash (EGP)", UI.amount(bk.get("available_cash")), "Settled cash not reserved for pending trades."),
              ("Holdings value (EGP)", UI.amount(bk.get("holdings_value")), None),
              ("Settled cash (EGP)", UI.amount(bk.get("cash_settled")), None),
              ("Waiting to settle (EGP)", UI.amount(bk.get("pending_net")), "Trades recorded but not yet settled."),
              ("Dividends due (EGP)", UI.amount(bk.get("receivables")), "Dividends announced but not yet received."),
              ("Realised gains or losses (EGP)", UI.amount(bk.get("realized_pnl")), "From completed sales."),
              ("Fees paid (EGP)", UI.amount(bk.get("fees_total")), "Fees you recorded.")])
    for w in bk.get("warnings", []):
        st.warning(w, icon=":material/warning:")

    st.subheader("Holdings")
    if not positions:
        UI.empty_state("No holdings recorded", "Record a purchase below. It appears here after the next daily report.", ":material/inventory_2:")
    else:
        UI.table(H.position_rows(b), column_config={"Stale": st.column_config.TextColumn("Price status")})

    st.subheader("Suggested changes")
    prop = b.get("proposal")
    changes = H.proposal_changes(prop)
    if changes:
        st.markdown("<div class='egx-note order'><b>Suggestions only, not executed.</b> They follow the risk profile's limits. "
                    "You decide, and you place any order yourself at your broker.</div>", unsafe_allow_html=True)
        tick = {c["security_id"]: c["ticker"] for c in b["cards"]}
        UI.table([{"Security": tick.get(p["security_id"], p["security_id"]), "Shares now": p.get("current_qty"),
                   "Suggested shares": p.get("target_qty"), "Funding": H.funding_label(p),
                   "Estimated price (EGP)": p.get("est_price"), "Estimated fees (EGP)": p.get("est_cost"),
                   "Why": p.get("reason", "")} for p in changes])
        for x in prop.get("blocked") or []:          # e.g. targets settled cash cannot fund yet
            st.warning(x, icon=":material/schedule:")
        st.caption(f"{(b.get('cost_model') or {}).get('label', '')} Estimated fees use that model only.")
        if prop.get("constraints_applied"):
            with st.expander("Limits applied to these suggestions"):
                st.markdown("\n".join(f"- {x}" for x in prop["constraints_applied"]))
    else:
        st.caption("No suggested changes in this report.")

    secs = {c["security_id"]: f"{c['ticker']} · {c.get('name_en') or c['security_id']}" for c in b["cards"]}
    names = {c["security_id"]: c["ticker"] for c in b["cards"]}
    evs = events(ctx.store, C.Lane.ACTUAL, ctx.cfg.account_id)
    _forms(ctx, secs, evs)

    st.subheader("History")
    eq = H.equity_series(ctx.reports)
    if len(eq) >= 2:
        st.plotly_chart(charts.equity_figure(eq, ctx.pal), width="stretch", config={"displaylogo": False, "displayModeBar": False})
    evs = events(ctx.store, C.Lane.ACTUAL, ctx.cfg.account_id)        # re-read so a new record shows in the same run
    rows = H.ledger_plain_rows(evs, names)
    if not rows:
        UI.empty_state("No transactions recorded yet", "Use the forms above to record trades and cash movements.", ":material/receipt_long:")
    else:
        types = sorted({r["Type"] for r in rows})
        pick = st.multiselect("Show only", types, key="ledger_types", format_func=lambda t: t.replace("_", " ").capitalize())
        shown = [r for r in rows if not pick or r["Type"] in pick]
        st.caption(f"{len(shown)} of {len(rows)} recorded entries, newest first. Corrected entries stay visible and are marked.")
        import pandas as pd

        df = pd.DataFrame([{k: v for k, v in r.items() if k not in ("Type", "Event ID")} for r in shown])
        df["Amount (EGP)"] = pd.to_numeric(df["Amount (EGP)"], errors="coerce")      # empty, not "None", where no amount applies
        UI.table(df,
                 column_config={"Amount (EGP)": st.column_config.NumberColumn(format="%.2f"),
                                "Fees (EGP)": st.column_config.NumberColumn(format="%.2f")})

    paper = b.get("paper")
    with st.expander("Practice portfolio (simulation, not your money)"):
        if paper:
            st.caption(f"Simulated trades only, kept separate from your real records. Total value {UI.money(paper['equity'])}; "
                       f"settled cash {UI.money(paper['cash_settled'])}; {paper['events']} simulated events.")
            UI.table([{"Security": names.get(k, k), "Simulated shares": H.fmt_num(v, "qty")} for k, v in sorted(paper["positions"].items())])
        else:
            st.caption("No practice portfolio in this report (it runs only for an approved strategy).")

    with st.expander("Risk profiles (read-only)"):
        prof = b.get("profile") or {}
        st.markdown(f"This report used the **{prof.get('label', prof.get('id', H.DASH))}** profile (version {prof.get('version', H.DASH)}). "
                    "A profile changes limits, suggested position sizes and which buy suggestions are allowed (a stricter profile "
                    "can turn a buy into watch, avoid or reduce); it never changes prices, forecasts or recorded facts. It is chosen when the daily report is produced (`egxlab daily --profile <name>`); this page cannot change it.")
        UI.table([{"Profile": p.label, "Version": p.version, "Max holdings": p.max_positions,
                   "Max share per company": f"{float(p.max_weight_per_name):.0%}", "Cash kept aside": f"{float(p.cash_reserve_pct):.0%}",
                   "Max days to sell": str(p.max_days_to_exit), "Minimum track record": p.min_forecast_confidence.capitalize(),
                   "New buys allowed": "Yes" if p.allow_new_buys else "No"} for p in H.risk_profiles()])
