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
from typing import Any, Callable, Protocol, Sequence

import numpy as np
import pandas as pd

from egxlab.contracts import utcnow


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


__all__ = ["Fold", "purged_walk_forward", "purged_kfold", "rows_for_sessions", "HoldoutAccess", "HoldoutGuard",
           "final_holdout", "Transformer", "Standardizer", "Winsorizer", "fit_within_train"]
