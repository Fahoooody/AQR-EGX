"""Read-only Telda-style Streamlit terminal for AER (Egyptian Equities Research)."""
from __future__ import annotations

from datetime import datetime, timezone
import html
import json
import os
from pathlib import Path
import subprocess
import sys
from urllib.parse import quote
from zoneinfo import ZoneInfo

import duckdb
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "data" / "aer.duckdb"
HOLDINGS_PATH = ROOT / "config" / "holdings.json"
CAIRO_TZ = ZoneInfo("Africa/Cairo")


def _load_env_defaults() -> None:
    env_file = ROOT / ".env"
    if not env_file.is_file():
        return
    for raw in env_file.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'")
        if k and v and k not in os.environ:
            os.environ[k] = v


def build_ticker_uri(ticker: str, *, vault: str | None = None, scheme: str | None = None) -> str:
    """Construct deep-link URI (Obsidian default, Logseq optional) for a canonical EGX ticker."""
    vault_name = (vault or os.environ.get("AER_VAULT_NAME") or "AER").strip() or "AER"
    uri_scheme = (scheme or os.environ.get("AER_URI_SCHEME") or "obsidian").strip().lower()
    clean_ticker = ticker.strip().upper()
    if uri_scheme == "logseq":
        return f"logseq://graph/{quote(vault_name)}?page={quote(f'tickers/{clean_ticker}')}"
    return f"obsidian://open?vault={quote(vault_name)}&file={quote(f'tickers/{clean_ticker}', safe='/')}"


@st.cache_data(ttl=30)
def load_holdings(path_str: str = str(HOLDINGS_PATH)) -> dict[str, list[str]]:
    path = Path(path_str)
    if not path.is_file():
        return {"portfolio": [], "watchlist": []}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {
        "portfolio": [str(t).strip().upper() for t in data.get("portfolio", []) if str(t).strip()],
        "watchlist": [str(t).strip().upper() for t in data.get("watchlist", []) if str(t).strip()],
    }


@st.cache_data(ttl=30)
def load_quotes(db_path_str: str = str(DB_PATH)) -> pd.DataFrame:
    db_path = Path(db_path_str)
    if not db_path.is_file():
        return pd.DataFrame()
    with duckdb.connect(str(db_path), read_only=True) as con:
        return con.execute(
            """
            SELECT ticker, name, sector, close, change_pct, volume, market_cap, pe_ttm, div_yield, updated_at
            FROM quotes
            ORDER BY market_cap DESC NULLS LAST, ticker ASC
            """
        ).fetchdf()


@st.cache_data(ttl=30)
def load_events(db_path_str: str = str(DB_PATH)) -> pd.DataFrame:
    db_path = Path(db_path_str)
    if not db_path.is_file():
        return pd.DataFrame()
    with duckdb.connect(str(db_path), read_only=True) as con:
        return con.execute(
            """
            SELECT event_id, ticker, company_name, event_type, event_date,
                   CAST(amount_egp AS VARCHAR) AS amount_egp_str, notes
            FROM events
            ORDER BY event_date ASC NULLS LAST, ticker ASC
            """
        ).fetchdf()


@st.cache_data(ttl=30)
def load_news(db_path_str: str = str(DB_PATH)) -> pd.DataFrame:
    db_path = Path(db_path_str)
    if not db_path.is_file():
        return pd.DataFrame()
    with duckdb.connect(str(db_path), read_only=True) as con:
        return con.execute(
            """
            SELECT article_hash, published_at, source, ticker, headline, sentiment, is_material, takeaway, url
            FROM news
            ORDER BY published_at DESC NULLS LAST, is_material DESC
            LIMIT 100
            """
        ).fetchdf()


def filter_by_segment(df: pd.DataFrame, segment: str, holdings: dict[str, list[str]]) -> pd.DataFrame:
    if df.empty or segment == "All":
        return df
    wanted = set(holdings.get(segment.lower(), []))
    if not wanted or "ticker" not in df.columns:
        return df.iloc[0:0]
    return df[df["ticker"].fillna("").astype(str).str.upper().isin(wanted)].copy()


def _format_countdown(ev_date: object, today_cairo: object) -> tuple[str, str]:
    if ev_date is None:
        return "TBD", "pill-neut"
    d = pd.Timestamp(ev_date).date()
    delta = (d - today_cairo).days
    if delta == 0:
        return "Today", "pill-mat"
    if delta > 0:
        return f"In {delta}d", "pill-dist"
    return f"{abs(delta)}d ago", "pill-neut"


def _run_sync_subprocess() -> tuple[bool, str]:
    """Run the single-writer sync orchestrator cleanly in a separate process."""
    proc = subprocess.run(
        [sys.executable, "-m", "pipeline.sync"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=180,
    )
    if proc.returncode == 0:
        lines = [ln.strip() for ln in (proc.stdout or "").splitlines() if ln.strip()]
        return True, lines[-1] if lines else "AER sync completed."
    err = (proc.stderr or proc.stdout or f"Exit code {proc.returncode}").strip()
    return False, err[-400:]


def _inject_telda_styles() -> None:
    st.markdown(
        """
        <style>
        .stApp {
            background-color: #0B0D12;
            color: #F3F4F6;
        }
        .block-container {
            padding-top: 1.5rem;
            padding-bottom: 3rem;
            max-width: 1200px;
        }
        .aer-hero {
            display: flex;
            justify-content: space-between;
            align-items: flex-end;
            gap: 1rem;
            padding: 1.15rem 1.35rem;
            border-radius: 18px;
            background: linear-gradient(135deg, #121722 0%, #161C2B 100%);
            border: 1px solid rgba(255, 255, 255, 0.08);
            margin-bottom: 1rem;
        }
        .aer-title {
            font-size: 1.55rem;
            font-weight: 700;
            letter-spacing: -0.02em;
            color: #FFFFFF;
            margin: 0;
        }
        .aer-sub {
            font-size: 0.88rem;
            color: #9CA3AF;
            margin-top: 0.2rem;
        }
        .aer-card {
            background: #121722;
            border: 1px solid rgba(255, 255, 255, 0.07);
            border-radius: 16px;
            padding: 0.95rem 1.1rem;
            margin-bottom: 0.7rem;
        }
        .aer-pill {
            display: inline-block;
            font-size: 0.74rem;
            font-weight: 600;
            padding: 0.16rem 0.58rem;
            border-radius: 999px;
            margin-right: 0.4rem;
            letter-spacing: 0.01em;
        }
        .pill-dist { background: rgba(16, 185, 129, 0.16); color: #34D399; border: 1px solid rgba(16, 185, 129, 0.35); }
        .pill-record { background: rgba(245, 158, 11, 0.16); color: #FBBF24; border: 1px solid rgba(245, 158, 11, 0.35); }
        .pill-ex { background: rgba(56, 189, 248, 0.16); color: #38BDF8; border: 1px solid rgba(56, 189, 248, 0.35); }
        .pill-bull { background: rgba(16, 185, 129, 0.16); color: #34D399; }
        .pill-bear { background: rgba(244, 63, 94, 0.16); color: #FB7185; }
        .pill-neut { background: rgba(148, 163, 184, 0.16); color: #CBD5E1; }
        .pill-ticker { background: rgba(99, 102, 241, 0.18); color: #A5B4FC; font-family: monospace; }
        .pill-mat { background: rgba(245, 158, 11, 0.18); color: #FCD34D; }
        .aer-kpi {
            background: #121722;
            border: 1px solid rgba(255, 255, 255, 0.07);
            border-radius: 14px;
            padding: 0.8rem 1rem;
        }
        .aer-kpi-label { font-size: 0.74rem; color: #9CA3AF; text-transform: uppercase; letter-spacing: 0.05em; }
        .aer-kpi-val { font-size: 1.35rem; font-weight: 700; color: #FFFFFF; margin-top: 0.15rem; }
        .aer-kpi-sub { font-size: 0.78rem; color: #9CA3AF; margin-top: 0.12rem; }
        .aer-note-link { font-size: 0.78rem; color: #93C5FD; text-decoration: none; margin-left: 0.45rem; }
        </style>
        """,
        unsafe_allow_html=True,
    )


def main() -> None:
    st.set_page_config(page_title="AER — Egyptian Equities Research", layout="wide")
    _load_env_defaults()
    _inject_telda_styles()

    holdings = load_holdings()
    quotes_all = load_quotes()
    events_all = load_events()
    news_all = load_news()

    updated_label = "No snapshot synced yet"
    if not quotes_all.empty and "updated_at" in quotes_all.columns and quotes_all["updated_at"].notna().any():
        latest_ts = pd.to_datetime(quotes_all["updated_at"], utc=True).max().tz_convert(CAIRO_TZ)
        updated_label = f"Updated {latest_ts.strftime('%Y-%m-%d %H:%M')} Cairo"

    c_head, c_actions = st.columns([4.4, 1.6])
    with c_head:
        st.markdown(
            f"""
            <div class="aer-hero">
              <div>
                <div class="aer-title">AER &middot; Egyptian Equities Research</div>
                <div class="aer-sub">Local-first EGX terminal &middot; DuckDB read-only &middot; Deterministic EGP accounting &middot; {html.escape(updated_label)}</div>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with c_actions:
        b1, b2 = st.columns(2)
        with b1:
            if st.button("Refresh view", use_container_width=True):
                st.cache_data.clear()
                st.rerun()
        with b2:
            if st.button("Sync live data", type="primary", use_container_width=True):
                with st.spinner("Syncing EGX quotes, news & disclosures..."):
                    ok, msg = _run_sync_subprocess()
                st.session_state["last_sync_status"] = (ok, msg)
                st.cache_data.clear()
                st.rerun()

    if "last_sync_status" in st.session_state:
        ok, msg = st.session_state.pop("last_sync_status")
        if ok:
            st.success(msg)
        else:
            st.error(f"Sync failed: {msg}")

    if not DB_PATH.is_file():
        st.info("Local database `data/aer.duckdb` does not exist yet. Click **Sync live data** or run `python -m pipeline.sync` to populate EGX data.")
        return

    if hasattr(st, "segmented_control"):
        segment = st.segmented_control("Universe filter", ["All", "Portfolio", "Watchlist"], default="All") or "All"
    else:
        segment = st.radio("Universe filter", ["All", "Portfolio", "Watchlist"], horizontal=True)

    quotes_df = filter_by_segment(quotes_all, segment, holdings)
    events_df = filter_by_segment(events_all, segment, holdings)
    news_df = filter_by_segment(news_all, segment, holdings)

    today_cairo = datetime.now(timezone.utc).astimezone(CAIRO_TZ).date()
    upcoming_mask = (
        pd.to_datetime(events_df["event_date"], errors="coerce").dt.date >= today_cairo
        if not events_df.empty
        else pd.Series(dtype=bool)
    )
    upcoming_df = events_df[upcoming_mask].copy() if not events_df.empty else events_df

    avg_chg = quotes_df["change_pct"].dropna().mean() if not quotes_df.empty and "change_pct" in quotes_df.columns else None
    avg_chg_str = f"{avg_chg:+.2f}%" if pd.notna(avg_chg) else "—"
    avg_color = "#34D399" if (pd.notna(avg_chg) and avg_chg > 0) else "#FB7185" if (pd.notna(avg_chg) and avg_chg < 0) else "#FFFFFF"

    next_ev_str = str(pd.Timestamp(upcoming_df.iloc[0]["event_date"]).date()) if not upcoming_df.empty else "None scheduled"
    mat_count = int(news_df["is_material"].fillna(False).sum()) if not news_df.empty else 0

    k1, k2, k3, k4 = st.columns(4)
    with k1:
        st.markdown(
            f"<div class='aer-kpi'><div class='aer-kpi-label'>Equities ({html.escape(segment)})</div><div class='aer-kpi-val'>{len(quotes_df)}</div><div class='aer-kpi-sub'>EGX listed</div></div>",
            unsafe_allow_html=True,
        )
    with k2:
        st.markdown(
            f"<div class='aer-kpi'><div class='aer-kpi-label'>Avg 24h Move</div><div class='aer-kpi-val' style='color:{avg_color};'>{html.escape(avg_chg_str)}</div><div class='aer-kpi-sub'>Equal-weight mean</div></div>",
            unsafe_allow_html=True,
        )
    with k3:
        st.markdown(
            f"<div class='aer-kpi'><div class='aer-kpi-label'>Upcoming Events</div><div class='aer-kpi-val'>{len(upcoming_df)}</div><div class='aer-kpi-sub'>Next: {html.escape(next_ev_str)}</div></div>",
            unsafe_allow_html=True,
        )
    with k4:
        st.markdown(
            f"<div class='aer-kpi'><div class='aer-kpi-label'>Classified News</div><div class='aer-kpi-val'>{len(news_df)}</div><div class='aer-kpi-sub'>{mat_count} material</div></div>",
            unsafe_allow_html=True,
        )

    ev_head, ev_opt = st.columns([4, 1.5])
    with ev_head:
        st.markdown("### Upcoming events")
    with ev_opt:
        include_recent = st.checkbox("Include recent (14d)", value=False)

    shown_events = events_df if include_recent else upcoming_df
    if shown_events.empty:
        st.caption("No upcoming corporate dividend events recorded yet for this filter.")
    else:
        cols = st.columns(2)
        for idx, row in enumerate(shown_events.itertuples(index=False)):
            ev_type = str(row.event_type or "Event")
            pill_cls = (
                "pill-dist" if "dist" in ev_type.lower() else "pill-record" if "rec" in ev_type.lower() else "pill-ex"
            )
            amt_txt = f"EGP {row.amount_egp_str}" if row.amount_egp_str else "Amount TBD"
            date_txt = str(pd.Timestamp(row.event_date).date()) if row.event_date is not None else "Date TBD"
            cd_txt, cd_cls = _format_countdown(row.event_date, today_cairo)
            notes_txt = html.escape(str(row.notes or ""))
            note_uri = html.escape(build_ticker_uri(str(row.ticker)), quote=True)
            with cols[idx % 2]:
                st.markdown(
                    f"""
                    <div class="aer-card">
                      <div>
                        <span class="aer-pill {pill_cls}">{html.escape(ev_type)}</span>
                        <span class="aer-pill pill-ticker">{html.escape(str(row.ticker))}</span>
                        <span class="aer-pill {cd_cls}">{html.escape(cd_txt)}</span>
                        <strong style="color:#FFFFFF;">{html.escape(amt_txt)}</strong>
                        <a class="aer-note-link" href="{note_uri}">Open note &#8599;</a>
                      </div>
                      <div style="margin-top:0.4rem;font-weight:600;color:#E5E7EB;">{html.escape(str(row.company_name or row.ticker))} &middot; {html.escape(date_txt)}</div>
                      <div style="margin-top:0.25rem;font-size:0.85rem;color:#9CA3AF;">{notes_txt}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

    st.markdown("### News")
    nf1, nf2 = st.columns([1.4, 3.6])
    with nf1:
        material_only = st.checkbox("Material only", value=False)
    with nf2:
        sentiment_filter = st.radio("Sentiment", ["All", "Bullish", "Bearish", "Neutral"], horizontal=True)

    shown_news = news_df.copy()
    if not shown_news.empty and material_only:
        shown_news = shown_news[shown_news["is_material"].fillna(False)]
    if not shown_news.empty and sentiment_filter != "All":
        shown_news = shown_news[shown_news["sentiment"].fillna("Neutral") == sentiment_filter]

    if shown_news.empty:
        st.caption("No news items match the current filter.")
    else:
        for row in shown_news.itertuples(index=False):
            sent = str(row.sentiment or "Neutral")
            sent_cls = "pill-bull" if sent == "Bullish" else "pill-bear" if sent == "Bearish" else "pill-neut"
            ticker_val = str(row.ticker).strip().upper() if row.ticker else ""
            ticker_html = f"<span class='aer-pill pill-ticker'>{html.escape(ticker_val)}</span>" if ticker_val else ""
            note_html = (
                f"<a class='aer-note-link' href='{html.escape(build_ticker_uri(ticker_val), quote=True)}'>Open note &#8599;</a>"
                if ticker_val
                else ""
            )
            mat_html = "<span class='aer-pill pill-mat'>Material</span>" if bool(row.is_material) else ""
            pub_str = ""
            if row.published_at is not None and pd.notna(row.published_at):
                pub_ts = pd.Timestamp(row.published_at)
                if pub_ts.tzinfo is not None:
                    pub_ts = pub_ts.tz_convert(CAIRO_TZ)
                pub_str = pub_ts.strftime("%Y-%m-%d %H:%M")
            url_str = html.escape(str(row.url or "#"), quote=True)
            st.markdown(
                f"""
                <div class="aer-card">
                  <div>
                    <span class="aer-pill {sent_cls}">{html.escape(sent)}</span>
                    {ticker_html}{mat_html}
                    <span style="font-size:0.78rem;color:#9CA3AF;">{html.escape(str(row.source))} &middot; {html.escape(pub_str)}</span>
                    {note_html}
                  </div>
                  <div style="margin-top:0.35rem;font-weight:600;">
                    <a href="{url_str}" target="_blank" style="color:#F9FAFB;text-decoration:none;">{html.escape(str(row.headline))}</a>
                  </div>
                  <div style="margin-top:0.3rem;font-size:0.88rem;color:#CBD5E1;">{html.escape(str(row.takeaway or ''))}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

    st.markdown("### Stocks")
    query = st.text_input("Search EGX stocks (ticker, company, or sector)", placeholder="e.g. COMI, TMGH, Banks...").strip().upper()
    display_df = quotes_df.copy()
    if query and not display_df.empty:
        mask = (
            display_df["ticker"].fillna("").astype(str).str.upper().str.contains(query, regex=False)
            | display_df["name"].fillna("").astype(str).str.upper().str.contains(query, regex=False)
            | display_df["sector"].fillna("").astype(str).str.upper().str.contains(query, regex=False)
        )
        display_df = display_df[mask]

    if display_df.empty:
        st.caption("No equities match the active filter.")
        return

    display_df["market_cap_b"] = pd.to_numeric(display_df["market_cap"], errors="coerce") / 1e9
    display_df["obsidian_uri"] = display_df["ticker"].map(build_ticker_uri)
    table_cols = [
        "ticker",
        "name",
        "sector",
        "close",
        "change_pct",
        "div_yield",
        "pe_ttm",
        "market_cap_b",
        "volume",
        "obsidian_uri",
    ]
    st.dataframe(
        display_df[table_cols],
        use_container_width=True,
        hide_index=True,
        column_config={
            "ticker": st.column_config.TextColumn("Ticker", width="small"),
            "name": st.column_config.TextColumn("Company", width="medium"),
            "sector": st.column_config.TextColumn("Sector", width="medium"),
            "close": st.column_config.NumberColumn("Price (EGP)", format="%.2f"),
            "change_pct": st.column_config.NumberColumn("24h %", format="%.2f%%"),
            "div_yield": st.column_config.NumberColumn("Div Yield %", format="%.2f%%"),
            "pe_ttm": st.column_config.NumberColumn("P/E (TTM)", format="%.2f"),
            "market_cap_b": st.column_config.NumberColumn("Mkt Cap (EGP B)", format="%.2f"),
            "volume": st.column_config.NumberColumn("Volume", format="%d"),
            "obsidian_uri": st.column_config.LinkColumn("Research Note", display_text="Open in Obsidian"),
        },
    )


if __name__ == "__main__":
    main()
