"""Research: the strategy in use, strategies being tested, their test runs, and the checks each result must pass, explained."""
from __future__ import annotations

from typing import Any

import streamlit as st

from egxlab import contracts as C
from egxlab.ui import actions
from egxlab.ui import components as UI
from egxlab.ui import helpers as H
from egxlab.ui import plain


def _num(v: Any) -> str:
    if v is None:
        return H.DASH
    try:
        x = float(v)
    except (TypeError, ValueError):
        return str(v)
    return f"{x:,.0f}" if x.is_integer() and abs(x) >= 1 else f"{x:,.4g}"


def _packet(ctx: UI.Ctx, p: Any) -> None:
    n_fail = sum(1 for g in p.gates if not g.passed)
    verdict = "Passed every check" if p.all_passed else f"Did not pass: {n_fail} of {len(p.gates)} checks failed"
    with st.container(border=True):
        st.markdown(f"**{p.strategy_version}**")
        st.markdown(UI.pill(verdict, "good" if p.all_passed else "critical"), unsafe_allow_html=True)
        if p.origin in (C.Origin.DEMO, C.Origin.FIXTURE):
            st.caption("Built on demo data: a demonstration of the process, not evidence about real markets.")
        st.markdown("**Checks a strategy must pass before it can be used**")
        for g in p.gates:
            info = plain.gate_info(g.name)
            icon = ":material/check_circle:" if g.passed else ":material/cancel:"
            st.markdown(f"{icon} **{info['title']}**: {'passed' if g.passed else 'failed'} "
                        f"(result {_num(g.value)}, required {_num(g.threshold)})")
            if info["explain"]:
                st.caption(info["explain"])
        st.caption(f"{p.n_trials_family} variants were tried in this family. Counting every try (failures included) is what keeps "
                   "a lucky result from looking better than it is.")
        with st.expander("Compare the test runs"):
            rows = []
            for t in p.trials:
                m = t.get("metrics") or {}
                row = {"Run": t.get("trial_number"), "Outcome": str(t.get("status", "")).capitalize(),
                       "Used final test data": "Yes" if t.get("used_holdout") else "No"}
                for k in ("net_mean", "sharpe_ann", "max_drawdown", "oos_sessions", "dsr", "net_mean_ci_low", "net_mean_2x_cost"):
                    if k in m:
                        row[plain.metric_label(k)] = _num(m[k])
                if t.get("error"):
                    row["Problem"] = t["error"]
                rows.append(row)
            UI.table(rows)
        if p.judge_notes:
            with st.expander("Independent reviewer notes"):
                UI.table(p.judge_notes)
        existing = [a for a in H.approval_rows(ctx.store) if a["Packet"] == p.packet_id and not a["Retired"]]
        if existing:
            st.success(f"Approved by {existing[0]['Approved by']} on {existing[0]['At'][:10]}. It drives the suggestions from the next "
                       "daily report.", icon=":material/verified:")
            return
        with st.expander("Approve this strategy (owner decision)"):
            st.caption("Approval lets the strategy drive the daily suggestions from the next daily report. The system refuses it "
                       "when any check failed.")
            with st.form(f"approve_{p.packet_id}"):
                who = st.text_input("Owner name", key=f"who_{p.packet_id}")
                stmt = st.text_area("Explicit approval statement (at least 10 characters)", key=f"stmt_{p.packet_id}")
                ok_box = st.checkbox("I explicitly approve this strategy for the daily suggestions", key=f"ok_{p.packet_id}")
                if st.form_submit_button("Approve"):
                    ok, msg = actions.submit_approval(ctx.cfg.db_path, packet_id=p.packet_id, approved_by=who, statement=stmt,
                                                      confirmed=ok_box)
                    (st.success if ok else st.error)(msg)


def render(ctx: UI.Ctx) -> None:
    from egxlab.research import registry

    b = ctx.body
    UI.header("Research", "Strategies being tested, how they did, and whether they passed the checks.")
    strat = b.get("strategy") if b else None
    if strat:
        demo = " It runs on demo data and is not validated." if b.get("strategy_origin") in ("DEMO", "FIXTURE") else ""
        st.info(f"The daily suggestions in this report come from the strategy **{strat}**.{demo}", icon=":material/route:")
    else:
        st.info("No strategy is approved, so the report shows only simple baseline forecasts and makes no buy or sell selection.",
                icon=":material/route:")

    st.subheader("Strategies being tested")
    queue = registry.queue(ctx.store)
    if not queue:
        UI.empty_state("No strategy ideas registered", "Add one with `egxlab research add --file <hypothesis.json>` and test it with "
                       "`egxlab research run`.", ":material/science:")
    for h, status in queue:
        trials = registry.family_trials(ctx.store, h.family)
        failed = sum(1 for t in trials if t.status.value in ("FAILED", "ERROR", "ABANDONED"))
        with st.container(border=True):
            st.markdown(f"**{h.title}**")
            st.markdown(UI.pill((status.value if status else h.status.value).replace("_", " ").capitalize(), "neutral"), unsafe_allow_html=True)
            st.caption(f"{len(trials)} test runs so far ({failed} failed or stopped) · looks {h.horizon_sessions} trading sessions ahead · "
                       f"budget {h.trial_budget} runs")
            with st.expander("What it tests"):
                st.markdown(f"**Idea:** {h.rationale}")
                st.markdown(f"**Would be wrong if:** {h.failure_conditions}")

    st.subheader("Results")
    packets = ctx.store.query(registry.PromotionPacket)
    if not packets:
        UI.empty_state("No finished results yet", "A result appears here after a strategy's test runs are complete.", ":material/fact_check:")
    for p in packets:
        _packet(ctx, p)

    st.subheader("Approvals")
    rows = H.approval_rows(ctx.store)
    if not rows:
        st.caption("No strategy has been approved.")
    else:
        UI.table([{"Strategy": r["Strategy"], "Approved by": r["Approved by"], "When": r["At"], "Data": r["Origin"],
                   "Retired": r["Retired"] or "No", "Statement": r["Statement"]} for r in rows])
    act = registry.active_approval(ctx.store, origins=set(ctx.origins))
    st.caption(f"Approval in force for this mode: {act.strategy_version if act else 'none (baseline forecasts only)'}.")
