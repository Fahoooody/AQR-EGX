"""Plotly figures. Colours follow the dataviz skill's validated default palette (slot 1 blue; one
hue for history and its forecast so the fan reads as the same series; single-series chart, so the
legend only names the interval bands)."""
from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go

BLUE = "#2a78d6"
BLUE_BAND_90 = "rgba(42,120,214,0.14)"
BLUE_BAND_50 = "rgba(42,120,214,0.30)"
MUTED = "#898781"


def price_fan_figure(hist: pd.DataFrame, quantiles: dict[str, float], horizon: int, ticker: str) -> go.Figure:
    """Close history (x = sessions relative to the report session) plus the stored forecast quantiles at ``horizon``.

    Forecasts exist only for the target session, so the fan edges are straight lines from the anchor close to the
    horizon quantiles; they are a display convenience, not a modelled path. Unsupported quantiles are never drawn.
    """
    fig = go.Figure()
    n = len(hist)
    xs = list(range(-(n - 1), 1)) if n else []
    anchor = float(hist["close"].iloc[-1]) if n else None
    if n:
        fig.add_trace(go.Scatter(
            x=xs, y=hist["close"], mode="lines", name="Close", line=dict(color=BLUE, width=2),
            customdata=[str(d) for d in hist["session"]],
            hovertemplate="%{customdata}<br>close %{y:,.2f}<extra></extra>"))
    q = quantiles
    if anchor is not None and q:
        if "q05" in q and "q95" in q:
            fig.add_trace(go.Scatter(x=[0, horizon, horizon, 0], y=[anchor, q["q05"], q["q95"], anchor], mode="lines", fill="toself",
                                     name="central 90% predictive interval (q05–q95)", fillcolor=BLUE_BAND_90,
                                     line=dict(width=0), hoverinfo="skip"))
        if "q25" in q and "q75" in q:
            fig.add_trace(go.Scatter(x=[0, horizon, horizon, 0], y=[anchor, q["q25"], q["q75"], anchor], mode="lines", fill="toself",
                                     name="central 50% interval (q25–q75)", fillcolor=BLUE_BAND_50,
                                     line=dict(width=0), hoverinfo="skip"))
        if "q50" in q:
            fig.add_trace(go.Scatter(x=[0, horizon], y=[anchor, q["q50"]], mode="lines+markers", name="forecast median (q50)",
                                     line=dict(color=BLUE, width=2, dash="dash"), marker=dict(size=8, line=dict(width=2, color="white")),
                                     hovertemplate=f"+{horizon} sessions<br>median %{{y:,.2f}}<extra></extra>"))
        # labelled end points for every supported quantile
        order = [k for k in ("q05", "q25", "q50", "q75", "q95") if k in q]
        fig.add_trace(go.Scatter(x=[horizon] * len(order), y=[q[k] for k in order], mode="markers", name="supported quantiles",
                                 showlegend=False, marker=dict(size=6, color=BLUE),
                                 customdata=order, hovertemplate="%{customdata}: %{y:,.2f}<extra></extra>"))
    fig.update_layout(
        height=380, margin=dict(l=8, r=8, t=30, b=8), title=dict(text=f"{ticker}: close history and {horizon}-session forecast", font=dict(size=14)),
        xaxis=dict(title="sessions relative to the report session (0 = report session)", zeroline=False, showgrid=False),
        yaxis=dict(title="EGP", gridcolor="rgba(137,135,129,0.25)"),
        legend=dict(orientation="h", yanchor="bottom", y=-0.38, x=0), hovermode="closest")
    return fig
