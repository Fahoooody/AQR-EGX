# Terminal screenshots (demo data, 7 October 2026)

All screenshots show the **demo home** (fictional "Fixture" companies, `DEMO · fictional` chip); no real price or real
portfolio is shown. They were taken with Chrome DevTools at a fixed viewport from the demo interface on 127.0.0.1:8773,
before the repairs of the audit of `ad23e9f`; the forecast legend in them still reads "About 9 in 10 past outcomes",
which those repairs replaced with "Central 90% interval (model-estimated)" (finding F7).

| File | Viewport | What it shows |
|---|---|---|
| `demo_market_dark_1440.png` | 1440x900, dark | Daily / Market starter layout: watchlist and needs-attention tabs, daily brief and news tabs, price chart (close only, no candles), company panel with forecast ranges; link-group chips "1 FXA" |
| `demo_market_light_1440.png` | 1440x900, light | the same in the light theme |
| `demo_company_abstain_dark_1440.png` | 1440x900, dark | Company workspace for a security the report abstains on (FXD: old price, no recommendation) |
| `demo_portfolio_dark_1440.png` | 1440x900, dark | holdings and cash as of the report (snapshot), proposed changes (never executed), your records now, value history |
| `demo_research_dark_1440.png` | 1440x900, dark | strategies, gates and approval state, campaigns, library (assistant shown as unavailable) |
| `demo_data_dark_1440.png` | 1440x900, dark | daily status and blockers; the real-only panels (staged histories, eligibility, collector bridge) say they are not shown in demo mode |
| `demo_market_phone_375.png` | 375x812, phone | one panel at a time with the panel picker and the bottom workspace bar; no horizontal page scroll (scrollWidth 375) |

Side-by-side comparisons with OpenBB Workspace's own reference images (`terminalpro/public/assets/images/...`, `be00e95`,
Apache-2.0) are kept outside Git in `data/evidence_local/terminal_compare/` because they contain OpenBB's images. Real-mode
screenshots (staged histories, the collector bridge, the real report) were taken during verification and are not kept in
Git because they show real prices.

What these do not establish: every panel interaction, resize, drag, layout-persistence path or mobile gesture; they are
illustrations of the starter layouts, not an interaction audit.
