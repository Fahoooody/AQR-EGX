"""Plotly figures. Colours follow the dataviz skill's validated reference palette (one hue for a price history and its
forecast so the range reads as the same series; status colours are never used for data). Single-series charts have no
legend box beyond naming the ranges; the title names the series. Figures draw only stored values."""
from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go

from egxlab.ui.theme import LIGHT, Palette

# kept for callers of the previous module version
BLUE = LIGHT.series
MUTED = LIGHT.muted

# model-estimated intervals with nominal coverage (what the model intends), not a measured record of these forecasts
WIDE = "Central 90% interval (model-estimated)"
NARROW = "Central 50% interval (model-estimated)"
MEDIAN = "Middle estimate"


def _layout(fig: go.Figure, pal: Palette, title: str, height: int) -> None:
    fig.update_layout(
        height=height, margin=dict(l=8, r=8, t=44, b=8), title=dict(text=title, font=dict(size=15)),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", font=dict(color=pal.ink_2),
        legend=dict(orientation="h", yanchor="top", y=-0.18, x=0, font=dict(size=12)), hovermode="closest",
        hoverlabel=dict(font_size=13))
    fig.update_xaxes(showgrid=False, zeroline=False, linecolor=pal.baseline, tickfont=dict(color=pal.muted))
    fig.update_yaxes(gridcolor=pal.grid, zeroline=False, tickfont=dict(color=pal.muted))


def price_fan_figure(hist: pd.DataFrame, quantiles: dict[str, float], horizon: int, ticker: str,
                     pal: Palette = LIGHT) -> go.Figure:
    """Closing prices (x = trading sessions relative to the report session) plus the stored forecast quantiles at ``horizon``.

    Forecasts exist only for the target session, so the range edges are straight lines from the last close to the horizon
    values: a display aid, not a modelled path. Unsupported quantiles are never drawn.
    """
    fig = go.Figure()
    n = len(hist)
    xs = list(range(-(n - 1), 1)) if n else []
    anchor = float(hist["close"].iloc[-1]) if n else None
    if n:
        fig.add_trace(go.Scatter(
            x=xs, y=hist["close"], mode="lines", name="Close", line=dict(color=pal.series, width=2),
            customdata=[str(d) for d in hist["session"]], hovertemplate="%{customdata}<br>close %{y:,.2f} EGP<extra></extra>",
            showlegend=False))
    q = quantiles
    if anchor is not None and q:
        if "q05" in q and "q95" in q:
            fig.add_trace(go.Scatter(x=[0, horizon, horizon, 0], y=[anchor, q["q05"], q["q95"], anchor], mode="lines", fill="toself",
                                     name=WIDE, fillcolor=pal.band_wide, line=dict(width=0), hoverinfo="skip"))
        if "q25" in q and "q75" in q:
            fig.add_trace(go.Scatter(x=[0, horizon, horizon, 0], y=[anchor, q["q25"], q["q75"], anchor], mode="lines", fill="toself",
                                     name=NARROW, fillcolor=pal.band_narrow, line=dict(width=0), hoverinfo="skip"))
        if "q50" in q:
            fig.add_trace(go.Scatter(x=[0, horizon], y=[anchor, q["q50"]], mode="lines+markers", name=MEDIAN,
                                     line=dict(color=pal.series, width=2, dash="dash"),
                                     marker=dict(size=9, color=pal.series, line=dict(width=2, color=pal.surface)),
                                     hovertemplate=f"in {horizon} sessions<br>middle estimate %{{y:,.2f}} EGP<extra></extra>"))
        names = {"q05": "low end of the central 90% interval", "q25": "low end of the central 50% interval",
                 "q50": "middle estimate", "q75": "high end of the central 50% interval",
                 "q95": "high end of the central 90% interval"}
        order = [k for k in ("q05", "q25", "q50", "q75", "q95") if k in q]
        fig.add_trace(go.Scatter(x=[horizon] * len(order), y=[q[k] for k in order], mode="markers", name="range ends",
                                 showlegend=False, marker=dict(size=8, color=pal.series),
                                 customdata=[names[k] for k in order], hovertemplate="%{customdata}: %{y:,.2f} EGP<extra></extra>"))
        # selective direct labels: the outer supported ends and the middle estimate only
        outer = [k for k in (("q05", "q95") if "q05" in q else ("q25", "q75")) if k in q] + (["q50"] if "q50" in q else [])
        for k in outer:
            fig.add_annotation(x=horizon, y=q[k], text=f"{q[k]:,.2f}", showarrow=False, xanchor="left", xshift=8,
                               font=dict(size=12, color=pal.ink_2))
    title = f"{ticker}: closing price" + (f" and {horizon}-session forecast range" if q else "")
    _layout(fig, pal, title, 380)
    fig.update_xaxes(title=dict(text="trading sessions from the report date (0 = report date)", font=dict(size=12, color=pal.muted)),
                     range=[xs[0] if xs else -1, (horizon if q else 0) + max(3, horizon * 0.18)])
    fig.update_yaxes(title=dict(text="EGP", font=dict(size=12, color=pal.muted)))
    return fig


def equity_figure(df: pd.DataFrame, pal: Palette = LIGHT) -> go.Figure:
    """Total value as recorded in each stored daily report (one series; the title names it)."""
    fig = go.Figure()
    if len(df):
        fig.add_trace(go.Scatter(x=df["session"], y=df["equity"], mode="lines+markers", name="Total value",
                                 line=dict(color=pal.series, width=2), marker=dict(size=5, color=pal.series),
                                 hovertemplate="%{x|%Y-%m-%d}<br>total value %{y:,.2f} EGP<extra></extra>", showlegend=False))
    _layout(fig, pal, "Total value recorded in each daily report", 300)
    fig.update_yaxes(title=dict(text="EGP", font=dict(size=12, color=pal.muted)), tickformat=",.0f")
    return fig
