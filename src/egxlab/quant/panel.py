"""The research panel: the one data, time and eligibility contract every quant engine reads (DR-011).

A panel is a sessions x securities table of closes with, beside it, what may not be used and why:

* ``close``: indexed by the session calendar (sorted, unique dates), one column per security. A missing value is a
  session with no observation; it is never filled.
* ``withheld``: True where the return ENDING on that session must not be used (an event or extreme-move mask, a staged
  package mask). Masked returns are withheld, never adjusted.
* ``volume``: NaN is a missing volume (NULL), 0 is zero shares traded.
* ``origin`` decides what a result may claim: SYNTHETIC (generated, seeded), DEMO (the labelled demo home), or
  STAGED_RESEARCH (real research-only histories that the application's own matrix rates SUITABLE_LIMITED for close-only
  research; restricted historical testing only, never execution, valuation or recommendation).
* ``knowledge``: when each security's history was known (capture or generation time). Staged histories are historical
  downloads: nothing in them is dated by its session as if it had been known then.

``returns()`` gives a close-to-close return only between two ADJACENT calendar sessions that both have a close and are
not withheld, so a gap or a mask never becomes a false one-session return. ``valid_blocks()`` gives the maximal runs of
sessions on which every column has a usable return (what a synchronized resampler may join).
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Any

import numpy as np
import pandas as pd

from egxlab.contracts import content_hash

PANEL_VERSION = "research-panel/1"
STAGED_SELECTION = "staged-selection/1"      # versions staged-panel input selection and its provenance
ORIGINS = ("SYNTHETIC", "DEMO", "STAGED_RESEARCH")
LABELS = {
    "SYNTHETIC": "SYNTHETIC: generated from stated parameters and a seed; says nothing about any market",
    "DEMO": "DEMO: the labelled fictional demo dataset; not market data",
    "STAGED_RESEARCH": ("RESEARCH_ONLY restricted historical test: real close-only histories rated SUITABLE_LIMITED for "
                        "close-only research (price basis UNKNOWN, today's listing = survivorship bias, historical "
                        "downloads, not point-in-time); never execution, valuation or recommendation"),
}


class PanelRefused(ValueError):
    """The requested data may not be used for this purpose; ``reasons`` say why."""

    def __init__(self, message: str, reasons: dict[str, list[str]] | None = None):
        super().__init__(message)
        self.reasons = reasons or {}


@dataclass(frozen=True)
class ResearchPanel:
    origin: str
    close: pd.DataFrame
    withheld: pd.DataFrame
    volume: pd.DataFrame | None = None
    knowledge: dict[str, str] = field(default_factory=dict)
    provenance: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.origin not in ORIGINS:
            raise ValueError(f"unknown panel origin {self.origin!r}")
        idx = self.close.index
        if not idx.is_monotonic_increasing or not idx.is_unique:
            raise ValueError("panel sessions must be sorted and unique")
        if not self.withheld.index.equals(idx) or list(self.withheld.columns) != list(self.close.columns):
            raise ValueError("withheld must have the close panel's shape")
        if self.volume is not None and (not self.volume.index.equals(idx) or
                                        list(self.volume.columns) != list(self.close.columns)):
            raise ValueError("volume must have the close panel's shape")
        vals = self.close.to_numpy(dtype=float)
        if np.any(vals[np.isfinite(vals)] <= 0) or np.any(np.isinf(vals)):
            raise ValueError("closes must be positive and finite where present")

    # ------------------------------------------------------------------ identity
    @property
    def label(self) -> str:
        return LABELS[self.origin]

    @property
    def securities(self) -> list[str]:
        return [str(c) for c in self.close.columns]

    @property
    def sessions(self) -> list[date]:
        return [pd.Timestamp(d).date() for d in self.close.index]

    def digest(self) -> str:
        """Content hash of everything an engine may read (values to 12 significant digits, masks, origin, provenance)."""
        def cells(df: pd.DataFrame | None) -> Any:
            if df is None:
                return None
            return [[None if (isinstance(v, float) and math.isnan(v)) else (format(float(v), ".12g") if not
                     isinstance(v, (bool, np.bool_)) else bool(v)) for v in row] for row in df.to_numpy(dtype=object)]
        prov = self.provenance
        if isinstance(prov.get("series"), dict):
            # identity is the actual inputs, not how they were chosen: per-security "pinned" is described, never hashed
            prov = {**prov, "series": {k: {f: v for f, v in e.items() if f != "pinned"} for k, e in prov["series"].items()}}
        return content_hash({"version": PANEL_VERSION, "origin": self.origin, "sessions": [d.isoformat() for d in self.sessions],
                             "securities": self.securities, "close": cells(self.close), "withheld": cells(self.withheld),
                             "volume": cells(self.volume), "knowledge": self.knowledge, "provenance": prov})

    def describe(self) -> dict[str, Any]:
        r = self.returns()
        return {"version": PANEL_VERSION, "origin": self.origin, "label": self.label, "digest": self.digest(),
                "securities": self.securities, "first_session": self.sessions[0].isoformat() if len(self.sessions) else None,
                "last_session": self.sessions[-1].isoformat() if len(self.sessions) else None,
                "sessions": len(self.sessions), "observations": int(self.close.notna().sum().sum()),
                "withheld_returns": int(self.withheld.to_numpy(dtype=bool).sum()),
                "usable_returns": int(r.notna().sum().sum()), "knowledge": self.knowledge, "provenance": self.provenance}

    # ------------------------------------------------------------------ derived
    def returns(self) -> pd.DataFrame:
        """Simple close-to-close returns between adjacent calendar sessions; NaN across a gap, on a mask, or at the start."""
        c = self.close.astype(float)
        r = c / c.shift(1) - 1.0
        return r.mask(self.withheld.astype(bool))

    def log_returns(self) -> pd.DataFrame:
        c = self.close.astype(float)
        return np.log(c / c.shift(1)).mask(self.withheld.astype(bool))

    def valid_blocks(self, min_len: int = 1, columns: list[str] | None = None) -> list[tuple[int, int]]:
        """Maximal runs [start, end] (row positions, inclusive) where every selected column has a usable return."""
        r = self.returns()[columns] if columns else self.returns()
        ok = r.notna().all(axis=1).to_numpy()
        out, start = [], None
        for i, good in enumerate(ok):
            if good and start is None:
                start = i
            if (not good or i == len(ok) - 1) and start is not None:
                end = i if good else i - 1
                if end - start + 1 >= min_len:
                    out.append((start, end))
                start = None
        return out

    def subset(self, securities: list[str] | None = None, start: date | None = None, end: date | None = None
               ) -> "ResearchPanel":
        cols = securities or self.securities
        missing = [s for s in cols if s not in self.securities]
        if missing:
            raise ValueError(f"not in the panel: {missing}")
        rows = [(start is None or d >= start) and (end is None or d <= end) for d in self.sessions]

        def cut(df: pd.DataFrame | None) -> pd.DataFrame | None:
            return None if df is None else df.loc[rows, cols]
        prov = {**self.provenance, "subset": {"securities": cols, "start": start.isoformat() if start else None,
                                              "end": end.isoformat() if end else None}}
        return ResearchPanel(self.origin, cut(self.close), cut(self.withheld), cut(self.volume),
                             {k: v for k, v in self.knowledge.items() if k in cols}, prov)


def _frame(sessions: list[date], cols: list[str], data: np.ndarray) -> pd.DataFrame:
    return pd.DataFrame(data, index=pd.Index(sessions, name="session"), columns=cols)


# --------------------------------------------------------------------------------------------------- synthetic
def sun_thu_sessions(start: date, n: int) -> list[date]:
    out, d = [], start
    while len(out) < n:
        if d.weekday() not in (4, 5):
            out.append(d)
        d += timedelta(days=1)
    return out


def synthetic_panel(*, seed: int, n_assets: int = 8, n_sessions: int = 500, start: date = date(2024, 1, 7),
                    drift_ann: float = 0.08, vol_ann: float = 0.30, corr: float = 0.3, momentum: float = 0.0,
                    pairs: int = 0, pair_half_life: float = 15.0, jump_prob: float = 0.0, missing_prob: float = 0.0,
                    mask_prob: float = 0.0) -> ResearchPanel:
    """A seeded, labelled synthetic panel. ``momentum`` in [0, 1) adds persistence to each asset's returns, ``pairs``
    turns asset pairs (0,1), (2,3), ... into cointegrated pairs with an OU log-spread of the given half-life,
    ``missing_prob`` blanks observations (gaps), ``mask_prob`` withholds returns (as an event mask would), ``jump_prob``
    adds rare jumps. Deterministic for the same arguments."""
    if n_assets < 1 or n_sessions < 3:
        raise ValueError("need at least one asset and three sessions")
    if not -0.99 < corr < 0.999:
        raise ValueError("corr must be in (-0.99, 0.999)")
    if not 0 <= momentum < 1:
        raise ValueError("momentum must be in [0, 1)")
    if pairs * 2 > n_assets:
        raise ValueError("pairs needs two assets each")
    rng = np.random.default_rng(seed)
    sessions = sun_thu_sessions(start, n_sessions)
    ppy = 252
    mu, sig = drift_ann / ppy, vol_ann / math.sqrt(ppy)
    cov = np.full((n_assets, n_assets), corr) + np.eye(n_assets) * (1 - corr)
    shocks = rng.multivariate_normal(np.zeros(n_assets), cov, size=n_sessions) * sig
    if momentum:
        trend = np.zeros(n_assets)
        for t in range(n_sessions):
            trend = momentum * trend + shocks[t] * (1 - momentum)
            shocks[t] = shocks[t] + trend
    if jump_prob:
        jumps = rng.random((n_sessions, n_assets)) < jump_prob
        shocks = shocks + jumps * rng.normal(0, 0.08, (n_sessions, n_assets))
    logp = np.log(rng.uniform(10, 60, n_assets)) + np.cumsum(mu - sig ** 2 / 2 + shocks, axis=0)
    phi = math.exp(-math.log(2) / pair_half_life) if pairs else 0.0
    betas = {}
    for k in range(pairs):
        a, b = 2 * k, 2 * k + 1
        beta = 0.8 + 0.4 * rng.random()
        spread = np.zeros(n_sessions)
        for t in range(1, n_sessions):
            spread[t] = phi * spread[t - 1] + rng.normal(0, sig * 0.6)
        logp[:, b] = math.log(rng.uniform(10, 60)) + beta * (logp[:, a] - logp[0, a]) + spread
        betas[f"SYN{a + 1:02d}/SYN{b + 1:02d}"] = round(beta, 6)
    close = np.exp(logp)
    if missing_prob:
        close[1:][rng.random((n_sessions - 1, n_assets)) < missing_prob] = np.nan
    withheld = np.zeros((n_sessions, n_assets), dtype=bool)
    if mask_prob:
        withheld[1:] = rng.random((n_sessions - 1, n_assets)) < mask_prob
    vol = np.round(rng.lognormal(11, 0.6, (n_sessions, n_assets)))
    cols = [f"SYN{i + 1:02d}" for i in range(n_assets)]
    gen = {"generator": "synthetic_panel/1", "seed": seed, "n_assets": n_assets, "n_sessions": n_sessions,
           "start": start.isoformat(), "drift_ann": drift_ann, "vol_ann": vol_ann, "corr": corr, "momentum": momentum,
           "pairs": pairs, "pair_half_life": pair_half_life, "jump_prob": jump_prob, "missing_prob": missing_prob,
           "mask_prob": mask_prob, "true_pair_betas": betas}
    return ResearchPanel("SYNTHETIC", _frame(sessions, cols, close), _frame(sessions, cols, withheld),
                         _frame(sessions, cols, np.where(np.isnan(close), np.nan, vol)),
                         {c: f"generated (seed {seed})" for c in cols}, gen)


# --------------------------------------------------------------------------------------------------- demo home
def demo_panel(store: Any, *, end: date | None = None) -> ResearchPanel:
    """Closes of the labelled DEMO dataset (``price_bars``, origin DEMO, latest recorded versions)."""
    from egxlab import contracts as C
    from egxlab.marketdata import bars_asof

    bars = bars_asof(store, None, knowledge="recorded", origins=[C.Origin.DEMO], end=end)
    if bars.empty:
        raise PanelRefused("no DEMO bars in this home (build the demo first: `egxlab --mode demo demo`)")
    from egxlab.staging.matrix import is_dividend, masked_sessions

    close = bars.pivot(index="session", columns="security_id", values="close").sort_index().astype(float)
    vol = bars.pivot(index="session", columns="security_id", values="volume").sort_index().astype(float)
    close.index.name = vol.index.name = "session"
    # the one mask policy of staging.matrix: the first session on or after each share-changing action, and
    # unexplained moves above its threshold (cash dividends are information only)
    acts = [a for a in store.query(C.CorporateAction) if a.origin == C.Origin.DEMO and a.ex_date is not None]
    withheld = pd.DataFrame(False, index=close.index, columns=close.columns)
    action_masks = []
    for sec in close.columns:
        col = close[sec].dropna()
        rows = [{"session": pd.Timestamp(d).date().isoformat(), "close": v} for d, v in col.items()]
        ev = {a.ex_date.isoformat() for a in acts
              if a.security_id == sec and not is_dividend({"event_kind": a.action_type.value})}
        m = masked_sessions(rows, ev)
        for d in m["event_ex_dates"] + m["unexplained_jumps"]:
            withheld.at[date.fromisoformat(d), sec] = True
        action_masks += [[sec, d] for d in m["event_ex_dates"]]
    rec = sorted([r.model_dump_json() for r in store.query(C.CorporateAction)] +
                 [r.model_dump_json() for r in store.query(C.MarketRuleVersion)])
    bar_meta = [list(map(str, r)) for r in store.conn.execute(
        "SELECT security_id, session, version, recorded_at, available_at FROM price_bars WHERE origin='DEMO' "
        "ORDER BY 1, 2, 3")]
    versions = [r[0] for r in store.conn.execute("SELECT payload FROM security_versions ORDER BY security_id, "
                                                 "valid_from, payload")]
    digest = content_hash({"records": rec, "bars": bar_meta, "versions": versions})
    return ResearchPanel("DEMO", close, withheld, vol.reindex_like(close), {c: "DEMO generation" for c in close.columns},
                         {"source": "price_bars origin DEMO", "end": end.isoformat() if end else None,
                          "store_digest": digest, "mask_policy": "staging.matrix masked_sessions on DEMO actions",
                          "action_masks": sorted(action_masks)})


# --------------------------------------------------------------------------------------------------- staged research
_EARLIEST = datetime.min.replace(tzinfo=timezone.utc)      # sort key only for an unknown fetch time


def _utc(text: Any) -> datetime | None:
    """A recorded fetch time as an aware UTC instant (naive = UTC); None when missing or unreadable."""
    try:
        d = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
        return d.replace(tzinfo=timezone.utc) if d.tzinfo is None else d.astimezone(timezone.utc)
    except (ValueError, OverflowError):
        return None


def staged_panel(store: Any, isins: list[str], *, now: datetime, series_ids: dict[str, str] | None = None,
                 extra_split_dates: dict[str, set[str]] | None = None,
                 extra_split_evidence: dict[str, Any] | None = None) -> ResearchPanel:
    """Real research-only histories for ``isins`` from a staging home, ONLY where the application's own matrix rates the
    ISIN's series ``SUITABLE_LIMITED`` for close-only research; anything else is refused with the matrix's reasons.
    Masks are the matrix's (provider events from every series of the ISIN and unexplained jumps) plus any package masks
    the series carries. The calendar is the configured EGX calendar between the first and last session, so a missing
    session is a gap, never an adjacency; an off-calendar label keeps its own row.

    Input selection (``staged-selection/1``): exactly one series per ISIN, never combined. ``series_ids`` pins an ISIN's
    series (it must exist, belong to that ISIN and be SUITABLE_LIMITED in this same matrix call; a pin for an ISIN not
    requested is refused). An unpinned ISIN takes the SUITABLE_LIMITED series with the greatest key (last_session, EGX
    source, n_rows, fetched_at as a UTC instant, series_id), so the choice never depends on store order. All chosen
    series must share currency EGP, one price_basis and basis_status EVENT_CONSISTENT, else the panel is refused. The
    panel provenance records the actual inputs (``series_ids``, per security capture, raw hash, fetch time, event
    selection and whether it was pinned)."""
    from egxlab.staging.core import EgxCalendar, bars_of
    from egxlab.staging.matrix import usage_matrix

    pins = dict(series_ids or {})
    if set(pins) - set(isins):
        raise PanelRefused(f"series pinned for ISINs not requested: {sorted(set(pins) - set(isins))}")
    cal = EgxCalendar.load()
    rows = usage_matrix(store, now=now, calendar=cal)
    payloads: dict[str, dict[str, Any]] = {}

    def payload_of(sid: str) -> dict[str, Any]:
        if sid not in payloads:
            payloads[sid] = json.loads(store.conn.execute("SELECT payload FROM staged_series WHERE series_id=?",
                                                          (sid,)).fetchone()[0])
        return payloads[sid]

    chosen, refused = {}, {}
    for isin in isins:
        cand = [r for r in rows if r["isin"] == isin and r.get("series_id")]
        if isin in pins:
            sid = pins[isin]
            r = next((x for x in rows if x.get("series_id") == sid), None)
            if r is None:
                refused[isin] = [f"pinned series {sid} does not exist"]
            elif r["isin"] != isin:
                refused[isin] = [f"pinned series {sid} belongs to {r['isin']}, not {isin}"]
            elif r["research_close_only"] != "SUITABLE_LIMITED":
                refused[isin] = [f"pinned series {sid} is not SUITABLE_LIMITED: "
                                 + "; ".join(r["reasons"].get("research_close_only", []))]
            else:
                chosen[isin] = r
            continue
        ok = [r for r in cand if r["research_close_only"] == "SUITABLE_LIMITED"]
        if not ok:
            refused[isin] = sorted({x for r in cand for x in r["reasons"].get("research_close_only", [])}) or ["no staged series"]
            continue
        ok.sort(key=lambda r: (r["last_session"] or "", r["source"] == "EGX_PUBLIC_BETA", r["n_rows"],
                               _utc(payload_of(r["series_id"]).get("fetched_at")) or _EARLIEST, r["series_id"]), reverse=True)
        chosen[isin] = ok[0]
    if refused:
        raise PanelRefused(f"close-only research is not permitted for {sorted(refused)}", refused)
    if not chosen:
        raise PanelRefused("no ISIN requested")
    for fld, want in (("currency", "EGP"), ("price_basis", None), ("basis_status", "EVENT_CONSISTENT")):
        seen = {str(r.get(fld)) for r in chosen.values()}
        if len(seen) > 1 or (want and seen != {want}):
            raise PanelRefused(f"the chosen series do not share one {fld} ({sorted(seen)}); series are never combined across "
                               "currencies, price bases or basis statuses")
    first = min(date.fromisoformat(r["first_session"]) for r in chosen.values())
    last = max(date.fromisoformat(r["last_session"]) for r in chosen.values())
    cols = list(chosen)
    bars = {isin: bars_of(store, r["series_id"]) for isin, r in chosen.items()}
    sessions = sorted(set(cal.sessions_between(first, last)) | {date.fromisoformat(b["session"]) for bs in bars.values()
                                                                   for b in bs})
    idx = pd.Index(sessions, name="session")
    close = pd.DataFrame(np.nan, index=idx, columns=cols)
    vol = close.copy()
    withheld = pd.DataFrame(False, index=idx, columns=cols)
    knowledge = {}
    prov = {"source": "staging home", "selection_policy": STAGED_SELECTION,
            "series_ids": {isin: r["series_id"] for isin, r in chosen.items()}, "series": {},
            "calendar_verification": cal.verification}
    if extra_split_dates is None and isinstance(extra_split_evidence, dict) and isinstance(extra_split_evidence.get("split_dates"), dict):
        extra_split_dates = {
            str(k).strip().upper(): {str(d).strip() for d in (vs or []) if isinstance(d, str) and d.strip()}
            for k, vs in extra_split_evidence["split_dates"].items()
            if isinstance(k, str)
        }
    used_split_dates: dict[str, list[str]] = {}
    for isin, r in chosen.items():
        payload = payload_of(r["series_id"])
        extra = set((payload.get("derivation") or {}).get("required_return_masks") or [])
        for b in bars[isin]:
            d = date.fromisoformat(b["session"])
            close.at[d, isin] = float(b["close"])
            vol.at[d, isin] = np.nan if b["volume"] is None else float(b["volume"])
        masks = set(r["masks"]["event_ex_dates"]) | set(r["masks"]["unexplained_jumps"]) | extra
        ext_masks: list[str] = []
        if extra_split_dates:
            sym_base = str(r.get("symbol") or "").strip().upper().split(".")[0]
            split_strs: set[str] = set()
            matched_keys: list[tuple[str, set[str]]] = []
            for key in dict.fromkeys(k for k in (isin, isin.upper(), sym_base) if k):
                if key in extra_split_dates and extra_split_dates[key]:
                    vals: set[str] = set()
                    for raw_x in extra_split_dates[key]:
                        ds = str(raw_x).strip()
                        if len(ds) != 10:
                            continue
                        try:
                            if date.fromisoformat(ds).isoformat() == ds:
                                vals.add(ds)
                        except ValueError:
                            continue
                    if vals:
                        split_strs |= vals
                        matched_keys.append((key, vals))
            applied_raw: list[str] = []
            for raw_sd in sorted(split_strs):
                sd = date.fromisoformat(raw_sd)
                if first <= sd <= last:
                    hit = next((sess for sess in withheld.index if sess >= sd), None)
                    if hit is not None:
                        ext_masks.append(hit.isoformat())
                        masks.add(hit.isoformat())
                        applied_raw.append(sd.isoformat())
            if applied_raw:
                for key, vals in matched_keys:
                    used = sorted(d for d in vals if d in applied_raw)
                    if used:
                        used_split_dates[key] = sorted(set(used_split_dates.get(key, [])) | set(used))
        for m in masks:
            d = date.fromisoformat(m)
            if d in withheld.index:
                withheld.at[d, isin] = True
        knowledge[isin] = str(payload.get("fetched_at"))
        sp = payload.get("provenance") or {}
        sel = sp.get("event_selection") or {}
        fetched = _utc(payload.get("fetched_at"))
        sec_prov = {"series_id": r["series_id"], "source": r["source"], "symbol": r["symbol"],
                    "masks": sorted(masks), "conditions": r.get("conditions", []),
                    "capture_id": sp.get("capture_id"), "raw_sha256": payload.get("raw_sha256"),
                    "fetched_at_utc": fetched and fetched.isoformat(), "pinned": isin in pins,
                    "event_selection": {k: sel.get(k) for k in
                                        ("policy", "status", "selected_capture_id", "selected_raw_sha256")}}
        if ext_masks:
            sec_prov["external_split_masks"] = sorted(set(ext_masks))
        prov["series"][isin] = sec_prov
    if used_split_dates:
        ev_base = extra_split_evidence if isinstance(extra_split_evidence, dict) else {}
        prov["external_split_evidence"] = {
            "source": str(ev_base.get("source") or "external_split_dates"),
            "sha256": ev_base.get("sha256"),
            "fetched_at_utc": ev_base.get("fetched_at_utc"),
            "split_dates": {k: used_split_dates[k] for k in sorted(used_split_dates)},
        }
    return ResearchPanel("STAGED_RESEARCH", close, withheld.astype(bool), vol, knowledge, prov)


__all__ = ["ResearchPanel", "PanelRefused", "synthetic_panel", "demo_panel", "staged_panel", "sun_thu_sessions",
           "PANEL_VERSION", "STAGED_SELECTION", "LABELS"]
