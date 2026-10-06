"""Visual tokens for the dashboard: one palette for light and dark, the reserved status colours, and the small CSS layer
added on top of Streamlit's own theme. Values follow the dataviz skill's validated reference palette (series slot 1 blue;
status colours never reused for data series and always paired with an icon and a label)."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Palette:
    mode: str
    series: str            # the single data series (prices, equity)
    band_wide: str         # 90% predictive range
    band_narrow: str       # 50% range
    ink: str
    ink_2: str
    muted: str
    grid: str
    baseline: str
    surface: str


LIGHT = Palette("light", "#2a78d6", "rgba(42,120,214,0.13)", "rgba(42,120,214,0.30)", "#0b0b0b", "#52514e", "#898781",
                "#e1e0d9", "#c3c2b7", "#fcfcfb")
DARK = Palette("dark", "#3987e5", "rgba(57,135,229,0.18)", "rgba(57,135,229,0.36)", "#ffffff", "#c3c2b7", "#898781",
               "#2c2c2a", "#383835", "#1a1a19")

# Reserved status colours (good / warning / serious / critical); text labels and icons always accompany them.
STATUS = {"good": "#0ca30c", "warning": "#fab219", "serious": "#ec835a", "critical": "#d03b3b", "neutral": "#898781"}
STATUS_ICON = {"good": ":material/check_circle:", "warning": ":material/warning:", "serious": ":material/error:",
               "critical": ":material/block:", "neutral": ":material/info:"}


def palette(theme_type: str | None) -> Palette:
    return DARK if theme_type == "dark" else LIGHT


CSS = """<style>
.block-container { padding-top: 2.2rem; padding-bottom: 3rem; max-width: 1240px; }
h1 { font-size: 1.9rem !important; font-weight: 700 !important; letter-spacing: -.01em; margin-bottom: .1rem !important; }
h2 { font-size: 1.3rem !important; font-weight: 650 !important; margin-top: 1.2rem !important; }
h3 { font-size: 1.05rem !important; font-weight: 650 !important; }
.egx-sub { color: inherit; opacity: .78; font-size: .95rem; margin: 0 0 1rem 0; }
.egx-banner { padding: .55rem .9rem; border-radius: 8px; font-weight: 600; font-size: .92rem; margin: 0 0 1.1rem 0; line-height: 1.35; }
.egx-banner.demo { background: #fab219; color: #0b0b0b; }
.egx-banner.real { background: #184f95; color: #ffffff; }
.egx-banner small { font-weight: 500; opacity: .9; }
.egx-kv { color: inherit; opacity: .78; font-size: .85rem; }
.egx-ar { unicode-bidi: plaintext; text-align: start; font-size: .95rem; }
.egx-price { font-size: 1.6rem; font-weight: 700; line-height: 1.15; font-variant-numeric: tabular-nums; }
.egx-range { font-size: 1.05rem; font-weight: 600; font-variant-numeric: tabular-nums; }
.egx-note { border-left: 4px solid #898781; padding: .35rem .8rem; margin: .4rem 0; font-size: .92rem; }
.egx-note.order { border-left-color: #ec835a; }
[data-testid="stMetricValue"] { font-size: 1.3rem; font-variant-numeric: tabular-nums; }
[data-testid="stMetricLabel"] p { font-size: .85rem; }
[data-testid="stSidebar"] [role="radiogroup"] label { padding: .32rem .45rem; border-radius: 6px; margin: .05rem 0; width: 100%; }
[data-testid="stSidebar"] [role="radiogroup"] label:hover { background: rgba(128,128,128,.12); }
@media (max-width: 640px) {
  .block-container { padding-left: 1rem; padding-right: 1rem; padding-top: 1.2rem; }
  h1 { font-size: 1.5rem !important; }
  .egx-price { font-size: 1.35rem; }
}
</style>"""
