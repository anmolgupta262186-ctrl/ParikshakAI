"""CPU-only estimators and portable, versioned prediction bundles."""

from . import ml_runtime  # Must precede numerical imports.

import os
import resource
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass

import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_info, threadpool_limits
from xgboost import XGBClassifier

from .features import FEATURES, VERSION

STRATEGIES = ("constant", "historical", "smoothed", "logistic", "random_forest", "xgboost_default", "xgboost_tuned")
# Five fixed sequential candidates, specified before inspecting either holdout.
TRIALS = (
    {"n_estimators": 100, "max_depth": 2, "learning_rate": 0.05, "min_child_weight": 5},
    {"n_estimators": 200, "max_depth": 3, "learning_rate": 0.05, "min_child_weight": 5},
    {"n_estimators": 200, "max_depth": 4, "learning_rate": 0.05, "min_child_weight": 10},
    {"n_estimators": 100, "max_depth": 3, "learning_rate": 0.1, "min_child_weight": 10},
    {"n_estimators": 200, "max_depth": 2, "learning_rate": 0.1, "min_child_weight": 5},
)


def matrix(rows: list[dict]) -> np.ndarray:
    return np.asarray([[np.nan if r[f] is None else r[f] for f in FEATURES] for r in rows], dtype=float)


def labels(rows: list[dict]) -> np.ndarray:
    return np.asarray([r["failed"] for r in rows], dtype=int)


@contextmanager
def budget(strategy: str):
    # RF uses four joblib threads with each native pool restricted to one.
    # Other estimators use a single outer job and at most four OpenMP threads.
    with threadpool_limits(limits=1):
        if strategy.startswith("xgboost"):
            with threadpool_limits(limits=ml_runtime.THREADS, user_api="openmp"):
                yield
        else:
            yield


def measured(call):
    """Wall time and sampled total process RSS, including already resident objects."""
    stop = threading.Event()
    samples = []

    def sample():
        while True:
            try:
                with open("/proc/self/statm") as stream:
                    pages = int(stream.read().split()[1])
                samples.append(pages * os.sysconf("SC_PAGE_SIZE"))
            except OSError:
                pass
            if stop.wait(0.01):
                return

    watcher = threading.Thread(target=sample, daemon=True)
    watcher.start()
    start = time.perf_counter()
    try:
        result = call()
    finally:
        elapsed = time.perf_counter() - start
        stop.set()
        watcher.join()
    return result, {"wall_seconds": elapsed, "sampled_peak_rss_bytes": max(samples, default=0),
                    "process_lifetime_peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}


def estimator(strategy: str, params: dict | None = None) -> Pipeline:
    if strategy == "logistic":
        model = LogisticRegression(max_iter=2000, class_weight="balanced", random_state=42, n_jobs=4)
    elif strategy == "random_forest":
        model = RandomForestClassifier(n_estimators=200, min_samples_leaf=5,
                                       class_weight="balanced_subsample", n_jobs=4, random_state=42)
    else:
        model = XGBClassifier(device="cpu", tree_method="hist", n_jobs=4, random_state=42,
                              eval_metric="logloss", **(params or {}))
    return Pipeline([("impute", SimpleImputer(strategy="constant", fill_value=-1,
                                              keep_empty_features=True)),
                     ("scale", StandardScaler() if strategy == "logistic" else "passthrough"),
                     ("model", model)])


def logit_input(probabilities):
    p = np.clip(probabilities, 1e-6, 1 - 1e-6)
    return np.log(p / (1 - p)).reshape(-1, 1)


@dataclass
class Bundle:
    strategy: str
    training_probability: float
    pipeline: object = None
    calibrator: object = None
    threshold: float = 0.5
    feature_version: str = VERSION
    ordered_features: tuple = FEATURES
    metadata: dict | None = None

    def raw_probability(self, x):
        if self.strategy == "constant":
            return np.full(len(x), self.training_probability)
        if self.strategy == "historical":
            return np.where(np.isnan(x[:, 2]), self.training_probability, x[:, 2])
        if self.strategy == "smoothed":
            return x[:, 3]
        return self.pipeline.predict_proba(x)[:, 1]

    def predict_probability(self, x):
        if self.feature_version != VERSION or tuple(self.ordered_features) != FEATURES:
            raise ValueError("incompatible feature schema")
        if x.ndim != 2 or x.shape[1] != len(FEATURES) or np.isinf(x).any():
            raise ValueError("invalid feature matrix")
        with budget(self.strategy):
            p = self.raw_probability(x)
            if self.calibrator is not None:
                p = self.calibrator.predict_proba(logit_input(p))[:, 1]
        if not np.isfinite(p).all() or np.any((p < 0) | (p > 1)):
            raise ValueError("invalid predicted probability")
        return p


def fit_bundle(strategy, x, y, params=None):
    bundle = Bundle(strategy, float(y.mean()))
    with budget(strategy):
        if strategy not in STRATEGIES[:3]:
            bundle.pipeline = estimator(strategy, params)
            bundle.pipeline.fit(x, y)
        pools = threadpool_info()
    return bundle, pools
