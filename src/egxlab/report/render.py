"""Render a stored daily report record to Markdown and standalone HTML.

The renderer only formats values that already sit in the report record. It computes
nothing, so a saved report always reproduces the stored numbers.
"""
from __future__ import annotations

import html
from typing import Any


DEMO_BANNER = "DEMO — fictional fixture securities and assumed rules; not real evidence"


def banner_lines(r: dict[str, Any]) -> list[str]:
    """The assurance statement of an export, derived from the stored report. The demo banner is fixed. A real-mode report
    names the origins its mode admits, says that REAL is not VERIFIED, and states its own price coverage (fresh, stale, no
    price) so the banner never claims more than the report shows."""
    if r["mode"] == "demo":
        return [f"**{DEMO_BANNER}**"]
    cov = r.get("coverage") or {}
    of = f" of {cov['universe']}" if cov.get("universe") is not None else ""
    return ["**REAL MODE — this mode admits records of origin REAL and MANUAL (owner-imported or owner-entered). "
            "REAL does not mean VERIFIED: prices and records are used as stored and are not necessarily verified.**",
            f"Coverage of this report: priced fresh {cov.get('fresh', '—')}, stale {cov.get('stale', '—')}, "
            f"no price {cov.get('no_price', '—')}{of}."]


def _fmt(v: Any, kind: str = "num", missing: str = "—") -> str:
    if v is None:
        return missing
    if kind == "pct":
        return f"{float(v):+.2%}".replace("-", "−")
    if kind == "px":
        return f"{float(v):,.2f}"
    if kind == "qty":
        return f"{float(v):,.0f}"
    return str(v)


def to_markdown(r: dict[str, Any]) -> str:
    L: list[str] = []
    L += [f"# EGX Quant Lab daily report — {r['as_of_session']}", ""]
    L += [f"> {line}" for line in banner_lines(r)]
    L += ["", f"Issued {r['issued_at']} · run `{r['run_id']}` · profile {r['profile']['id']} v{r['profile']['version']} · "
          f"strategy: {r['strategy'] or 'none approved (baseline forecasts only)'}", ""]
    ref = r.get("strategy_refused")
    if ref:
        L += [f"> The approved strategy {ref['strategy_version']} is not used: the daily lane refuses it "
              f"({'; '.join(x.split(':', 1)[0] for x in ref['reasons'])}).", ""]
    cm = r.get("cost_model")
    if cm:
        L += [f"> Modeled fees ({cm['profile_id']}, {cm['status']}): {cm['label']} "
              f"Results are {cm['result_basis']}, not after all actual costs.", ""]
    cov = r["coverage"]
    L += ["## Coverage", "", f"- Universe on this date: {cov['universe']} securities; priced fresh: {cov['fresh']}; stale: {cov['stale']}; "
          f"no price: {cov['no_price']}; forecasts supported: {cov['forecast_supported']}; abstentions: {cov['abstentions']}",
          f"- Quarantined records awaiting review: {cov['quarantine_open']}",
          f"- AI interpretation: {cov['ai_status']}", ""]
    for f in cov.get("flags", []):
        L.append(f"- ⚠ {f}")
    L += ["", "## Portfolio (actual, manually entered)", ""]
    b = r["book"]
    L += [f"- Settled cash: {_fmt(b['cash_settled'], 'px')} EGP · available to buy: {_fmt(b['available_cash'], 'px')} · "
          f"pending settlement: {_fmt(b['pending_net'], 'px')} · dividend receivables: {_fmt(b['receivables'], 'px')}",
          f"- Holdings value (last available closes): {_fmt(b['holdings_value'], 'px', 'unavailable')} · "
          f"equity: {_fmt(b['equity'], 'px', 'unavailable')}", ""]
    for w in b.get("warnings", []):
        L.append(f"- ⚠ {w}")
    L += ["", "## Recommendations", "",
          "| Security | Last price (session) | Held | Action | Reason | Median 20s | 90% interval 20s | Net opp. (after modeled fees) | Risk | Confidence |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for c in r["cards"]:
        fp = c["forecasts"].get(str(r["primary_horizon"])) or {}
        interval = (f"{_fmt(fp.get('q05'), 'px')} – {_fmt(fp.get('q95'), 'px')}" if fp.get("q05") is not None else "not supported")
        L.append(f"| {c['ticker']} {c.get('name_en') or ''} | {_fmt(c['price'], 'px', 'no price')} ({c['price_session'] or '—'}{', STALE' if c['stale'] else ''}) | "
                 f"{_fmt(c['held_shares'], 'qty')} | **{c['action']}** | {c['reason']} | {_fmt(fp.get('q50'), 'px')} | {interval} | "
                 f"{_fmt(c['net_opportunity'], 'pct')} | {c['risk']['level']} | {c['confidence']} |")
    L += ["", "q05–q95 is a central 90% *predictive* interval for the future quoted close, not a min/max or a confidence "
          "interval for the mean. Confidence comes from each model's matured forward record.", ""]
    for c in r["cards"]:
        L += [f"### {c['ticker']} — {c.get('name_en') or ''} {c.get('name_ar') or ''}", ""]
        L.append(f"- Action **{c['action']}**: {c['reason']}")
        if c.get("proposed_qty_change"):
            L.append(f"- Proposed quantity change: {c['proposed_qty_change']} (manual execution only)")
        rt = c.get("modeled_round_trip")
        if rt:
            L.append(f"- Modeled fees for a round trip of {_fmt(rt['quantity'], 'qty')} shares (notional {_fmt(rt['notional'], 'px')} EGP, "
                     f"{rt['orders']} orders): {_fmt(rt['fees'], 'px')} EGP = {_fmt(rt['rate'], 'pct').lstrip('+')} of notional; "
                     f"net opportunity {_fmt(c['net_opportunity'], 'pct')} {c.get('net_basis') or 'after modeled fees'}")
        for h, fc in sorted(c["forecasts"].items(), key=lambda kv: int(kv[0])):
            if fc.get("abstain_reason"):
                L.append(f"- {h} sessions: abstained — {fc['abstain_reason']}")
            else:
                qs = ", ".join(f"{k} {_fmt(v, 'px')}" for k, v in sorted(fc["quantiles"].items()))
                L.append(f"- {h} sessions ({fc['model_id']}, {fc['evidence_status']}): {qs}. {fc.get('interval_label') or ''}")
        rk = c["risk"]
        L.append(f"- Risk {rk['level']}: vol {_fmt(rk['volatility_ann'], 'pct')} ann., 20-session q05 return {_fmt(rk['downside_q05_20d'], 'pct')}, "
                 f"exit days {_fmt(rk['days_to_exit'], 'num') if rk['days_to_exit'] is None else round(rk['days_to_exit'], 1)}; vetoes: {', '.join(rk['vetoes']) or 'none'}")
        for e in c.get("exit_conditions", []):
            L.append(f"- Exit/reevaluation: {e}")      # stored text, as stored (older reports keep their own wording)
        for n in c.get("news", []):
            srcs = ", ".join(s.get("url") or s.get("source") for s in n.get("sources", []))
            L.append(f"- News ({n.get('direction')}, {n.get('uncertainty')} uncertainty): {n.get('fact')} — mechanism: {n.get('mechanism')}; "
                     f"assumptions: {n.get('assumptions')} [{srcs}]")
        ro = c.get("research_only")
        if ro:
            prov = ro.get("sessions_behind_status") == "PROVISIONAL"
            L.append(f"- {ro['label']}: last staged session {ro['last_session']} (close {ro['last_close']}), "
                     f"{ro['sessions_behind_expected']} session(s) behind expected {ro['expected_session']}"
                     + (f" (PROVISIONAL count: {'; '.join(ro.get('provisional_reasons') or [])})" if prov else ""))
            for reason in ro["reasons"]:
                L.append(f"  - blocked: {reason}")
        for f in c.get("coverage_flags", []):
            L.append(f"- ⚠ {f}")
        L.append("")
    if r.get("narrative"):
        L += ["## Summary", "", r["narrative"]["text"], "", f"_Summary source: {r['narrative']['source']}_", ""]
    L += ["## Record integrity", "", f"- Report numeric hash: `{r['numeric_hash']}`", f"- Inputs: {r['inputs']}", ""]
    return "\n".join(L)


def to_html(r: dict[str, Any]) -> str:
    md = to_markdown(r)
    body = "\n".join(f"<p>{html.escape(line)}</p>" if line and not line.startswith("|") else
                     (f"<pre>{html.escape(line)}</pre>" if line else "") for line in md.splitlines())
    return ("<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>EGX Quant Lab {html.escape(str(r['as_of_session']))}</title>"
            "<style>body{font-family:system-ui,sans-serif;max-width:1100px;margin:auto;padding:16px;background:#fff;color:#111}"
            "pre{white-space:pre-wrap;margin:0;font-size:12px}</style></head><body>" + body + "</body></html>")
