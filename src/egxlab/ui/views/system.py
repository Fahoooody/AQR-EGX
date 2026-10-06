"""Data & system: how fresh the data is, what is missing or blocked and why, and whether the system is working. Technical
tables sit behind expanders."""
from __future__ import annotations

from datetime import date

import streamlit as st

from egxlab.ui import components as UI
from egxlab.ui import helpers as H
from egxlab.ui import plain


def _freshness(ctx: UI.Ctx) -> None:
    from egxlab.ingest.coverage import coverage_report
    from egxlab.marketdata import sessions as market_sessions

    st.subheader("Price freshness by security")
    origins = sorted(ctx.origins, key=lambda o: o.value)
    cal = market_sessions(ctx.store, origins=origins)
    if not cal:
        UI.empty_state("No price history stored", "No approved price bars are stored for this mode yet, so freshness cannot be measured "
                       "per security.", ":material/timeline:")
        return
    opts = {"Last 20 sessions": 20, "Last 60 sessions": 60, "Last 120 sessions": 120, "All": None}
    n = opts[st.segmented_control("Window", list(opts), default="Last 60 sessions", key="cov_window") or "Last 60 sessions"]
    start = H.window_start(cal, n)
    with st.spinner("Checking price coverage…"):
        covs = coverage_report(ctx.store, start, cal[-1], origins=origins)
    rows = H.coverage_rows(covs, H.security_origins(ctx.store), cal[-1])
    only = st.checkbox("Only show problems", key="cov_only")
    view = [{"Ticker": r["Ticker"], "Status": "Stale" if r["Stale"] == "STALE" else "Current", "Last price date": r["Last bar"] or H.DASH,
             "Coverage %": r["Coverage %"], "Missing sessions": r["Missing"], "Data origin": r["Origin"]}
            for r in rows if not only or r["Stale"] == "STALE" or r["Missing"]]
    st.caption(f"From {start} to {cal[-1]}; the latest session is the newest date with any stored price.")
    UI.table(view, column_config={"Coverage %": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%.0f%%")})
    with st.expander("Technical coverage table"):
        UI.table(rows)


def render(ctx: UI.Ctx) -> None:
    from egxlab.ledger.writer import verify_chain

    b = ctx.body
    UI.header("Data & system", "How fresh the data is, what is missing or blocked, and whether the system is working.")
    if b:
        sc = H.status_counts(b)
        UI.tiles([("Current price", f"{sc['fresh']:,}", None), ("Stale price", f"{sc['stale']:,}", None),
                  ("No price", f"{sc['no_price']:,}", None), ("No recommendation", f"{sc['abstentions']:,}", None)])

        blockers = H.blocker_summary(b, plain.split_blockers)
        if blockers:
            st.subheader("Why recommendations are blocked, and other data notes")
            st.caption("Each line is one reason, with how many securities it affects. A security can have several reasons. "
                       "Recommendations return only when every required check passes.")
            rows = [{"Reason": plain.explain_item(tok)["text"], "Area": plain.explain_item(tok)["category"], "Securities": n}
                    for tok, n in blockers]
            UI.table(rows, column_config={"Securities": st.column_config.NumberColumn(format="%d")}, height=min(460, 38 + 35 * len(rows)))
            with st.expander("Raw reason codes"):
                UI.table([{"Code": tok, "Securities": n} for tok, n in blockers])
        notes = [plain.report_flag_info(f) for f in b["coverage"].get("flags", [])]
        if notes:
            st.subheader("Report notes")
            UI.points(notes)

    _freshness(ctx)

    st.subheader("Data sources")
    srcs = H.source_rows()
    usable = [s for s in srcs if s["Usable"] == "yes"]
    st.caption(f"{len(usable)} of {len(srcs)} sources may feed real evidence. The others are blocked or disabled until they are "
               "verified and permitted.")
    for s in srcs:
        tone = "good" if s["Usable"] == "yes" else ("warning" if s["Status"] in ("CANDIDATE", "UNVERIFIED") else "critical")
        label = {"good": "Usable", "warning": "Not yet verified", "critical": "Blocked"}[tone]
        st.markdown(f"{UI.pill(label, tone)} &nbsp; **{s['Source']}** · {s['Kind']}  \n<span class='egx-kv'>{s['Reason']}</span>",
                    unsafe_allow_html=True)
    with st.expander("Source details"):
        UI.table(srcs)

    st.subheader("Held-back records")
    q = H.quarantine_rows(ctx.store)
    if q:
        st.warning(f"{len(q)} records were held back by quality checks and are not used.", icon=":material/report:")
        with st.expander("Show held-back records"):
            UI.table(q)
    else:
        st.success("No records are waiting in quarantine.", icon=":material/check_circle:")

    st.subheader("System health")
    ok, bad = verify_chain(ctx.store)
    runs = H.run_rows(ctx.store)
    last = runs[0] if runs else None
    backups = H.backup_rows(ctx.cfg.backups_dir)
    age = H.latest_backup_age_days(backups, date.today())
    UI.tiles([("Last daily run", (last["Status"].capitalize() if last else "Never"), (f"Started {last['Started']}" if last else None)),
              ("Records integrity", "OK" if ok else f"Broken at {bad}", "The append-only, hash-chained ledger was re-checked now."),
              ("Latest backup", (f"{age} days ago" if age is not None else "None found"), str(ctx.cfg.backups_dir)),
              ("AI assistance", (b.get("coverage", {}).get("ai_status", H.DASH).split(" (")[0].capitalize() if b else H.DASH), None)])
    if not ok:
        st.error(f"The ledger hash chain is broken at sequence {bad}. Restore from a backup before recording anything else.",
                 icon=":material/gpp_bad:")
    if age is None:
        st.warning("No backup was found. Run `egxlab backup` to make one.", icon=":material/backup:")
    with st.expander("Run history"):
        UI.table(runs)
    with st.expander("AI usage"):
        UI.table(H.usage_rows(ctx.store))
    with st.expander("Backups"):
        UI.table(backups)
    if b:
        with st.expander("Report integrity"):
            st.json({"report_id": ctx.report.report_id, "numeric_hash": ctx.report.numeric_hash, "inputs": b.get("inputs"),
                     "ai_usage": b.get("ai_usage")}, expanded=False)
