"""Versioned research datasets (``ml-dataset/2``): causal features and dated direction labels, counted in sessions.

Rows are (security, session t). Everything is measured on the exchange session calendar of the source (the sessions on
which any security of the source has a bar), never by counting a security's own rows:

* **Features** use only sessions t-20 .. t of that security. The window must be complete: a missing session (e.g. a
  suspension), a bar with no trade (volume 0), an invalid value or a corporate action inside it excludes the row with
  that reason. Gaps are never bridged.
* **Label** ``up_after_h``: 1 if close(t + h) > close(t), else 0, with t + h the h-th later exchange session. The label
  window t .. t + h must be complete in the same way. A row whose t + h is beyond the data is an unlabelled tail row:
  unknown outcomes are never turned into a class. Each label records its end session and when the last bar of its
  window became known (``label_available_at``, on the dataset's knowledge clock), so training uses only outcomes known
  at its cutoff.
* **Corporate actions:** prices are as traded (unadjusted), so a window containing an action of the security (split,
  bonus, reverse split, dividend, rights, delisting) is excluded: its treatment is not modelled here. A rename does not
  change the stable security id.
* **Holdout:** the last ``holdout_fraction`` of labelled feature sessions, declared when the dataset is built.

A dataset is immutable: its id hashes its rows, definitions, holdout and source; a different build is a new id."""
from __future__ import annotations

import hashlib
import io
import math
from datetime import date, datetime, timezone
from typing import Any, Sequence

import numpy as np
import pandas as pd

from egxlab import contracts as C
from egxlab.contracts import content_hash

DATASET_VERSION = "ml-dataset/2"
LOOKBACK = 20
FEATURES: dict[str, str] = {
    "ret_1": "close(t) / close(t-1) - 1",
    "ret_5": "close(t) / close(t-5) - 1",
    "ret_20": "close(t) / close(t-20) - 1",
    "vol_20": "sample standard deviation (ddof 1) of the 20 daily log returns ending at t",
    "volume_ratio_20": "volume(t) / mean volume of the 20 sessions before t",
}
LABEL_ID = "up_after_h"
LABELLED, TAIL = "LABELLED", "UNLABELLED_TAIL"
ACTION_TYPES = (C.CorporateActionType.STOCK_SPLIT, C.CorporateActionType.BONUS_SHARES,
                C.CorporateActionType.REVERSE_SPLIT, C.CorporateActionType.CASH_DIVIDEND,
                C.CorporateActionType.RIGHTS_ISSUE, C.CorporateActionType.DELISTING)
COLUMNS = ["security_id", "session", "feature_available_at", *FEATURES, LABEL_ID, "label_end", "label_available_at",
           "label_status"]


def _day(s: Any) -> date:
    return s if isinstance(s, date) and not isinstance(s, datetime) else pd.Timestamp(s).date()


def _utc(x: Any) -> datetime | None:
    if x is None or x is pd.NaT or (isinstance(x, float) and math.isnan(x)) or x == "":
        return None
    t = pd.Timestamp(x)
    return (t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")).to_pydatetime()


def build_rows(bars: pd.DataFrame, actions: Sequence[C.CorporateAction], *, horizon: int,
               knowledge: str) -> tuple[pd.DataFrame, dict[str, int]]:
    """The dataset rows and the count of each exclusion reason. ``bars``: one row per (security_id, session) with close,
    volume and the ``available_at`` / ``recorded_at`` times; ``knowledge`` picks which of the two clocks dates rows."""
    if horizon < 1:
        raise ValueError("horizon must be at least one session")
    if knowledge not in ("available", "recorded"):
        raise ValueError(f"unknown knowledge clock {knowledge!r}")
    clock = "available_at" if knowledge == "available" else "recorded_at"
    excl: dict[str, int] = {}

    def count(reason: str, n: int = 1) -> None:
        excl[reason] = excl.get(reason, 0) + n

    df = bars[["security_id", "session", "close", "volume", clock]].copy()
    df["session"] = [_day(s) for s in df["session"]]
    calendar = sorted(set(df["session"]))
    pos = {s: i for i, s in enumerate(calendar)}
    dup = df.duplicated(["security_id", "session"], keep=False)
    if dup.any():                                  # never pick one of two conflicting observations
        count("DUPLICATE_ROW", int(dup.sum()))
        df = df[~dup]
    close = pd.to_numeric(df["close"], errors="coerce")
    vol = pd.to_numeric(df["volume"], errors="coerce")
    known = pd.Series([_utc(v) for v in df[clock]], index=df.index, dtype=object)
    bad = (close.isna() | ~np.isfinite(close.astype(float)) | (close <= 0) | vol.isna()
           | ~np.isfinite(vol.astype(float)) | (vol < 0) | known.isna())      # +-inf and NaN are never a price or volume
    if bad.any():
        count("INVALID_VALUE", int(bad.sum()))
        df, close, vol, known = df[~bad], close[~bad], vol[~bad], known[~bad]
    acts: dict[str, list[date]] = {}
    for a in actions:
        if a.action_type in ACTION_TYPES and a.ex_date is not None:
            acts.setdefault(a.security_id, []).append(a.ex_date)

    rows = []
    for sec in sorted(set(df["security_id"])):
        m = (df["security_id"] == sec).to_numpy()
        days = list(df["session"][m])
        cl = dict(zip(days, close[m].astype(float)))
        vo = dict(zip(days, vol[m].astype(float)))
        kn = dict(zip(days, known[m]))
        ex = acts.get(sec, [])

        def problem(lo: int, hi: int) -> str | None:
            """Why exchange sessions lo..hi (inclusive) cannot be used for this security, or None."""
            if lo < 0:
                return "INSUFFICIENT_HISTORY"
            for k in range(lo, hi + 1):
                s = calendar[k]
                if s not in cl:
                    return "MISSING_SESSION_IN_WINDOW"
                if vo[s] <= 0:
                    return "NO_TRADE_IN_WINDOW"
            if any(calendar[lo] < d <= calendar[hi] for d in ex):
                return "CORPORATE_ACTION_IN_WINDOW"
            return None

        for s in sorted(cl):
            i = pos[s]
            why = problem(i - LOOKBACK, i)
            if why:
                count(why)
                continue
            win = [calendar[k] for k in range(i - LOOKBACK, i + 1)]
            c = np.array([cl[d] for d in win])
            prior = float(np.mean([vo[d] for d in win[:-1]]))
            feats = {"ret_1": c[-1] / c[-2] - 1, "ret_5": c[-1] / c[-6] - 1, "ret_20": c[-1] / c[0] - 1,
                     "vol_20": np.std(np.diff(np.log(c)), ddof=1), "volume_ratio_20": vo[s] / prior}
            feats = {k: float(v) for k, v in feats.items()}
            if not all(math.isfinite(v) for v in feats.values()):
                count("INVALID_VALUE")
                continue
            row = {"security_id": sec, "session": s, "feature_available_at": max(kn[d] for d in win), **feats,
                   LABEL_ID: None, "label_end": None, "label_available_at": None, "label_status": TAIL}
            j = i + horizon
            if j < len(calendar):
                why = problem(i, j)
                if why:
                    row["label_status"] = f"EXCLUDED_{why}"
                else:
                    end = calendar[j]
                    row.update({LABEL_ID: int(cl[end] > cl[s]), "label_end": end,
                                "label_available_at": max(kn[calendar[k]] for k in range(i, j + 1)),
                                "label_status": LABELLED})
            rows.append(row)
    out = pd.DataFrame(rows, columns=COLUMNS)
    out[LABEL_ID] = out[LABEL_ID].astype("Int64")
    if len(out):
        out = out.sort_values(["session", "security_id"], kind="mergesort").reset_index(drop=True)
    for status, n in sorted(out["label_status"].value_counts().items()):
        if status != LABELLED:
            count(f"LABEL_{status}", int(n))
    return out, dict(sorted(excl.items()))


def holdout_start(rows: pd.DataFrame, fraction: float) -> date:
    """First session of the declared final holdout: the last ``fraction`` of labelled feature sessions."""
    if not 0.05 <= fraction <= 0.5:
        raise ValueError("holdout_fraction must be between 0.05 and 0.5")
    sessions = sorted(set(rows.loc[rows["label_status"] == LABELLED, "session"]))
    if len(sessions) < 10:
        raise ValueError(f"only {len(sessions)} labelled sessions: too few to declare a holdout")
    return sessions[int(len(sessions) * (1 - fraction))]


def _cell(v: Any) -> str:
    if v is None or v is pd.NaT or v is pd.NA or (isinstance(v, float) and math.isnan(v)):
        return ""
    if isinstance(v, (float, np.floating)):
        return repr(float(v))
    if isinstance(v, (int, np.integer)):
        return str(int(v))
    if isinstance(v, datetime):
        return v.astimezone(timezone.utc).isoformat()
    if isinstance(v, date):
        return v.isoformat()
    return str(v)


def to_csv_bytes(rows: pd.DataFrame) -> bytes:
    """Deterministic CSV of the rows (repr floats, ISO dates and UTC times): the bytes the dataset id hashes."""
    buf = io.StringIO()
    buf.write(",".join(COLUMNS) + "\n")
    for rec in rows[COLUMNS].itertuples(index=False, name=None):
        buf.write(",".join(_cell(v) for v in rec) + "\n")
    return buf.getvalue().encode("utf-8")


def from_csv_bytes(data: bytes) -> pd.DataFrame:
    """The rows back from their stored bytes (types restored; no value is recomputed)."""
    df = pd.read_csv(io.BytesIO(data), dtype=str, keep_default_na=False)
    out = pd.DataFrame({"security_id": df["security_id"], "session": [date.fromisoformat(x) for x in df["session"]],
                        "feature_available_at": [_utc(x) for x in df["feature_available_at"]]})
    for f in FEATURES:
        out[f] = df[f].astype(float)
    out[LABEL_ID] = pd.array([int(x) if x else None for x in df[LABEL_ID]], dtype="Int64")
    out["label_end"] = [date.fromisoformat(x) if x else None for x in df["label_end"]]
    out["label_available_at"] = [_utc(x) for x in df["label_available_at"]]
    out["label_status"] = df["label_status"]
    return out[COLUMNS]


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def definitions(horizon: int) -> dict[str, Any]:
    """The feature and label definitions a dataset (and every run on it) is bound to."""
    return {"version": DATASET_VERSION, "lookback_sessions": LOOKBACK,
            "features": [{"id": k, "definition": v} for k, v in FEATURES.items()],
            "label": {"id": LABEL_ID, "horizon_sessions": horizon,
                      "definition": f"1 if close(t + {horizon} exchange sessions) > close(t), else 0; outcomes not yet "
                                    f"known are {TAIL}, never a class"},
            "calendar": "exchange sessions = sessions on which any security of the source has a bar",
            "exclusions": "missing session, no trade (volume 0), invalid or non-finite value, duplicate row or a corporate action in "
                          "a feature or label window; gaps are never bridged",
            "actions": [a.value for a in ACTION_TYPES]}


def dataset_id(rows_sha256: str, defs: dict[str, Any], hold: date, source: dict[str, Any]) -> str:
    return "mld_" + content_hash({"rows_sha256": rows_sha256, "definitions": defs, "holdout_start": hold.isoformat(),
                                  "source": source})[:20]


__all__ = ["DATASET_VERSION", "FEATURES", "LABEL_ID", "LABELLED", "TAIL", "LOOKBACK", "COLUMNS", "build_rows",
           "holdout_start", "to_csv_bytes", "from_csv_bytes", "sha256", "definitions", "dataset_id"]
