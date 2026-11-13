"""Chronological validation for a stock panel.

All splitting is done on a sorted list of *trading sessions* (taken from data or a
dated calendar), never on weekday arithmetic. A fold assigns whole sessions to train
or test, so every security in the panel shares the same split (no cross-sectional
leakage through a session that is "train" for one stock and "test" for another).

Label convention: an observation at session index ``t`` with horizon ``h`` has the
label interval ``[t, t+h]`` (inclusive, in session indices) - it needs the close at
``t`` and at ``t+h``. Two intervals overlap if they share any session.

Rules applied to every fold:

* **maturity** - a training label is used only if ``t + h <= cutoff`` where
  ``cutoff`` is the last session known when the model is fitted. In walk-forward the
  cutoff is the session before the test block starts. A test label is scored only if
  ``t + h`` is a session that exists in ``sessions`` (otherwise it is immature).
* **purge** - drop training observations whose label interval overlaps the label
  interval of any test observation.
* **embargo** - drop training observations in the ``embargo`` sessions that follow
  the purge zone after a test block (only matters when training data lies *after* a
  test block, i.e. :func:`purged_kfold`; in walk-forward training is always earlier).
"""
from __future__ import annotations

import copy
from dataclasses import dataclass
from datetime import date, datetime
import hashlib
import itertools
from typing import Any, Callable, Protocol, Sequence

import numpy as np
import pandas as pd

from egxlab.contracts import canonical_json, utcnow


# ------------------------------------------------------------------------ folds
@dataclass(frozen=True)
class Fold:
    """One split. ``*_idx`` are session indices into the input ``sessions`` list."""

    fold: int
    train_idx: tuple[int, ...]
    test_idx: tuple[int, ...]
    purged_idx: tuple[int, ...]          # removed: label overlaps a test label / not mature at cutoff
    embargoed_idx: tuple[int, ...]       # removed: inside embargo after a test block
    immature_test_idx: tuple[int, ...]   # test sessions whose label end is beyond the data
    train_sessions: tuple[date, ...]
    test_sessions: tuple[date, ...]
    label_horizon: int
    training_cutoff: date | None         # last session known at fit time (walk-forward)

    def spec(self) -> dict[str, Any]:
        """JSON-able description for TrialRecord.split_spec."""
        return {
            "fold": self.fold, "label_horizon": self.label_horizon,
            "train": [self.train_sessions[0].isoformat(), self.train_sessions[-1].isoformat(), len(self.train_idx)]
            if self.train_idx else None,
            "test": [self.test_sessions[0].isoformat(), self.test_sessions[-1].isoformat(), len(self.test_idx)]
            if self.test_idx else None,
            "n_purged": len(self.purged_idx), "n_embargoed": len(self.embargoed_idx),
            "n_immature_test": len(self.immature_test_idx),
            "training_cutoff": self.training_cutoff.isoformat() if self.training_cutoff else None,
        }


def _check_sessions(sessions: Sequence[date]) -> list[date]:
    s = list(sessions)
    if any(b <= a for a, b in zip(s, s[1:])):
        raise ValueError("sessions must be strictly increasing (sorted, unique trading sessions)")
    return s


def _blocks(start: int, stop: int, n_folds: int) -> list[tuple[int, int]]:
    """Contiguous [a, b] (inclusive) blocks covering start..stop-1, sizes differ by <= 1."""
    if stop - start < n_folds:
        raise ValueError("not enough sessions for the requested number of folds")
    parts = np.array_split(np.arange(start, stop), n_folds)
    return [(int(p[0]), int(p[-1])) for p in parts]


def purged_walk_forward(sessions: Sequence[date], label_horizon: int, n_folds: int, embargo: int = 0,
                        min_train: int = 1) -> list[Fold]:
    """Expanding-window walk-forward over the whole panel.

    The first test block starts at session index ``min_train + label_horizon`` so the
    first fold has at least ``min_train`` mature training labels. The remaining
    sessions are cut into ``n_folds`` contiguous test blocks. For a test block starting
    at ``s`` the training cutoff is ``s - 1`` and training uses ``t`` with
    ``t + h <= s - 1`` (maturity == purge here). Earlier test blocks become training
    data for later folds (they are past by then). ``embargo`` is applied generically,
    but in walk-forward no training observation follows the fold's test block, so it
    removes nothing; it is accepted for a uniform split spec.
    """
    s = _check_sessions(sessions)
    h = int(label_horizon)
    if h < 0 or n_folds < 1 or min_train < 1 or embargo < 0:
        raise ValueError("label_horizon>=0, n_folds>=1, min_train>=1, embargo>=0 required")
    first = min_train + h
    folds: list[Fold] = []
    for k, (a, b) in enumerate(_blocks(first, len(s), n_folds)):
        test_all = range(a, b + 1)
        test = [t for t in test_all if t + h <= len(s) - 1]
        immature = [t for t in test_all if t + h > len(s) - 1]
        cutoff = a - 1
        cand = range(0, a)
        train = [t for t in cand if t + h <= cutoff]
        purged = [t for t in cand if t + h > cutoff]
        train, emb = _apply_embargo(train, [(a, b)], h, embargo)
        folds.append(_mk(k, s, train, test, purged, emb, immature, h, s[cutoff]))
    return folds


def purged_kfold(sessions: Sequence[date], label_horizon: int, n_folds: int, embargo: int = 0) -> list[Fold]:
    """Blocked k-fold (training on both sides of the test block) with purge + embargo.

    For diagnostics such as CSCV/CPCV only: training on data after the test block is
    *not* a deployable walk-forward. Purge removes training ``t`` with
    ``t <= e + h and t + h >= s`` for a test block ``[s, e]``; embargo then removes
    ``t`` in ``(e + h, e + h + embargo]``. Training labels must end inside the data.
    """
    s = _check_sessions(sessions)
    h = int(label_horizon)
    n = len(s)
    folds: list[Fold] = []
    for k, (a, b) in enumerate(_blocks(0, n, n_folds)):
        test = [t for t in range(a, b + 1) if t + h <= n - 1]
        immature = [t for t in range(a, b + 1) if t + h > n - 1]
        train, purged = [], []
        for t in range(n):
            if a <= t <= b:
                continue
            if (t <= b + h and t + h >= a) or t + h > n - 1:
                purged.append(t)
            else:
                train.append(t)
        train, emb = _apply_embargo(train, [(a, b)], h, embargo)
        folds.append(_mk(k, s, train, test, purged, emb, immature, h, None))
    return folds


def _apply_embargo(train: list[int], test_blocks: list[tuple[int, int]], h: int, embargo: int):
    if embargo <= 0:
        return train, []
    bad = set()
    for _, e in test_blocks:
        bad.update(range(e + h + 1, e + h + embargo + 1))
    return [t for t in train if t not in bad], sorted(t for t in train if t in bad)


def _mk(k, s, train, test, purged, emb, immature, h, cutoff) -> Fold:
    return Fold(k, tuple(train), tuple(test), tuple(purged), tuple(emb), tuple(immature),
                tuple(s[i] for i in train), tuple(s[i] for i in test), h, cutoff)


def rows_for_sessions(row_sessions: Sequence[date] | pd.Index, fold_sessions: Sequence[date]) -> np.ndarray:
    """Positional row indices of a long (session, security) panel whose session is in ``fold_sessions``."""
    keep = set(fold_sessions)
    return np.flatnonzero([d in keep for d in row_sessions])


# --------------------------------------------------------------------- holdout
@dataclass(frozen=True)
class HoldoutAccess:
    n: int
    who: str
    purpose: str
    at: datetime


class HoldoutGuard:
    """Holds the final holdout sessions; every read is logged and consumes independence.

    The sessions are only returned by :meth:`access`, which appends an audit entry
    (sequence number, caller, purpose, UTC time). After the first access the holdout is
    no longer an untouched sample; ``independence_consumed`` and ``access_count`` let
    TrialRecord.used_holdout and reports state that honestly.
    """

    def __init__(self, sessions: Sequence[date], clock: Callable[[], datetime] = utcnow):
        self.__sessions = tuple(sessions)
        self._clock = clock
        self._log: list[HoldoutAccess] = []

    def access(self, who: str, purpose: str) -> tuple[date, ...]:
        if not who or not purpose:
            raise ValueError("holdout access needs who and purpose")
        self._log.append(HoldoutAccess(len(self._log) + 1, who, purpose, self._clock()))
        return self.__sessions

    @property
    def n_sessions(self) -> int:
        return len(self.__sessions)

    @property
    def access_count(self) -> int:
        return len(self._log)

    @property
    def independence_consumed(self) -> bool:
        return bool(self._log)

    @property
    def log(self) -> tuple[HoldoutAccess, ...]:
        return tuple(self._log)

    def __repr__(self) -> str:  # never print the sessions themselves
        return f"HoldoutGuard(n_sessions={self.n_sessions}, access_count={self.access_count})"


def final_holdout(sessions: Sequence[date], n: int, clock: Callable[[], datetime] = utcnow
                  ) -> tuple[list[date], HoldoutGuard]:
    """Split off the last ``n`` sessions as a guarded final holdout.

    Returns ``(research_sessions, guard)``. Research splits run on ``research_sessions``
    only; because labels must end inside the session list they are given, no research
    label can reach into the holdout (``t + h`` beyond the research end is immature).
    """
    s = _check_sessions(sessions)
    if not 0 < n < len(s):
        raise ValueError("holdout size must be between 1 and len(sessions)-1")
    return s[:-n], HoldoutGuard(s[-n:], clock)


# --------------------------------------------------------- train-only transforms
class Transformer(Protocol):
    def fit(self, X: np.ndarray) -> "Transformer": ...
    def transform(self, X: np.ndarray) -> np.ndarray: ...


@dataclass
class Standardizer:
    """Column z-score; mean/std fitted on training rows only (NaN-aware, ddof=1)."""

    mean_: np.ndarray | None = None
    std_: np.ndarray | None = None

    def fit(self, X):
        X = np.asarray(X, dtype=float)
        self.mean_ = np.nanmean(X, axis=0)
        sd = np.nanstd(X, axis=0, ddof=1)
        self.std_ = np.where(sd > 0, sd, 1.0)
        return self

    def transform(self, X):
        return (np.asarray(X, dtype=float) - self.mean_) / self.std_

    def params(self) -> dict[str, list[float]]:
        return {"mean": self.mean_.tolist(), "std": self.std_.tolist()}


@dataclass
class Winsorizer:
    """Clip each column at train-fitted quantiles (default 1%/99%)."""

    lower_q: float = 0.01
    upper_q: float = 0.99
    lo_: np.ndarray | None = None
    hi_: np.ndarray | None = None

    def fit(self, X):
        X = np.asarray(X, dtype=float)
        self.lo_ = np.nanquantile(X, self.lower_q, axis=0)
        self.hi_ = np.nanquantile(X, self.upper_q, axis=0)
        return self

    def transform(self, X):
        return np.clip(np.asarray(X, dtype=float), self.lo_, self.hi_)

    def params(self) -> dict[str, list[float]]:
        return {"lo": self.lo_.tolist(), "hi": self.hi_.tolist()}


def fit_within_train(transformer: Transformer, X, train_idx, test_idx):
    """Fit ``transformer`` on ``X[train_idx]`` only and apply it to both parts.

    A deep copy is fitted, so a transformer object is never reused across folds.
    Returns ``(X_train_t, X_test_t, fitted)``. Raises if the index sets intersect.
    """
    tr, te = np.asarray(train_idx, dtype=int), np.asarray(test_idx, dtype=int)
    if np.intersect1d(tr, te).size:
        raise ValueError("train and test rows overlap")
    arr = X.to_numpy(dtype=float) if isinstance(X, (pd.DataFrame, pd.Series)) else np.asarray(X, dtype=float)
    fitted = copy.deepcopy(transformer).fit(arr[tr].copy())
    return fitted.transform(arr[tr]), fitted.transform(arr[te]), fitted


# ---------------------------------------------- mixed-horizon label-end guard & comparator
@dataclass(frozen=True)
class LabelEndAudit:
    """Result of checking training/test disjointness under explicit per-sample label ends."""

    overlaps: tuple[int, ...]
    safe_train_idx: tuple[int, ...]
    disjoint: bool


def _validate_label_ends(label_end_idx: Sequence[int], min_len: int) -> list[int]:
    ends = [int(x) for x in label_end_idx]
    if len(ends) < min_len:
        raise ValueError(f"label_end_idx length ({len(ends)}) is smaller than required session count ({min_len})")
    for i, e in enumerate(ends):
        if e < i:
            raise ValueError(f"label_end_idx[{i}] ({e}) cannot be before session index {i}")
    return ends


def check_label_end_disjointness(
    train_idx: Sequence[int],
    test_idx: Sequence[int],
    label_end_idx: Sequence[int],
    *,
    training_cutoff_idx: int | None = None,
) -> LabelEndAudit:
    """Verify and filter ``train_idx`` so every kept ``[t, label_end_idx[t]]`` is disjoint from test & post-cutoff data."""
    tr = [int(i) for i in train_idx]
    te = [int(i) for i in test_idx]
    max_req = max([*tr, *te, -1]) + 1
    ends = _validate_label_ends(label_end_idx, max_req)

    overlaps: list[int] = []
    safe: list[int] = []
    for t in tr:
        et = ends[t]
        hits_cutoff = training_cutoff_idx is not None and et > training_cutoff_idx
        hits_test = any(t <= ends[u] and et >= u for u in te)
        if hits_cutoff or hits_test:
            overlaps.append(t)
        else:
            safe.append(t)
    return LabelEndAudit(overlaps=tuple(overlaps), safe_train_idx=tuple(safe), disjoint=(len(overlaps) == 0))


def purged_walk_forward_label_ends(
    sessions: Sequence[date],
    label_end_idx: Sequence[int],
    n_folds: int,
    *,
    embargo: int = 0,
    min_train: int = 1,
) -> list[Fold]:
    """Expanding-window walk-forward supporting heterogeneous per-session ``label_end_idx`` horizons."""
    s = _check_sessions(sessions)
    ends = _validate_label_ends(label_end_idx, len(s))
    if len(ends) != len(s):
        raise ValueError(f"label_end_idx length ({len(ends)}) must equal len(sessions) ({len(s)})")
    if n_folds < 1 or min_train < 1 or embargo < 0:
        raise ValueError("n_folds>=1, min_train>=1, embargo>=0 required")

    first = next((a for a in range(1, len(s)) if sum(1 for t in range(a) if ends[t] <= a - 1) >= min_train), None)
    if first is None or len(s) - first < n_folds:
        raise ValueError("not enough mature training and test sessions for requested folds")

    max_h = max(ends[i] - i for i in range(len(s)))
    folds: list[Fold] = []
    for k, (a, b) in enumerate(_blocks(first, len(s), n_folds)):
        test_all = range(a, b + 1)
        test = [t for t in test_all if ends[t] <= len(s) - 1]
        immature = [t for t in test_all if ends[t] > len(s) - 1]
        cutoff = a - 1
        cand = range(0, a)
        train = [t for t in cand if ends[t] <= cutoff]
        purged = [t for t in cand if ends[t] > cutoff]
        folds.append(_mk(k, s, train, test, purged, [], immature, max_h, s[cutoff]))
    return folds


def combinatorial_purged_cv(
    sessions: Sequence[date],
    label_end_idx: Sequence[int],
    n_folds: int,
    n_test_folds: int = 2,
    *,
    embargo: int = 0,
) -> list[Fold]:
    """Combinatorial purged cross-validation (CPCV) over contiguous blocks with per-sample label-end purging."""
    s = _check_sessions(sessions)
    ends = _validate_label_ends(label_end_idx, len(s))
    if len(ends) != len(s):
        raise ValueError(f"label_end_idx length ({len(ends)}) must equal len(sessions) ({len(s)})")
    if not (0 < n_test_folds < n_folds) or embargo < 0:
        raise ValueError("0 < n_test_folds < n_folds and embargo >= 0 required")

    n = len(s)
    blocks = _blocks(0, n, n_folds)
    max_h = max(ends[i] - i for i in range(n))
    splits: list[Fold] = []
    for k, combo in enumerate(itertools.combinations(range(n_folds), n_test_folds)):
        chosen = [blocks[idx] for idx in combo]
        test_all = [t for a, b in chosen for t in range(a, b + 1)]
        test_all_set = set(test_all)
        test = [t for t in test_all if ends[t] <= n - 1]
        immature = [t for t in test_all if ends[t] > n - 1]

        train: list[int] = []
        purged: list[int] = []
        for t in range(n):
            if t in test_all_set:
                continue
            et = ends[t]
            if et > n - 1 or any(t <= ends[u] and et >= u for u in test_all):
                purged.append(t)
            else:
                train.append(t)

        emb_bad: set[int] = set()
        if embargo > 0:
            for a, b in chosen:
                block_max_end = max(ends[u] for u in range(a, b + 1))
                emb_bad.update(range(block_max_end + 1, block_max_end + embargo + 1))
        embargoed = sorted(t for t in train if t in emb_bad)
        kept_train = [t for t in train if t not in emb_bad]
        splits.append(_mk(k, s, kept_train, test, purged, embargoed, immature, max_h, None))
    return splits


def compare_splitter_regimes(
    sessions: Sequence[date],
    *,
    train_size: int,
    test_size: int,
    min_horizon: int,
    mixed_label_end_idx: Sequence[int],
    cpcv_n_folds: int = 5,
    cpcv_n_test_folds: int = 2,
) -> dict[str, Any]:
    """Compare scalar fixed-horizon purging vs explicit label-end purging across walk-forward & CPCV splits."""
    s = _check_sessions(sessions)
    ends = _validate_label_ends(mixed_label_end_idx, len(s))
    if len(ends) != len(s):
        raise ValueError("mixed_label_end_idx length must equal len(sessions)")
    if train_size < 1 or test_size < 1 or min_horizon < 0 or train_size <= min_horizon:
        raise ValueError("train_size>=1, test_size>=1, min_horizon>=0, and train_size > min_horizon required")

    fixed_ends = [i + min_horizon for i in range(len(s))]
    rows: list[dict[str, Any]] = []
    pos = train_size
    while pos + test_size <= len(s):
        naive_train = list(range(pos - train_size, pos - min_horizon))
        test_idx = list(range(pos, pos + test_size))
        fixed_audit = check_label_end_disjointness(naive_train, test_idx, fixed_ends, training_cutoff_idx=pos - 1)
        mixed_audit = check_label_end_disjointness(naive_train, test_idx, ends, training_cutoff_idx=pos - 1)
        recheck = check_label_end_disjointness(mixed_audit.safe_train_idx, test_idx, ends, training_cutoff_idx=pos - 1)
        mem_hash = hashlib.sha256(
            canonical_json({"train": list(mixed_audit.safe_train_idx), "test": test_idx}).encode("utf-8")
        ).hexdigest()
        rows.append(
            {
                "test_start": s[pos].isoformat(),
                "naive_train": len(naive_train),
                "fixed_horizon_overlaps": len(fixed_audit.overlaps),
                "mixed_horizon_overlaps": len(mixed_audit.overlaps),
                "safe_train": len(mixed_audit.safe_train_idx),
                "safe_disjoint": recheck.disjoint,
                "fold_membership_sha256": mem_hash,
            }
        )
        pos += test_size

    cpcv = combinatorial_purged_cv(s, ends, n_folds=cpcv_n_folds, n_test_folds=cpcv_n_test_folds, embargo=1)
    cpcv_all_disjoint = all(check_label_end_disjointness(f.train_idx, f.test_idx, ends).disjoint for f in cpcv)
    overall_digest = hashlib.sha256(
        canonical_json({"wf": [r["fold_membership_sha256"] for r in rows], "cpcv": [list(f.train_idx) for f in cpcv]}).encode("utf-8")
    ).hexdigest()
    return {
        "walk_forward_rows": rows,
        "cpcv_splits": len(cpcv),
        "cpcv_all_disjoint": cpcv_all_disjoint,
        "fold_membership_digest": overall_digest,
        "notes": "Software comparator only: verifies disjoint label-end windows; embargo policy choice and investment validation remain separate.",
    }


__all__ = [
    "Fold",
    "LabelEndAudit",
    "check_label_end_disjointness",
    "combinatorial_purged_cv",
    "compare_splitter_regimes",
    "purged_walk_forward",
    "purged_walk_forward_label_ends",
    "purged_kfold",
    "rows_for_sessions",
    "HoldoutAccess",
    "HoldoutGuard",
    "final_holdout",
    "Transformer",
    "Standardizer",
    "Winsorizer",
    "fit_within_train",
]
