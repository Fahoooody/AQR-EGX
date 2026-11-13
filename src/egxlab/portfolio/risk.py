"""Risk profiles and deterministic per-security risk assessment.

Stock risk and forecast confidence are reported separately. Risk covers volatility,
downside, liquidity and exit days, concentration, event exposure and data quality. A
profile changes limits and vetoes. It never changes the measured numbers.
"""
from __future__ import annotations

import math
import tomllib
from datetime import date
from decimal import Decimal
from pathlib import Path

import numpy as np
import pandas as pd

from egxlab import contracts as C
from egxlab.config import ROOT
from egxlab.contracts import content_hash


def load_profiles(path: Path | None = None) -> dict[str, C.RiskProfile]:
    raw = tomllib.loads((path or ROOT / "config" / "risk_profiles.toml").read_text(encoding="utf-8"))
    out: dict[str, C.RiskProfile] = {}
    for p in raw["profile"]:
        prof = C.RiskProfile(**p)
        key = prof.profile_id
        if key not in out or int(prof.version) > int(out[key].version):
            out[key] = prof
    return out


def assess_security(*, security_id: str, as_of: date, closes: pd.Series, volumes: pd.Series, values: pd.Series,
                    position_shares: Decimal, portfolio_value: Decimal | None, profile: C.RiskProfile,
                    events: list[str], data_flags: list[str], origin: C.Origin) -> C.RiskAssessment:
    """``closes``/``volumes``/``values`` are this security's series up to and including ``as_of`` (no future rows)."""
    closes = closes.dropna()
    vol_ann = downside = None
    if len(closes) >= 21:
        lr = np.log(closes).diff().dropna().tail(60)
        vol_ann = float(lr.std(ddof=1) * math.sqrt(250)) if len(lr) > 5 else None
        r20 = (np.log(closes).diff(20)).dropna()
        if len(r20) >= 40:
            downside = float(np.expm1(np.quantile(r20, 0.05)))
    adv_shares = float(volumes.tail(20).fillna(0).mean()) if len(volumes) else 0.0
    days_to_exit = None
    if position_shares > 0:
        cap = float(profile.max_participation_adv) * adv_shares
        days_to_exit = None if cap <= 0 else float(position_shares) / cap  # no volume -> vetoed below
    conc = None
    if portfolio_value and portfolio_value > 0 and len(closes):
        conc = float(position_shares) * float(closes.iloc[-1]) / float(portfolio_value)

    vetoes: list[str] = []
    if days_to_exit is not None and days_to_exit > float(profile.max_days_to_exit):
        vetoes.append(f"exit would take {days_to_exit:.1f} sessions at {profile.max_participation_adv} of ADV (> {profile.max_days_to_exit})")
    if len(volumes.dropna()) == 0:
        vetoes.append("liquidity unknown: no volume data")       # unknown is not the same as zero
    elif adv_shares <= 0:
        vetoes.append("no traded volume in last 20 sessions")
    if conc is not None and conc > float(profile.max_weight_per_name) * 1.25:
        vetoes.append(f"concentration {conc:.1%} above profile limit {profile.max_weight_per_name}")
    if any(f.startswith(("STALE", "IDENTITY", "QUARANTINE")) for f in data_flags):
        vetoes.append("data quality: " + ", ".join(f for f in data_flags if f.startswith(("STALE", "IDENTITY", "QUARANTINE"))))

    level = "UNKNOWN"
    if vol_ann is not None:
        level = "LOW" if vol_ann < 0.25 else "MEDIUM" if vol_ann < 0.45 else "HIGH"
        if vetoes or (downside is not None and downside < -0.20):
            level = "HIGH"
    aid = "risk_" + content_hash([
        security_id, as_of.isoformat(), profile.profile_id, profile.version,
        float(position_shares), vol_ann, downside, days_to_exit, conc,
        events, data_flags, vetoes, level, origin.value,
    ])[:20]
    return C.RiskAssessment(assessment_id=aid, as_of_session=as_of, security_id=security_id, volatility_ann=vol_ann,
                            downside_q05_20d=downside, liquidity_days_to_exit=days_to_exit, concentration_weight=conc,
                            event_exposure=events, data_quality_flags=data_flags, vetoes=vetoes, risk_level=level, origin=origin)
