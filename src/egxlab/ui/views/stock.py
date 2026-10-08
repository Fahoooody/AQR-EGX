"""Stock details: find a security, then its dated price, recommendation (or why there is none), forecast ranges in plain
language, risk, news and sources. Forecast values are the stored quantiles; missing ones are reported as unavailable."""
from __future__ import annotations

from html import escape

import streamlit as st

from egxlab.ui import charts
from egxlab.ui import components as UI
from egxlab.ui import helpers as H
from egxlab.ui import plain


def _pick_from_table() -> None:
    sel = st.session_state.get("browse_tbl")
    sel_obj = sel.get("selection", {}) if isinstance(sel, dict) else getattr(sel, "selection", {})
    rows = sel_obj.get("rows") if isinstance(sel_obj, dict) else getattr(sel_obj, "rows", None)
    shown = st.session_state.get("_browse_ids") or []
    if rows and rows[0] < len(shown):
        st.session_state["stock_sec"] = shown[rows[0]]


def _browse(body: dict) -> None:
    rows = H.browse_rows(body)
    with st.expander(f"Find a security ({len(rows)} in this report)", expanded=len(rows) > 12):
        c1, c2, c3 = st.columns(3)
        text = c1.text_input("Search by ticker or company", key="browse_q", placeholder="e.g. COMI or bank")
        acts = sorted({r["Action"] for r in rows})
        pick_acts = c2.multiselect("Recommendation", acts, key="browse_act", format_func=lambda a: plain.action_info(a)["label"])
        pick_status = c3.multiselect("Price", ["Current", "Stale", "No price"], key="browse_status")
        held = st.checkbox("Only securities I hold", key="browse_held")
        shown = H.filter_rows(rows, text, pick_acts, pick_status, held)
        st.caption(f"Showing {len(shown)} of {len(rows)}. Select a row to open it below.")
        st.session_state["_browse_ids"] = [r["security_id"] for r in shown]
        import pandas as pd

        view = pd.DataFrame([{**{k: v for k, v in r.items() if k != "security_id"}, "Action": plain.action_info(r["Action"])["label"],
                              "Price date": r["Price date"] or H.DASH} for r in shown])
        if len(view):
            view["Price (EGP)"] = pd.to_numeric(view["Price (EGP)"], errors="coerce")      # blank, not "None", when no price
        UI.table(view, key="browse_tbl", on_select=_pick_from_table, selection_mode="single-row",
                 height=min(420, 38 + 35 * max(len(view), 1)),
                 column_config={"Price (EGP)": st.column_config.NumberColumn(format="%.2f"), "Action": "Recommendation"})


def _forecast(ctx: UI.Ctx, c: dict) -> None:
    b = ctx.body
    st.subheader("Forecast")
    fcs = c.get("forecasts") or {}
    if not fcs:
        st.info("No forecast is available for this security in this report. The system does not make one up when data is missing.",
                icon=":material/visibility_off:")
        return
    if c["action"] == "ABSTAIN":
        st.warning("This security has no recommendation because required information is missing (see above). The forecast "
                   "below is stored but unverified: treat it as background only.", icon=":material/report:")
    horizons = sorted(int(h) for h in fcs)
    primary = int(b["primary_horizon"])
    h = st.segmented_control("Forecast horizon (trading sessions ahead)", horizons, default=primary if primary in horizons else horizons[0],
                             format_func=lambda x: f"{x} sessions", key=f"hz_{c['security_id']}") or primary
    v = H.forecast_view(c, h)
    if v["kind"] in ("none", "abstained"):
        st.info(f"No forecast for {h} sessions ahead. {v.get('reason', '')}", icon=":material/visibility_off:")
    else:
        cols = st.columns(3)
        cols[0].markdown(f"<div class='egx-kv'>Middle estimate in {h} sessions</div><div class='egx-range'>{UI.money(v['median'])}</div>",
                         unsafe_allow_html=True)
        wide = (f"{H.fmt_num(v['low90'])} – {H.fmt_num(v['high90'])} EGP" if v["kind"] == "90" else "Not available")
        cols[1].markdown(f"<div class='egx-kv'>Central 90% interval (model-estimated)</div><div class='egx-range'>{wide}</div>",
                         unsafe_allow_html=True)
        mid = (f"{H.fmt_num(v['low50'])} – {H.fmt_num(v['high50'])} EGP" if v["low50"] is not None and v["high50"] is not None
               else "Not available")
        cols[2].markdown(f"<div class='egx-kv'>Central 50% interval (model-estimated)</div><div class='egx-range'>{mid}</div>",
                         unsafe_allow_html=True)
        basis = ("this security's own past " + f"{h}-session price moves (historical-return quantiles)"
                 if ".empirical." in str(v.get("model") or "") else "a model of recent price moves")
        st.caption(f"Compared with the last price used, {UI.money(v['anchor'])}. These intervals are estimated from {basis}; their "
                   "90% and 50% are nominal (what the model intends), not a measured record of how often these forecasts "
                   "were right. They are not limits or guarantees: prices can and do end outside them, and the past may not repeat.")
        if v["kind"] == "50":
            st.caption("A central 90% interval is not shown for this horizon: there is not enough independent price history to support it.")
        if h == primary and c.get("net_opportunity") is not None:
            st.caption(f"Middle forecast after modeled fees ({h} sessions): **{H.fmt_num(c['net_opportunity'], 'pct')}**. "
                       f"{(b.get('cost_model') or {}).get('label', '')}")
    conf = plain.confidence_info(c.get("confidence"))
    cb = b["coverage"].get("confidence_basis") or {}
    detail, label = "", conf["label"]
    if cb.get("n_scored"):
        cov = cb.get("empirical_coverage")
        detail = (f" Across all followed securities, for the {primary}-session horizon only: {cb['n_scored']} earlier forecasts have "
                  f"matured (about {cb.get('n_effective', '?')} independent ones), and the {int(round(float(cb.get('nominal', 0)) * 100))}% "
                  f"range contained the actual price {'an unknown share' if cov is None else format(float(cov), '.0%')} of the time.")
        if (c.get("confidence") or "NONE") == "NONE":
            label = "Not rated for this security (no main-horizon forecast)"
    st.caption(f"Track record: **{label}**. {conf['explain']}{detail}")
    hist = H.price_history(ctx.store, c["security_id"], ctx.report.as_of_session, ctx.origins)
    if len(hist):
        q = H.fan_quantiles(c, h) if v["kind"] not in ("none", "abstained") else {}
        st.plotly_chart(charts.price_fan_figure(hist, q, h, c["ticker"], ctx.pal), width="stretch", config={"displaylogo": False, "displayModeBar": False})
        st.caption("The shaded ranges are drawn as straight lines from the last close for readability; they are not a predicted path.")
    else:
        st.caption("No stored price history to chart.")


def _risk(c: dict) -> None:
    r = c.get("risk") or {}
    st.subheader("Risk")
    UI.risk_badge(r.get("level"))
    lines = []
    if r.get("volatility_ann") is not None:
        lines.append(f"- Typical yearly price swing (volatility): **{H.fmt_num(r['volatility_ann'], 'pct0')}**")
    if r.get("downside_q05_20d") is not None:
        lines.append(f"- In the worst 1 in 20 past 20-session periods, the price moved by **{H.fmt_num(r['downside_q05_20d'], 'pct')}** or worse")
    if r.get("concentration"):
        lines.append(f"- Share of your portfolio: **{H.fmt_num(r['concentration'], 'pct0')}**")
    if r.get("days_to_exit") is not None:
        lines.append(f"- Estimated time to sell the holding within the profile's trading-volume limit: **{float(r['days_to_exit']):.1f}** sessions")
    st.markdown("\n".join(lines) or "No risk measures were stored.")
    vetoes = [plain.explain_item(v) for v in r.get("vetoes") or []]
    if vetoes:
        st.markdown("**Risk limits that apply**")
        UI.points(vetoes, show_category=False)


def render(ctx: UI.Ctx) -> None:
    b = ctx.body
    UI.header("Stock details", "Search for a security, then read its price, recommendation, forecast and risk.")
    _browse(b)
    cards = {c["security_id"]: c for c in b["cards"]}
    if not cards:
        UI.empty_state("No securities in this report", "Run the daily report to see securities here.")
        return
    if st.session_state.get("stock_sec") not in cards:
        st.session_state["stock_sec"] = next(iter(cards))
    sid = st.selectbox("Security", list(cards), key="stock_sec", format_func=lambda s: H.card_label(cards[s]))
    c = cards[sid]

    with st.container(border=True):
        st.subheader(f"{c['ticker']} · {c.get('name_en') or ''}")
        if c.get("name_ar"):
            st.markdown(f"<div class='egx-ar' dir='auto'>{escape(c['name_ar'])}</div>", unsafe_allow_html=True)
        with st.container(horizontal=True):
            UI.action_badge(c["action"])
            if c.get("held_shares"):
                st.badge(f"You hold {H.fmt_num(c['held_shares'], 'qty')} shares", icon=":material/account_balance_wallet:", color="blue")
        left, right = st.columns([2, 3], gap="large")
        with left:
            if c.get("price") is None:
                st.markdown("<div class='egx-kv'>Last price</div><div class='egx-price'>Not available</div>", unsafe_allow_html=True)
                st.caption("No usable price is stored for this security.")
            else:
                st.markdown(f"<div class='egx-kv'>Last price</div><div class='egx-price'>{UI.money(c['price'])}</div>", unsafe_allow_html=True)
                tone, label = ("warning", "Stale price") if c.get("stale") else ("good", "Current price")
                st.markdown(f"Closing price on <b>{c.get('price_session') or H.DASH}</b> &nbsp; {UI.pill(label, tone)}", unsafe_allow_html=True)
                if c.get("stale"):
                    st.caption("Newer prices are missing, so treat this one with care.")
        with right:
            a = plain.action_info(c["action"])
            st.markdown(f"**Recommendation: {a['label']}**")
            st.caption(a["explain"])
            UI.points(plain.reason_points(c["reason"], c.get("coverage_flags")))
            if str(c.get("proposed_qty_change") or "0").strip("0.") not in ("", "-"):
                st.markdown(f"<div class='egx-note order'>Suggested change: {H.fmt_num(c['proposed_qty_change'], 'qty')} shares. "
                            "<b>Not executed</b>: you decide and place any order yourself at your broker.</div>", unsafe_allow_html=True)
            rt = c.get("modeled_round_trip") or {}
            if rt.get("fees") is not None:
                st.caption(f"Modeled fees for buying and later selling this size: {rt['fees']} EGP ({rt.get('orders', '?')} orders). "
                           f"{(ctx.body.get('cost_model') or {}).get('label', '')}")

    _forecast(ctx, c)
    left, right = st.columns(2, gap="large")
    with left:
        _risk(c)
    with right:
        st.subheader("When to look again")
        exits = c.get("exit_conditions") or []
        st.markdown("\n".join(f"- {e}" for e in exits) if exits else "No reevaluation conditions were stored.")

    st.subheader("News and sources")
    news = H.news_rows(c)
    if not news:
        st.caption("No news linked to this security in this report.")
    for n in news:
        with st.container(border=True):
            st.markdown(f"<div class='egx-ar' dir='auto'>{escape(n['fact'])}</div>", unsafe_allow_html=True)
            srcs = [f"[{escape(s)}]({s})" if H.link_or_text(s)[1] else f"`{s}`" for s in n["sources"]]
            ai = n["mechanism"] and not n["mechanism"].lower().startswith("ai interpretation unavailable")
            st.caption(f"Source: {', '.join(srcs) or 'not recorded'}. "
                       + (f"AI-written scenario (may be wrong): {escape(n['mechanism'])}." if ai else "Shown as published, without interpretation."))

    with st.expander("Technical details"):
        st.markdown("**Stored forecasts by horizon** (quantiles q05–q95; '—' means not supported)")
        UI.table(H.horizon_rows(c))
        st.markdown("**Raw reason, flags and identifiers**")
        st.json({"security_id": c["security_id"], "recommendation_id": c.get("recommendation_id"), "reason": c["reason"],
                 "coverage_flags": c.get("coverage_flags"), "modeled_round_trip": c.get("modeled_round_trip"),
                 "net_basis": c.get("net_basis")}, expanded=False)
