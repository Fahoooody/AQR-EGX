# Local dashboard (Streamlit, 127.0.0.1)

Start: `uv run egxlab dashboard` (uses `--mode`/`--home` from the CLI or config), or directly
`uv run streamlit run src/egxlab/ui/app.py -- --mode demo --home /tmp/egxui`.
Demo data: `uv run egxlab --mode demo --home /tmp/egxui demo --replay 40`.

A banner on every page states DEMO (fictional fixtures, assumed rules, not evidence) or REAL mode, and the
report clock when it is not `recorded` (`available` = retrospective demo replay).

Pages (sidebar):
- **Daily report**: any stored DailyReport (latest default). Coverage tiles, card table (price + session + STALE
  badge, action, median and interval for the primary horizon, net opportunity, risk, confidence, reason), and a
  card detail view: per-horizon quantiles (q05 to q95 = central 90% predictive interval; quartile-only horizons are
  labelled and q05/q95 shown as unsupported), close history with the stored forecast fan, risk components,
  exit conditions, source-linked news, coverage flags.
- **Data coverage**: per-security coverage over a selectable window (`coverage_report`), origin (DEMO/FIXTURE vs
  REAL), stale and gap columns, open quarantine items, source registry status.
- **Portfolio & ledger**: actual-lane book and holdings from the latest report, proposals marked unexecuted, paper
  lane shown separately, forms for a fill, a cash movement and a correction, then the ledger event list with
  corrections marked.
- **Research**: hypothesis queue with trial counts (failures included), promotion packets with gate results, approval
  form (name, statement, explicit checkbox; `registry.approve` refusals are shown), approvals with origin labels.
- **Operations**: ledger chain check, runs, AI usage, backups in `backups_dir`.

Where numbers come from: report figures are read verbatim from the stored `DailyReport.body`; nothing is
recomputed. The only derived view is the close-price chart (`bars_asof` up to the report session). Fan edges are
straight lines from the anchor close to the stored horizon quantiles, a display convenience, not a modelled path.

Reads use `Store.open_readonly`. Writes (entries, approval) open a writer only for the action and close it; if the
daily job holds the lock the dashboard says so and saves nothing. Each form keeps a submission id in
`st.session_state`, so a retry or double click is idempotent; the id is renewed after a success. New entries show in
the event list immediately and in the book at the next daily run.

Tests: `uv run pytest tests/unit/test_ui_*.py`. Screenshots: `docs/screenshots/`.
