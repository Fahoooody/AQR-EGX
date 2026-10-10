"""The approved models of the research workbench (``ml-models/1``): a fixed catalogue, bounded parameters, nothing else.

A run names a model id from this catalogue and parameters that validate against its schema (unknown keys are refused).
No code, import path, script, file or serialized model is ever accepted, and no fitted model is persisted: each fold
fits a fresh model in this process (single thread, fixed seed) and only its predictions are kept.

* ``base_rate``: the training base rate. It predicts the up-share of its training rows for every test row. It is the
  baseline every run is compared with, on the same rows.
* ``random_forest``: scikit-learn's ``RandomForestClassifier`` on the dataset's five features, no preprocessing (trees
  need none, so nothing can be fitted on test rows). Its out-of-bag accuracy is reported as a diagnostic only: OOB rows
  are not later in time than the trees that score them, so it is not chronological out-of-sample evidence.

Both classify with the decision threshold fixed in advance (``THRESHOLD``); probabilities are scored directly.
The catalogue shape (model id, kind, bounded parameters) follows the idea of LSE ``ml/catalog.py`` (MIT, revision
62c48a5c); no LSE code is copied."""
from __future__ import annotations

import math
import warnings
from typing import Any, Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, ValidationError

MODELS_VERSION = "ml-models/1"
THRESHOLD = 0.5
OOB_NOTE = ("out-of-bag accuracy: a diagnostic of the trees on their own training period, not chronological "
            "out-of-sample evidence")
ModelId = Literal["base_rate", "random_forest"]


class _Params(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class BaseRateParams(_Params):
    pass


class RandomForestParams(_Params):
    n_estimators: int = Field(200, ge=10, le=300)
    max_depth: int = Field(4, ge=1, le=12)
    min_samples_leaf: int = Field(50, ge=5, le=500)
    max_features: Literal["sqrt", "log2"] = "sqrt"
    seed: int = Field(7, ge=0, le=2_147_483_647)


CATALOGUE: dict[str, dict[str, Any]] = {
    "base_rate": {"title": "Training base rate", "kind": "BASELINE", "params": BaseRateParams,
                  "fixed": {}, "describe": "Predicts the share of up outcomes among its training rows."},
    "random_forest": {"title": "Random Forest classifier", "kind": "CANDIDATE", "params": RandomForestParams,
                      "fixed": {"n_jobs": 1, "bootstrap": True, "oob_score": True, "criterion": "gini",
                                "library": "scikit-learn"},
                      "describe": "An ensemble of shallow decision trees on the five causal features."},
}


class ModelUnavailable(RuntimeError):
    pass


def validate_params(model_id: str, params: dict[str, Any] | None) -> dict[str, Any]:
    """The full parameter set (defaults filled) of an approved model, or ValueError."""
    spec = CATALOGUE.get(model_id)
    if spec is None:
        raise ValueError(f"unknown model {model_id!r}: approved models are {', '.join(CATALOGUE)}")
    try:
        return spec["params"].model_validate(params or {}).model_dump()
    except ValidationError as e:
        raise ValueError("; ".join(f"{'.'.join(map(str, x['loc'])) or 'params'}: {x['msg']}" for x in e.errors()[:5])) \
            from None


def catalogue_view() -> list[dict[str, Any]]:
    """The catalogue as plain data, with each parameter's default and bounds."""
    out = []
    for mid, spec in CATALOGUE.items():
        schema = spec["params"].model_json_schema()
        params = [{"name": k, "default": v.get("default"), "minimum": v.get("minimum"), "maximum": v.get("maximum"),
                   "choices": v.get("enum")} for k, v in schema.get("properties", {}).items()]
        out.append({"model_id": mid, "title": spec["title"], "kind": spec["kind"], "describe": spec["describe"],
                    "params": params, "fixed": spec["fixed"]})
    return out


def library_versions() -> dict[str, str]:
    import numpy
    import pandas

    out = {"numpy": numpy.__version__, "pandas": pandas.__version__}
    try:
        import sklearn
        out["scikit-learn"] = sklearn.__version__
    except ImportError:
        out["scikit-learn"] = "not installed"
    return out


def fit_predict(model_id: str, params: dict[str, Any], X_train: np.ndarray, y_train: np.ndarray,
                X_test: np.ndarray) -> tuple[np.ndarray, dict[str, Any]]:
    """Fit on the training rows only and return P(up) for the test rows, with diagnostics. The caller guarantees both
    classes are present in ``y_train``."""
    p = validate_params(model_id, params)
    if model_id == "base_rate":
        rate = float(np.mean(y_train))
        return np.full(len(X_test), rate), {"training_up_rate": rate}
    try:
        from sklearn.ensemble import RandomForestClassifier
    except ImportError:
        raise ModelUnavailable("scikit-learn is not installed: install the project's 'ml' extra") from None
    m = RandomForestClassifier(n_estimators=p["n_estimators"], max_depth=p["max_depth"],
                               min_samples_leaf=p["min_samples_leaf"], max_features=p["max_features"],
                               random_state=p["seed"], n_jobs=1, bootstrap=True, oob_score=True)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)     # "some inputs do not have OOB scores": reported as None below
        m.fit(X_train, y_train)
    if list(m.classes_) != [0, 1]:
        raise ValueError(f"training classes {list(m.classes_)}: both classes are required")
    oob = getattr(m, "oob_score_", None)
    oob = float(oob) if oob is not None and math.isfinite(oob) else None
    return m.predict_proba(X_test)[:, 1], {"oob_accuracy": oob, "oob_note": OOB_NOTE}


__all__ = ["MODELS_VERSION", "THRESHOLD", "OOB_NOTE", "ModelId", "CATALOGUE", "BaseRateParams", "RandomForestParams",
           "ModelUnavailable", "validate_params", "catalogue_view", "library_versions", "fit_predict"]
