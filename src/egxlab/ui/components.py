"""Small Streamlit building blocks shared by the dashboard pages. Status is always shown as icon + text (+ colour), never
colour alone. Everything here is display only; writes go through ``egxlab.ui.actions``."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Sequence

import streamlit as st

from egxlab.ui import helpers as H
from egxlab.ui import plain
from egxlab.ui.theme import STATUS, Palette

PAGES = ["Overview", "Stock details", "Portfolio", "Research", "Data & system"]
SLUGS = {"Overview": "overview", "Stock details": "stock", "Portfolio": "portfolio", "Research": "research", "Data & system": "system"}


@dataclass
class Ctx:
    store: Any
    cfg: Any
    origins: list[Any]
    reports: list[Any]            # newest first
    report: Any | None            # the report selected in the sidebar
    pal: Palette

    @property
    def body(self) -> dict[str, Any]:
        return self.report.body if self.report is not None else {}

    @property
    def demo(self) -> bool:
        return self.cfg.mode == "demo"


# ------------------------------------------------------------------ navigation
def goto(page: str, security_id: str | None = None) -> None:
    """Button callback: switch page (and optionally the security shown on Stock details)."""
    st.session_state["nav"] = page
    if security_id:
        st.session_state["stock_sec"] = security_id


def details_button(card: dict[str, Any], key: str, label: str = "Details") -> None:
    st.button(label, key=key, icon=":material/arrow_forward:", on_click=goto, args=("Stock details", card["security_id"]))


# ------------------------------------------------------------------ text blocks
def header(title: str, subtitle: str = "") -> None:
    st.title(title)
    if subtitle:
        st.markdown(f"<p class='egx-sub'>{subtitle}</p>", unsafe_allow_html=True)


def banner(mode: str, clock: str | None) -> None:
    if mode == "demo":
        text = "DEMO DATA: fictional companies and assumed market rules, for trying the interface. Nothing here is evidence."
        kind = "demo"
    else:
        text = "REAL MODE: your own and approved data only. Suggestions only; you place every order yourself."
        kind = "real"
    extra = ""
    if clock and clock != "recorded":
        extra = (f"<br><small>Report clock '{clock}': a replay built afterwards from when data became available, "
                 "not what the system knew at the time.</small>")
    st.markdown(f"<div class='egx-banner {kind}'>{text}{extra}</div>", unsafe_allow_html=True)


def pill(text: str, tone: str = "neutral") -> str:
    """Inline status pill (HTML): coloured dot + text, so the colour is never the only signal."""
    color = STATUS.get(tone, STATUS["neutral"])
    return (f"<span style='display:inline-flex;align-items:center;gap:.35rem;padding:.06rem .55rem;border-radius:999px;"
            f"border:1px solid {color};font-size:.82rem;font-weight:600;white-space:nowrap'>"
            f"<span style='width:.55rem;height:.55rem;border-radius:50%;background:{color};display:inline-block'></span>{text}</span>")


def action_badge(action: str | None) -> None:
    a = plain.action_info(action)
    st.badge(a["label"], icon=a["icon"], color=a["color"])


def risk_badge(level: str | None) -> None:
    r = plain.risk_info(level)
    st.badge(r["label"], icon=":material/speed:", color=r["color"])


def empty_state(title: str, body: str, icon: str = ":material/inbox:") -> None:
    with st.container(border=True):
        st.markdown(f"**{icon} {title}**")
        st.caption(body)


def tiles(items: Sequence[tuple[str, Any, str | None]], per_row: int = 4) -> None:
    """Metric tiles: (label, value, help). Values are shown as given (already formatted)."""
    for i in range(0, len(items), per_row):
        cols = st.columns(per_row)
        for col, (label, value, help_) in zip(cols, items[i:i + per_row]):
            col.metric(label, value, help=help_, border=True)


def points(items: Iterable[dict[str, str]], show_category: bool = True) -> None:
    """Plain-language bullet points from ``plain.explain_item`` style dicts."""
    lines = []
    for it in items:
        cat = f"**{it['category']}:** " if show_category and it.get("category") not in (None, "Other") else ""
        lines.append(f"- {cat}{it['text']}")
    if lines:
        st.markdown("\n".join(lines))


def money(v: Any) -> str:
    return H.DASH if v is None else f"{H.fmt_num(v)} EGP"


def amount(v: Any) -> str:
    """A number for a tile whose label already names the currency."""
    return H.fmt_num(v)


def table(rows: Any, *, column_config: dict[str, Any] | None = None, height: int | str = "auto", key: str | None = None,
          **kw: Any) -> Any:
    import pandas as pd

    df = rows if isinstance(rows, pd.DataFrame) else pd.DataFrame(rows)
    if df.empty:
        st.caption("Nothing to show.")
        return None
    return st.dataframe(df, hide_index=True, width="stretch", column_config=column_config, height=height, key=key, **kw)
