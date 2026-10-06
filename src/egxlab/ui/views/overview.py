"""Overview: the latest report at a glance (data status, portfolio, opportunities, news, things to check)."""
from __future__ import annotations

from html import escape

import streamlit as st

from egxlab.ui import components as UI
from egxlab.ui import helpers as H
from egxlab.ui import plain


def render(ctx: UI.Ctx) -> None:
    b = ctx.body
    UI.header("Overview", f"Daily report for <b>{ctx.report.as_of_session}</b> · issued {str(b['issued_at'])[:16].replace('T', ' ')}")
    sc = H.status_counts(b)

    # ---- data status
    st.subheader("Data status")
    UI.tiles([("Securities followed", f"{sc['universe']:,}", "Securities in this report."),
              ("Current price", f"{sc['fresh']:,}", "Securities whose latest price is from the expected trading session."),
              ("Old or missing price", f"{sc['stale'] + sc['no_price']:,}", "Stale prices plus securities with no usable price."),
              ("No recommendation", f"{sc['abstentions']:,}", "The system made no call because required information is missing.")])
    if sc["universe"] and sc["abstentions"] == sc["universe"]:
        st.warning("No recommendations in this report: every security is missing information the system needs. "
                   "**Data & system** explains what is missing.", icon=":material/block:")
    elif sc["abstentions"] or sc["stale"] or sc["no_price"]:
        st.info(f"{sc['abstentions']} of {sc['universe']} securities have no recommendation and {sc['stale'] + sc['no_price']} have an "
                "old or missing price. Their details explain why.", icon=":material/info:")
    else:
        st.success("Every followed security has a current price and a recommendation.", icon=":material/check_circle:")
    flags = [plain.report_flag_info(f) for f in b["coverage"].get("flags", [])]
    if flags:
        with st.expander("Report notes"):
            UI.points(flags)

    left, right = st.columns([3, 2], gap="large")
    # ---- opportunities
    with left:
        st.subheader("Opportunities")
        opps = H.opportunities(b)
        if not opps:
            UI.empty_state("No buy or sell suggestions", "Nothing in this report reached a buy, sell or reduce suggestion. "
                           "Securities without enough data get no recommendation instead of a guess.", ":material/search_off:")
        for c in opps[:6]:
            with st.container(border=True):
                top = st.columns([3, 2])
                top[0].markdown(f"**{c['ticker']}** · {c.get('name_en') or ''}")
                with top[1]:
                    UI.action_badge(c["action"])
                net = c.get("net_opportunity")
                if c["action"] != "BUY":
                    UI.points(plain.reason_points(c["reason"])[:1], show_category=False)
                elif net is not None:
                    st.caption(f"Middle forecast after modeled fees: **{H.fmt_num(net, 'pct')}** over {b['primary_horizon']} trading "
                               "sessions. A forecast, not a promise.")
                else:
                    st.caption("No after-fee estimate is stored (no trade size).")
                UI.details_button(c, key=f"ov_det_{c['security_id']}")
        if len(opps) > 6:
            st.caption(f"{len(opps) - 6} more on **Stock details** (filter by recommendation).")
        st.caption("Suggestions only. EGX Quant Lab never places orders; you decide and trade at your broker. "
                   f"{(b.get('cost_model') or {}).get('label', '')}")

    # ---- portfolio
    with right:
        st.subheader("Your portfolio")
        bk = b["book"]
        positions = bk.get("positions") or {}
        if not positions and not bk.get("equity"):
            UI.empty_state("No holdings or cash recorded yet", "Record trades and cash you already have on the **Portfolio** page; "
                           "they appear here after the next daily report.", ":material/account_balance_wallet:")
            st.button("Go to Portfolio", key="ov_to_portfolio", on_click=UI.goto, args=("Portfolio",))
        else:
            UI.tiles([("Total value (EGP)", UI.amount(bk.get("equity")), "Cash plus holdings, as recorded in this report."),
                      ("Available cash (EGP)", UI.amount(bk.get("available_cash")), "Settled cash you could use.")], per_row=2)
            UI.tiles([("Holdings value (EGP)", UI.amount(bk.get("holdings_value")), None),
                      ("Holdings", f"{len(positions)}", "Number of securities held.")], per_row=2)
            changes = H.proposal_changes(b.get("proposal"))
            if changes:
                st.markdown(f"<div class='egx-note order'>{len(changes)} suggested position changes are waiting on the "
                            "<b>Portfolio</b> page. They are not executed.</div>", unsafe_allow_html=True)

    # ---- news
    st.subheader("News about followed companies")
    news = H.news_items(b)
    if not news:
        st.caption("No news linked to followed companies in this report.")
    for n in news[:6]:
        with st.container(border=True):
            st.markdown(f"**{n['ticker']}** · {n['company']}")
            st.markdown(f"<div class='egx-ar' dir='auto'>{escape(n['fact'])}</div>", unsafe_allow_html=True)
            srcs = []
            for s in n["sources"]:
                label, is_link = H.link_or_text(s)
                srcs.append(f"[{escape(label)}]({label})" if is_link else f"`{label}`")
            ai = n["mechanism"] and not n["mechanism"].lower().startswith("ai interpretation unavailable")
            st.caption(f"Source: {', '.join(srcs) or 'not recorded'}. "
                       + (f"AI-written scenario (may be wrong): {escape(n['mechanism'])}." if ai else
                          "Shown as published; the system does not judge whether this is good or bad news."))

    # ---- holdings that need a manual check
    attention = [c for c in b["cards"] if c.get("held_shares") and (c["action"] == "ABSTAIN" or c.get("stale"))]
    if attention:
        st.subheader("Check these holdings")
        for c in attention:
            with st.container(border=True):
                cols = st.columns([4, 1])
                with cols[0]:
                    st.markdown(f"**{c['ticker']}** · {c.get('name_en') or ''}: you hold {H.fmt_num(c['held_shares'], 'qty')} shares")
                    UI.points(plain.reason_points(c["reason"], c.get("coverage_flags"))[:3], show_category=False)
                with cols[1]:
                    UI.details_button(c, key=f"ov_att_{c['security_id']}")

    with st.expander("About this report"):
        if b.get("narrative"):
            st.write(b["narrative"]["text"])
        prof = b.get("profile") or {}
        st.caption(f"Risk profile: {prof.get('label', prof.get('id', H.DASH))} (version {prof.get('version', H.DASH)}). "
                   f"Strategy: {b.get('strategy') or 'none approved (baseline forecasts only)'}. "
                   f"{(b.get('cost_model') or {}).get('label', '')}")
