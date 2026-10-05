"""Deterministic DEMO dataset: ~8 clearly fake securities and a synthetic price history.

Everything written here is ``Origin.DEMO`` (rules are ``Origin.FIXTURE``) and must never be mixed
with real evidence. The same ``seed``/``sessions`` always yields identical records (see
``DemoSummary.digest``, computed from the generated records, not from database clocks).

Built-in situations (indices scale with ``sessions``; defaults for 420):
* FXC renamed mid-sample (same security_id, new ticker FXCN / new names);
* FXD delisted (history stays resolvable, leaves the universe);
* FXE 2-for-1 split (raw quoted prices roughly halve at the ex-date);
* FXF cash dividend (raw price drops by the dividend at the ex-date);
* FXG suspended for 5 sessions (no bars; SUSPENDED version);
* FXH illiquid (many zero-volume sessions, no trade price movement on them);
* calendar skips Friday/Saturday plus two fake holiday gaps.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from egxlab import contracts as C
from egxlab.contracts import content_hash
from egxlab.db.store import Store
from egxlab.identity import master
from egxlab.marketdata import Bar, put_bars

CAIRO = ZoneInfo("Africa/Cairo")
DEMO_START = date(2024, 1, 7)                       # a Sunday
DEMO_HOLIDAYS = (date(2024, 4, 10), date(2024, 10, 6))   # fake holiday gaps (Wed, Sun)
DEMO_FETCHED_AT = datetime(2026, 1, 1, tzinfo=timezone.utc)
DEMO_NOTE = "DEMO data generated locally; not real market data"
RULE_NOTE = "demo assumption, not verified EGX rule"
Q = Decimal("0.01")

# ticker, name_en, name_ar, sector, start price, daily sigma, mean daily volume (shares)
_SECS = [
    ("FXA", "Fixture Alpha Bank", "بنك ألفا التجريبي", "Banks", 40.0, 0.014, 400_000),
    ("FXB", "Fixture Beta Cement", "أسمنت بيتا التجريبية", "Building Materials", 22.0, 0.018, 250_000),
    ("FXC", "Fixture Gamma Telecom", "جاما للاتصالات التجريبية", "Telecom", 15.0, 0.016, 600_000),
    ("FXD", "Fixture Delta Foods", "دلتا للأغذية التجريبية", "Food", 9.0, 0.022, 300_000),
    ("FXE", "Fixture Epsilon Steel", "إبسيلون للصلب التجريبية", "Basic Resources", 60.0, 0.02, 150_000),
    ("FXF", "Fixture Phi Real Estate", "فاي للتطوير العقاري التجريبية", "Real Estate", 12.0, 0.019, 500_000),
    ("FXG", "Fixture Gizmo Logistics", "جيزمو للنقل التجريبية", "Logistics", 7.5, 0.021, 200_000),
    ("FXH", "Fixture Hera Pharma", "هيرا للأدوية التجريبية", "Healthcare", 3.2, 0.03, 8_000),
]


@dataclass(frozen=True)
class DemoSummary:
    seed: int
    sessions: int
    first_session: date
    last_session: date
    security_ids: tuple[str, ...]
    events: dict[str, str]
    digest: str
    counts: dict[str, int] = field(default_factory=dict)


def demo_calendar(n: int) -> list[date]:
    out: list[date] = []
    d = DEMO_START
    while len(out) < n:
        if d.weekday() not in (4, 5) and d not in DEMO_HOLIDAYS:   # Fri/Sat weekend
            out.append(d)
        d += timedelta(days=1)
    return out


def _q(x: float) -> Decimal:
    return max(Q, Decimal(f"{x:.2f}"))


def sec_id(ticker: str) -> str:
    return f"DEMO-{ticker}"


def _cairo_dt(d: date, h: int = 15, m: int = 0) -> datetime:
    return datetime.combine(d, time(h, m), tzinfo=CAIRO)


def build_demo(store: Store, seed: int = 7, sessions: int = 420) -> DemoSummary:
    if sessions < 60:
        raise ValueError("demo needs at least 60 sessions")
    cal = demo_calendar(sessions)
    n = len(cal)
    i_rename, i_delist, i_split, i_div = int(n * 0.50), int(n * 0.75), int(n * 0.45), int(n * 0.60)
    i_susp = int(n * 0.30)
    susp_len = 5
    div_amount = Decimal("0.50")

    # ---- identity versions (generated, then written) -------------------------------------------
    versions = [C.SecurityVersion(
        security_id=sec_id(t), valid_from=cal[0], ticker=t, isin=f"ZZDEMO{k + 1:06d}", name_en=en, name_ar=ar,
        issuer_id=f"ISS-DEMO-{t}", sector=sec, origin=C.Origin.DEMO) for k, (t, en, ar, sec, *_r) in enumerate(_SECS)]

    # ---- price paths ----------------------------------------------------------------------------
    bars_by_session: dict[date, list[Bar]] = {d: [] for d in cal}
    for k, (t, _en, _ar, _sec, p0, sigma, vol0) in enumerate(_SECS):
        rng = random.Random(f"{seed}:{t}")
        level = p0                                   # "economic" level; raw = level * share_factor
        prev_close = _q(p0)
        for i, d in enumerate(cal):
            ret = rng.gauss(0.0002, sigma)
            gap = rng.gauss(0.0, sigma * 0.3)
            wick_h, wick_l = abs(rng.gauss(0, 0.004)), abs(rng.gauss(0, 0.004))
            vol_draw = rng.lognormvariate(0.0, 0.5)
            zero_draw = rng.random()
            level = max(0.5, level * math.exp(ret))
            if t == "FXF" and i == i_div:
                level = max(0.5, level - float(div_amount))
            factor = 0.5 if (t == "FXE" and i >= i_split) else 1.0
            if t == "FXD" and i >= i_delist:
                continue
            if t == "FXG" and i_susp <= i < i_susp + susp_len:
                continue
            raw_close = _q(level * factor)
            if t == "FXH" and zero_draw < 0.55:     # illiquid: no trade, quote carried at last close
                bars_by_session[d].append(Bar(sec_id(t), d, prev_close, prev_close, prev_close, prev_close, Decimal(0),
                                              Decimal("0.00"), 0))
                continue
            o = _q(float(prev_close) * math.exp(gap)) if i > 0 else raw_close
            if i == i_split and t == "FXE":
                o = _q(float(prev_close) * 0.5 * math.exp(gap))
            hi = max(o, raw_close, _q(max(float(o), float(raw_close)) * (1 + wick_h)))
            lo = min(o, raw_close, _q(min(float(o), float(raw_close)) * (1 - wick_l)))
            vol = Decimal(int(vol0 * vol_draw))
            bars_by_session[d].append(Bar(sec_id(t), d, o, hi, lo, raw_close, vol, (raw_close * vol).quantize(Q),
                                          int(vol) // 500 if vol else 0))
            prev_close = raw_close

    # ---- corporate actions & rules -------------------------------------------------------------
    def ann(i: int) -> datetime:
        return _cairo_dt(cal[max(0, i - 10)], 9, 0)

    actions = [
        C.CorporateAction(action_id="ca_demo_FXE_split", security_id=sec_id("FXE"), action_type=C.CorporateActionType.STOCK_SPLIT,
                          origin=C.Origin.DEMO, announced_at=ann(i_split), ex_date=cal[i_split], ratio_new=Decimal(2), ratio_old=Decimal(1)),
        C.CorporateAction(action_id="ca_demo_FXF_div", security_id=sec_id("FXF"), action_type=C.CorporateActionType.CASH_DIVIDEND,
                          origin=C.Origin.DEMO, announced_at=ann(i_div), ex_date=cal[i_div], record_date=cal[i_div + 1],
                          payment_date=cal[min(n - 1, i_div + 10)], cash_per_share=div_amount),
        C.CorporateAction(action_id="ca_demo_FXD_delist", security_id=sec_id("FXD"), action_type=C.CorporateActionType.DELISTING,
                          origin=C.Origin.DEMO, announced_at=ann(i_delist), ex_date=cal[i_delist]),
        C.CorporateAction(action_id="ca_demo_FXC_rename", security_id=sec_id("FXC"), action_type=C.CorporateActionType.RENAME,
                          origin=C.Origin.DEMO, announced_at=ann(i_rename), ex_date=cal[i_rename]),
    ]
    r0 = cal[0]

    def rule(rid: str, rt: C.RuleType, value: dict, scope: str = "EGX") -> C.MarketRuleVersion:
        return C.MarketRuleVersion(rule_id=rid, rule_type=rt, scope=scope, value=value, effective_from=r0, origin=C.Origin.FIXTURE,
                                   notes=RULE_NOTE)

    rules = [
        rule("rule_demo_settlement_v1", C.RuleType.SETTLEMENT_LAG_SESSIONS, {"sessions": 2}),
        rule("rule_demo_commission_v1", C.RuleType.COMMISSION, {"rate": "0.0015", "min": "5"}),
        rule("rule_demo_exchange_fee_v1", C.RuleType.EXCHANGE_FEE, {"rate": "0.0002"}),
        rule("rule_demo_tax_v1", C.RuleType.TAX, {"buy_rate": "0", "sell_rate": "0.0005"}),
        rule("rule_demo_tick_v1", C.RuleType.TICK_SIZE, {"bands": [["1000000000", "0.01"]]}),
        rule("rule_demo_lot_v1", C.RuleType.LOT_SIZE, {"lot": 1}),
        rule("rule_demo_participation_v1", C.RuleType.MAX_PARTICIPATION, {"cap": "0.10"}, scope="sim"),
        rule("rule_demo_calendar_v1", C.RuleType.TRADING_CALENDAR,
             {"weekend": ["FRI", "SAT"], "holidays": [d.isoformat() for d in DEMO_HOLIDAYS], "first": cal[0].isoformat(), "last": cal[-1].isoformat()}),
    ]

    all_bars = [b for d in cal for b in bars_by_session[d]]
    digest = content_hash({
        "seed": seed, "sessions": n, "versions": [v.model_dump(mode="json") for v in versions],
        "bars": [[b.security_id, b.session.isoformat(), *(str(getattr(b, f)) for f in ("open", "high", "low", "close", "volume", "value_traded")), b.trades]
                 for b in all_bars],
        "actions": [a.model_dump(mode="json") for a in actions], "rules": [r.model_dump(mode="json") for r in rules]})

    # ---- write ----------------------------------------------------------------------------------
    obs = C.SourceObservation(
        observation_id=f"obs_demo_prices_s{seed}_n{n}", origin=C.Origin.DEMO, source_id="demo:generator",
        source_identity=f"EGX Quant Lab demo generator (seed {seed}, {n} sessions)", fetched_at=DEMO_FETCHED_AT,
        content_hash=digest, parser_version="demo/1", retention_basis="synthetic, locally generated", notes=DEMO_NOTE)
    fresh = not master.versions_for(store, versions[0].security_id)    # rebuilding into the same store is a no-op
    if fresh:
        for v in versions:
            master.add_version(store, v.model_copy(update={"observation_id": obs.observation_id}))
    with store.tx():
        store.put_observation(obs)
    for d in cal:
        if bars_by_session[d]:
            put_bars(store, bars_by_session[d], obs, available_at=_cairo_dt(d))
    if fresh:
        master.rename(store, sec_id("FXC"), cal[i_rename], ticker="FXCN", name_en="Fixture Gamma Digital",
                      name_ar="جاما الرقمية التجريبية", observation_id=obs.observation_id)
        master.delist(store, sec_id("FXD"), cal[i_delist], observation_id=obs.observation_id)
        master.set_status(store, sec_id("FXG"), cal[i_susp], C.ListingStatus.SUSPENDED)
        master.set_status(store, sec_id("FXG"), cal[i_susp + susp_len], C.ListingStatus.LISTED)
    for a in actions:
        store.put(a.model_copy(update={"observation_id": obs.observation_id}))
    for r in rules:
        store.put(r)

    events = {"rename": cal[i_rename].isoformat(), "delist": cal[i_delist].isoformat(), "split": cal[i_split].isoformat(),
              "dividend_ex": cal[i_div].isoformat(), "suspension_first": cal[i_susp].isoformat(),
              "suspension_resume": cal[i_susp + susp_len].isoformat()}
    return DemoSummary(seed, n, cal[0], cal[-1], tuple(sec_id(t[0]) for t in _SECS), events, digest,
                       {"bars": len(all_bars), "securities": len(versions), "actions": len(actions), "rules": len(rules)})
