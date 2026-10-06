"""EGX Quant Lab local dashboard (single user, 127.0.0.1).

Start:  uv run egxlab dashboard      (or: streamlit run src/egxlab/ui/app.py -- --mode demo [--home DIR])

Pages: Overview, Stock details, Portfolio, Research, Data & system (``egxlab.ui.views``). Viewing uses a read-only store
handle. Writes (recording trades and cash you already made at your broker, research approval) open a writer only for the
action (``egxlab.ui.actions``) and are idempotent per form submission. Report numbers are shown exactly as stored in the
DailyReport body; only the close-price history is read from bars. Nothing here places an order.
"""
from __future__ import annotations

import logging
import os
import sys
import traceback
from pathlib import Path

import streamlit as st

from egxlab.config import load_settings
from egxlab.db.store import Store
from egxlab.ui import components as UI
from egxlab.ui import helpers as H
from egxlab.ui.theme import CSS, palette
from egxlab.ui.views import overview, portfolio, research, stock, system

st.set_page_config(page_title="EGX Quant Lab", page_icon=":material/monitoring:", layout="wide")

PAGES = UI.PAGES
VIEWS = {"Overview": overview.render, "Stock details": stock.render, "Portfolio": portfolio.render, "Research": research.render,
         "Data & system": system.render}
ICONS = {"Overview": ":material/dashboard:", "Stock details": ":material/query_stats:", "Portfolio": ":material/account_balance_wallet:",
         "Research": ":material/science:", "Data & system": ":material/dns:"}
NEEDS_REPORT = {"Overview", "Stock details", "Portfolio"}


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


def _theme_type() -> str | None:
    try:
        return st.context.theme.type
    except Exception:  # noqa: BLE001  (older runtimes / test harness)
        return None


def _from_url() -> None:
    """Deep links: ?page=<slug>&stock=<security_id> set the starting page once per session."""
    if "nav" in st.session_state:
        return
    slug = st.query_params.get("page")
    by_slug = {v: k for k, v in UI.SLUGS.items()}
    if slug in by_slug:
        st.session_state["nav"] = by_slug[slug]
    if st.query_params.get("stock"):
        st.session_state["stock_sec"] = st.query_params.get("stock")


def _sidebar(cfg, reports):
    with st.sidebar:
        st.markdown("### EGX Quant Lab")
        st.badge("Demo data" if cfg.mode == "demo" else "Real mode", icon=":material/science:" if cfg.mode == "demo" else ":material/verified:",
                 color="orange" if cfg.mode == "demo" else "blue")
        page = st.radio("Go to", PAGES, key="nav", format_func=lambda p: f"{ICONS[p]} {p}")
        chosen = None
        if reports:
            profiles = sorted({(r.body.get("profile") or {}).get("label", "") for r in reports})
            pool = reports
            if len(profiles) > 1:
                pick = st.selectbox("Risk profile of the report", profiles, key="report_profile")
                pool = [r for r in reports if (r.body.get("profile") or {}).get("label", "") == pick]
            labels = {r.report_id: f"{r.as_of_session}" + ("  (latest)" if r is pool[0] else f"  issued {str(r.issued_at)[:16]}") for r in pool}
            if st.session_state.get("report_pick") not in labels:
                st.session_state["report_pick"] = pool[0].report_id
            rid = st.selectbox("Report date", list(labels), key="report_pick", format_func=labels.get,
                               help="Every page shows the selected daily report. The newest is selected by default.")
            chosen = next(r for r in pool if r.report_id == rid)
            st.session_state["_is_latest"] = chosen is pool[0]
        st.caption(f"Account: {cfg.account_id}  \nSuggestions only. You place every order yourself.")
    return page, chosen


def main() -> None:
    cfg = _settings()
    st.markdown(CSS, unsafe_allow_html=True)
    if not cfg.db_path.exists():
        UI.banner(cfg.mode, None)
        st.title("EGX Quant Lab")
        st.error(f"No database at {cfg.db_path}. Build the demo with `egxlab --mode demo demo --replay 40`, or run the daily job.",
                 icon=":material/database_off:")
        return
    store = Store.open_readonly(cfg.db_path)
    try:
        from egxlab.pipeline import origins_for

        reports = H.list_reports(store)
        _from_url()
        page, report = _sidebar(cfg, reports)
        UI.banner(cfg.mode, (report.body.get("clock") if report else None))
        if report is not None and not st.session_state.get("_is_latest", True):
            st.warning(f"You are viewing an older report ({report.as_of_session}). Its suggestions may be out of date; the newest "
                       "report is first in the Report date list.", icon=":material/history:")
        st.query_params["page"] = UI.SLUGS[page]
        if page == "Stock details" and st.session_state.get("stock_sec"):
            st.query_params["stock"] = st.session_state["stock_sec"]
        elif "stock" in st.query_params:
            del st.query_params["stock"]
        ctx = UI.Ctx(store=store, cfg=cfg, origins=origins_for(cfg.mode), reports=reports, report=report, pal=palette(_theme_type()))
        if page in NEEDS_REPORT and report is None:
            UI.header(page)
            UI.empty_state("No daily report yet", "Run `egxlab daily` (or `egxlab --mode demo demo --replay 40` for demo data). "
                           "This page fills in once a report is stored.", ":material/hourglass_empty:")
            return
        try:
            VIEWS[page](ctx)
        except Exception as e:  # noqa: BLE001  (an error on one page must not take the dashboard down)
            logging.getLogger("egxlab.ui").exception("dashboard page %s failed", page)
            st.error(f"This page could not be shown: {type(e).__name__}: {e}. Other pages still work. If you were recording "
                     "something, check the Portfolio history before trying again.", icon=":material/error:")
            with st.expander("Technical details"):
                st.code(traceback.format_exc())
    finally:
        store.close()


main()
