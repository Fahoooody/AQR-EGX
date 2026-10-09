"""Research: the strategy in use, research findings (recorded experiments), strategies being tested, their test runs, and the
checks each result must pass, explained."""
from __future__ import annotations

import html
import re
from typing import Any

import streamlit as st

from egxlab import contracts as C
from egxlab.ui import actions
from egxlab.ui import components as UI
from egxlab.ui import helpers as H
from egxlab.ui import plain

NOT_AVAILABLE = "Not available"
RAN = ("PASSED_CHECKS", "FAILED_CHECKS", "TECHNICAL_ERROR")      # outcomes that mean the software tests actually ran
PCT_KEYS = ("net_mean", "net_mean_ci_low", "net_mean_ci_high", "net_mean_2x_cost", "max_drawdown")   # stored as fractions
METRIC_ORDER = ("net_mean", "net_mean_ci_low", "net_mean_ci_high", "net_mean_2x_cost", "oos_sessions", "dsr", "n_trials_search",
                "max_drawdown")
METRIC_LABELS = {"n_trials_search": "Trials counted by the deflated Sharpe test"}
CHECK_WORDS = {"deflated_sharpe_prob": "Deflated Sharpe test", "net_mean_ci_low": "Interval of the after-fee mean above zero",
               "net_mean_2x_cost": "Still positive at doubled fees", "oos_sessions": "Enough out-of-sample sessions",
               "max_drawdown": "Largest fall within limit"}
KIND_WORDS = {"new": "New experiment", "variant": "Variant of an earlier experiment",
              "replication": "Replication of an earlier experiment",
              "retry": "Retry of an earlier attempt that did not finish"}
BUDGET_HELP = {"proposals": "Experiment ideas the researcher has put forward, out of the most this campaign allows.",
               "trial attempts": "Individual test runs counted so far, failures included, out of the most allowed.",
               "model calls": "Requests sent to the AI researcher and reviewer, out of the most allowed. Each is "
                              "counted before it is sent, so failed or unanswered requests count too.",
               "runtime (s)": "Seconds of running time recorded, out of the most allowed."}
MAX_PROBLEMS_SHOWN = 10


def _num(v: Any) -> str:
    if v is None:
        return H.DASH
    try:
        x = float(v)
    except (TypeError, ValueError):
        return str(v)
    return f"{x:,.0f}" if x.is_integer() and abs(x) >= 1 else f"{x:,.4g}"


# ------------------------------------------------------------------ research findings
def _md(text: Any) -> str:
    """Model-written text is shown as plain text: escape markdown so it cannot turn into links, images or maths."""
    return re.sub(r"([\\`*_~\[\]!$#>])", r"\\\1", str(text))


def _pill(text: str, tone: str) -> None:
    st.markdown(UI.pill(html.escape(text), tone), unsafe_allow_html=True)


def _bullets(items: Any) -> None:
    lines = [f"- {_md(x)}" for x in items or [] if str(x).strip()]
    if lines:
        st.markdown("\n".join(lines))


def _sig(x: float) -> str:
    s = f"{x:.4g}"
    return s if "e" not in s else f"{x:.6f}".rstrip("0").rstrip(".")


def _metric_text(key: str, v: Any) -> str:
    """A measured number as shown to the owner. A missing number is never filled in."""
    try:
        x = float(v)
    except (TypeError, ValueError):
        return NOT_AVAILABLE
    if x != x:
        return NOT_AVAILABLE
    return f"{_sig(x * 100)}%" if key in PCT_KEYS else _num(x)


def _outcome_tone(code: str) -> str:
    if code == "PASSED_CHECKS":
        return "good"
    if code == "FAILED_CHECKS":
        return "critical"
    if code == "TECHNICAL_ERROR":
        return "serious"
    if code.startswith("BLOCKED_") or code in ("DUPLICATE", "NOT_RUN_BUDGET", "REJECTED_INVALID"):
        return "warning"
    return "neutral"


def _final_test(fin: dict[str, Any]) -> None:
    if fin.get("status") == "UNTOUCHED":
        _pill("Final test period still unseen", "good")
    else:
        _pill("Confirmation must be prospective", "warning")
    if fin.get("confirmation"):
        st.caption(f"How a result would be confirmed: {_md(fin['confirmation'])}.")
    if fin.get("reasons"):
        with st.expander("Why"):
            _bullets(fin["reasons"])


def _runs(runs: list[dict[str, Any]]) -> None:
    with st.expander(f"Runs so far ({len(runs)})"):
        UI.table([{"Started": str(r.get("started"))[:16], "Iterations requested": r.get("iterations"),
                   "Researcher": r.get("researcher"), "Critic": r.get("critic"),
                   "How it ended": r.get("reason_text") or "Not recorded as finished (still running, or interrupted)"}
                  for r in reversed(runs)])


def _campaign(s: dict[str, Any]) -> None:
    with st.container(border=True):
        st.markdown(f"**{_md(s['title'])}**")
        if s["demo"]:
            _pill("Demo data: not evidence", "warning")
        else:
            _pill("Real data", "neutral")
        st.caption(_md(s["objective"]))
        st.markdown("**Final test period**")
        _final_test(s["final"])
        UI.tiles([(name.capitalize(), f"{_num(used)} of {_num(mx)}", BUDGET_HELP.get(name))
                  for name, (used, mx) in s["budgets"].items()])
        st.markdown(f"**Latest stop reason:** {_md(s['last_stop'])}")
        if s.get("pending_call"):
            pc = s["pending_call"]
            st.warning(f"An AI request from experiment {pc['iteration']} ({_md(pc['role'])}) was sent, but its result "
                       f"was never recorded. It may have been processed and billed, so it is not sent again "
                       f"automatically. To continue, a person must choose to retry it once (it counts against the "
                       f"budget) or abandon it: `{pc['command']}`", icon=":material/pause_circle:")
        st.caption(f"Each run does at most {s['iterations_per_run']} experiments.")
        if s.get("selected_base") is not None:
            st.caption(f"New proposals build on experiment {s['selected_base']} (a starting point chosen by a person).")
        if s["runs"]:
            _runs(s["runs"])


def _informed_by(e: dict[str, Any], campaign_id: str) -> list[str]:
    lines = []
    for ref in e["informed_by"]:
        if str(ref["id"]).startswith("mem:"):
            if ref["iteration"] is None:
                lines.append("An earlier experiment (its record could not be found)")
                continue
            where = "" if ref["campaign_id"] in (None, campaign_id) else " (another campaign)"
            lines.append(f"Experiment {ref['iteration']}: {ref['title']}{where}")
        else:
            lines.append(f"Source: {ref['title']}" if ref["title"] != ref["id"] else "A source that is no longer listed")
    if e["builds_on"] is not None:
        lines.append(f"Builds on experiment {e['builds_on']}")
    return lines


def _metrics_table(metrics: dict[str, Any]) -> None:
    keys = list(METRIC_ORDER) + [k for k in metrics if k not in METRIC_ORDER]
    # a markdown table wraps on a phone, where a data grid would clip the result column
    rows = [f"| {METRIC_LABELS.get(k) or plain.metric_label(k)} | {_metric_text(k, metrics.get(k))} |" for k in keys]
    st.markdown("\n".join(["| Measure | Result |", "|---|---:|", *rows]))


def _measured(e: dict[str, Any]) -> None:
    st.markdown("**What was measured**")
    st.caption("Software measurements on past, reused validation data. They describe what happened, not what will happen.")
    _bullets(e["measured"])
    if e["metrics"]:
        _metrics_table(e["metrics"])
    else:
        st.caption("No numeric results were produced for this run.")
    if e["failed_checks"]:
        st.markdown("**Checks not met**")
        _bullets([CHECK_WORDS.get(c) or plain.gate_info(c)["title"] for c in e["failed_checks"]])
    if e["technical_failures"]:
        st.markdown("**Technical problems**")
        _bullets(e["technical_failures"])
    if e["limitations"]:
        st.markdown("**Limits of the data**")
        _bullets(e["limitations"])


def _hypotheses(h: dict[str, Any]) -> None:
    parts = [("Concerns raised by the reviewer", h["concerns"]), ("Possible explanations (untested)", h["untested_explanations"]),
             ("Tests that could check them", h["next_tests"])]
    if h["would_contradict"]:
        parts.append(("What would count against the idea", [h["would_contradict"]]))
    if not any(items for _, items in parts):
        return
    st.markdown("**Still a hypothesis**")
    st.info("These are ideas to test, not findings. None of them has been tested yet.", icon=":material/help:")
    for label, items in parts:
        if items:
            st.markdown(f"_{label}_")
            _bullets(items)
    st.caption(f"Written by: {_md(h['author'])}. Not a measurement.")


def _experiment(e: dict[str, Any], campaign_id: str) -> None:
    tone = _outcome_tone(e["outcome"])
    with st.container(border=True):
        st.markdown(f"**{e['iteration']}. {_md(e['title'])}**")
        _pill(e["outcome_text"], tone)
        if e["kind"] in KIND_WORDS:
            st.caption(KIND_WORDS[e["kind"]])
        why = [("Why it was tried", e["why"]), ("How it differs from earlier tests", e["differs_from"]),
               ("Why it was worth the cost", e["worth_cost"])]
        if any(text for _, text in why):
            st.markdown("**What was tested and why**")
            for label, text in why:
                if text:
                    st.markdown(f"_{label}:_ {_md(text)}")
        st.markdown("**Informed by**")
        informed = _informed_by(e, campaign_id)
        if informed:
            _bullets(informed)
        else:
            st.caption("No earlier experiment or source was cited.")
        if e["outcome"] in RAN:
            _measured(e)
        else:
            st.markdown("**Why it was not run**")
            _bullets(e["measured"])
            if e["proposal_notes"]:
                st.markdown("**Notes from the software checks**")
                _bullets(e["proposal_notes"])
        _hypotheses(e["hypotheses"])
        with st.expander("Exact supporting records"):
            st.caption("For checking and auditing. You do not need these identifiers to read the findings.")
            extra = {k: e[k] for k in ("variant_of", "replication_of", "duplicate_of") if e[k]}
            st.json({**e["records"], **extra})


def _integrity(summaries: list[dict[str, Any]]) -> None:
    problems = list(dict.fromkeys(p for s in summaries for p in s["memory_problems"]))
    if not problems:
        return
    shown = problems[:MAX_PROBLEMS_SHOWN]
    more = f"\n- ...and {len(problems) - len(shown)} more" if len(problems) > len(shown) else ""
    st.error("The research memory failed its integrity check, so these records may have been changed or damaged. Do not rely on "
             "them until this is looked into.\n\n" + "\n".join(f"- {_md(p)}" for p in shown) + more,
             icon=":material/gpp_bad:")


def _findings(ctx: UI.Ctx) -> None:
    from egxlab.research import findings

    st.subheader("Research findings")
    st.caption("These are records of experiments, not established trading knowledge. An explanation stays a hypothesis until a "
               "separate test supports it.")
    try:
        summaries = findings.all_summaries(ctx.store)
    except Exception as e:  # noqa: BLE001  (a damaged research record must not hide the rest of the page)
        st.error(f"The research findings could not be read: {type(e).__name__}: {e}. The rest of this page still works.",
                 icon=":material/error:")
        return
    if not summaries:
        how = ("Start one with `egxlab explore demo`." if ctx.demo else
               "Create one with `egxlab explore create`, then run it with `egxlab explore run --campaign <id>`.")
        UI.empty_state("No research campaigns yet", f"A campaign is a bounded set of recorded experiments. {how}", ":material/biotech:")
        return
    _integrity(summaries)
    pick = summaries[0]
    if len(summaries) > 1:
        labels = {s["campaign_id"]: f"{s['title']} ({'demo data' if s['demo'] else 'real data'}, started {str(s['created_at'])[:10]})"
                  for s in summaries}
        if st.session_state.get("findings_campaign") not in labels:
            st.session_state["findings_campaign"] = summaries[0]["campaign_id"]
        cid = st.selectbox("Campaign", list(labels), key="findings_campaign", format_func=labels.get)
        pick = next(s for s in summaries if s["campaign_id"] == cid)
    _campaign(pick)
    st.markdown(f"**Experiments ({len(pick['experiments'])})**")
    if not pick["experiments"]:
        st.caption("No experiment has been recorded for this campaign yet.")
    for e in sorted(pick["experiments"], key=lambda x: x["iteration"]):
        _experiment(e, pick["campaign_id"])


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
    UI.header("Research", "Recorded experiments, strategies being tested, how they did, and whether they passed the checks.")
    strat = b.get("strategy") if b else None
    if strat:
        demo = " It runs on demo data and is not validated." if b.get("strategy_origin") in ("DEMO", "FIXTURE") else ""
        st.info(f"The daily suggestions in this report come from the strategy **{strat}**.{demo}", icon=":material/route:")
    else:
        st.info("No strategy is approved, so the report shows only simple baseline forecasts and makes no buy or sell selection.",
                icon=":material/route:")

    _findings(ctx)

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
    if act is not None:
        from egxlab.research import strategy_binding as SB
        sup = SB.daily_lane_support(act.strategy_spec or {})
        if not sup["supported"] and (act.strategy_spec or {}).get("spec_version") == SB.SPEC_VERSION:
            st.caption("The daily lane does not run it: it cannot run this strategy exactly as evaluated ("
                       + "; ".join(d.split(":", 1)[0] for d in sup["differences"]) + ").")
        pkt = ctx.store.get(registry.PromotionPacket, act.packet_id)
        if pkt is not None and any(p.startswith("SEARCH_STALE") for p in SB.verify_for_approval(ctx.store, pkt)):
            st.caption("Its evidence is out of date: later trials in its family were recorded after it was selected, so the "
                       "daily lane refuses it until the strategy is evaluated and approved again.")
