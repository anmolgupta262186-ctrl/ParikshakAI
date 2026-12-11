"""Sequential M2 experiments. Train freezes decisions; evaluate only scores holdout."""

from . import ml_runtime

import csv
import hashlib
import importlib.metadata
import json
import os
import platform
import time
from pathlib import Path

import joblib
import numpy as np
from sklearn.linear_model import LogisticRegression
from threadpoolctl import threadpool_info

from .features import FEATURES, KEYS, VERSION, digest, write_csv, write_json
from .metrics import evaluate_metrics, threshold_from_validation
from .models import (STRATEGIES, TRIALS, budget, fit_bundle, labels, logit_input, matrix, measured)

MODEL_VERSION = "m2-v1"
SCALAR_METRICS = ("records", "failures", "prevalence", "average_precision", "roc_auc", "precision",
                  "recall", "f1", "balanced_accuracy", "brier_score", "expected_calibration_error", "threshold")


def validation_parts(rows):
    train = [r for r in rows if r["split"] == "train"]
    val = [r for r in rows if r["split"] == "validation"]
    cycles = sorted({r["cycle_id"] for r in val})
    if len(cycles) < 2 or len(set(labels(train))) < 2:
        raise ValueError("require two training classes and at least two validation cycles")
    boundary = cycles[len(cycles) // 2]
    calibration = [r for r in val if r["cycle_id"] < boundary]
    selection = [r for r in val if r["cycle_id"] >= boundary]
    if len(set(labels(selection))) < 2:
        raise ValueError("validation selection segment must contain both classes")
    return train, calibration, selection


def cohort(rows):
    return {"records": len(rows), "first_cycle": min(r["cycle_id"] for r in rows),
            "last_cycle": max(r["cycle_id"] for r in rows),
            "cycles": len({r["cycle_id"] for r in rows}),
            "failures": sum(r["failed"] for r in rows),
            "failure_prevalence": sum(r["failed"] for r in rows) / len(rows),
            "cold_start_records": sum(r["cold_start"] for r in rows)}


def timed_prediction(bundle, x):
    # Warm up once; report median of five sequential whole-batch calls.
    p = bundle.predict_probability(x)
    times = []
    for _ in range(5):
        start = time.perf_counter()
        bundle.predict_probability(x)
        times.append(time.perf_counter() - start)
    return p, {"batch_records": len(x), "median_batch_seconds": float(np.median(times)),
               "repeats": 5, "includes": "preprocessing, probability and calibration; excludes I/O and feature generation"}


def calibrate(bundle, calibration, selection):
    xc, yc = matrix(calibration), labels(calibration)
    xs, ys = matrix(selection), labels(selection)
    raw = bundle.predict_probability(xs)
    raw_score = float(np.mean((ys - raw) ** 2))
    info = {"method": "none", "raw_selection_brier": raw_score,
            "candidate_selection_brier": None, "minimum_brier_improvement": 0.001,
            "reason": "fixed baseline probabilities preserved"}
    if bundle.pipeline is not None:
        info["reason"] = "calibration segment has one class"
        if len(np.unique(yc)) == 2:
            with budget("logistic"):
                candidate = LogisticRegression(C=1.0, max_iter=1000, random_state=42, n_jobs=4)
                candidate.fit(logit_input(bundle.predict_probability(xc)), yc)
                calibrated = candidate.predict_proba(logit_input(raw))[:, 1]
            score = float(np.mean((ys - calibrated) ** 2))
            info["candidate_selection_brier"] = score
            info["reason"] = "candidate did not improve selection Brier by 0.001 with positive slope"
            if candidate.coef_[0, 0] > 0 and score <= raw_score - 0.001:
                bundle.calibrator = candidate
                info.update(method="sigmoid_on_logit", reason="selection Brier improved by at least 0.001",
                            slope=float(candidate.coef_[0, 0]), intercept=float(candidate.intercept_[0]))
    return info


def train(rows, manifest, output: Path, max_trials=5, *, frozen_recipe=None):
    if not 1 <= max_trials <= 5:
        raise ValueError("XGBoost trials must be between one and five")
    if (output / "selection.json").exists():
        raise ValueError("decisions already frozen; use a new --output directory for a new experiment")
    if frozen_recipe is not None and (
        frozen_recipe["source_sha256"] != manifest["source"]["sha256"]
        or frozen_recipe["xgboost_tuned"] not in TRIALS
        or frozen_recipe["selected_strategy"] not in STRATEGIES
    ):
        raise ValueError("frozen training recipe does not match the source or M2 configuration")
    train_rows, calibration, selection = validation_parts(rows)
    x, y = matrix(train_rows), labels(train_rows)
    xs, ys = matrix(selection), labels(selection)
    config = {
        "model_version": MODEL_VERSION, "seed": 42, "maximum_threads": 4,
        "xgboost_trials": list(TRIALS[:max_trials]) if frozen_recipe is None else [],
        "selection_metric": "validation_selection.average_precision",
        "selection_tie_break": "strategy order", "threshold_objective": "validation selection F1; highest threshold on tie",
        "calibration_protocol": "base fit on train; sigmoid fit on first half validation cycles; calibration choice, tuning, model and threshold selection on remaining validation cycles",
        "class_weighting": "balanced logistic; balanced_subsample forest; XGBoost unweighted to preserve probability loss under moderate imbalance",
        "smoothing": "fixed Beta(1,1); historical cold-start falls back to training prevalence",
        "versions": {p: importlib.metadata.version(p) for p in
                     ("numpy", "scikit-learn", "xgboost-cpu", "threadpoolctl", "joblib")},
        "python": platform.python_version(), "thread_environment": {k: os.environ[k] for k in ml_runtime.THREAD_ENV},
    }
    if frozen_recipe is not None:
        config["reproduces_frozen_run"] = frozen_recipe["run_id"]
        config["fixed_xgboost_params"] = frozen_recipe["xgboost_tuned"]
    run_id = hashlib.sha256(json.dumps({"manifest": manifest, "config": config}, sort_keys=True).encode()).hexdigest()[:16]
    output.mkdir(parents=True, exist_ok=True)
    report = {"run_id": run_id, "dataset": manifest["dataset"], "manifest": manifest, "config": config,
              "validation_calibration": cohort(calibration), "validation_selection": cohort(selection),
              "models": {}, "tuning_trials": [], "holdout_used_for_selection": False}
    for strategy in STRATEGIES:
        print(f'{manifest["dataset"]}: training {strategy}', flush=True)
        if strategy == "xgboost_tuned" and frozen_recipe is not None:
            params = frozen_recipe["xgboost_tuned"]
            (bundle, pools), timing = measured(lambda: fit_bundle(strategy, x, y, params))
        elif strategy == "xgboost_tuned":
            candidates = []
            for index, params in enumerate(TRIALS[:max_trials]):
                (candidate, pools), timing = measured(lambda: fit_bundle(strategy, x, y, params))
                metrics = evaluate_metrics(ys, candidate.predict_probability(xs), 0.5)
                report["tuning_trials"].append({"trial": index + 1, "params": params,
                                                 "validation_average_precision": metrics["average_precision"],
                                                 "training": timing, "thread_pools": pools})
                candidates.append((metrics["average_precision"], candidate, pools, timing, params))
            _, bundle, pools, timing, params = max(candidates, key=lambda c: c[0])
            timing = {**timing, "search_total_seconds": sum(t["training"]["wall_seconds"] for t in report["tuning_trials"])}
            del candidates
        else:
            (bundle, pools), timing = measured(lambda: fit_bundle(strategy, x, y))
            params = bundle.pipeline.named_steps["model"].get_params() if bundle.pipeline else {}
            # XGBoost includes NaN defaults; effective full estimator parameters live in joblib.
            params = {k: v for k, v in params.items() if isinstance(v, (str, int, float, bool, type(None)))
                      and not (isinstance(v, float) and not np.isfinite(v))}
        calibration_info, calibration_timing = measured(lambda: calibrate(bundle, calibration, selection))
        p, latency = timed_prediction(bundle, xs)
        bundle.threshold = threshold_from_validation(ys, p)
        metrics = evaluate_metrics(ys, p, bundle.threshold)
        entry = {"params": params, "training": timing, "calibration": calibration_info,
                 "calibration_timing": calibration_timing, "thread_pools_during_fit": pools,
                 "validation_selection": metrics, "validation_inference": latency,
                 "train_descriptive": evaluate_metrics(y, bundle.predict_probability(x), bundle.threshold)}
        bundle.metadata = {"run_id": run_id, "dataset": manifest["dataset"], "model_version": MODEL_VERSION,
                           "dataset_fingerprint": manifest["source"]["sha256"],
                           "snapshot_sha256": manifest["snapshot_sha256"], "ordered_features": list(FEATURES),
                           "feature_version": VERSION, "splits": manifest["splits"], "config": config,
                           "validation_metrics": metrics, "calibration": calibration_info}
        model_dir = output / strategy
        model_dir.mkdir(exist_ok=True)
        joblib.dump(bundle, model_dir / "bundle.joblib", compress=3)
        entry["model_size_bytes"] = (model_dir / "bundle.joblib").stat().st_size
        entry["bundle_sha256"] = digest(model_dir / "bundle.joblib")
        write_json(model_dir / "metadata.json", bundle.metadata)
        report["models"][strategy] = entry
    report["selected_strategy"] = max(STRATEGIES, key=lambda s: report["models"][s]["validation_selection"]["average_precision"])
    if frozen_recipe is not None and report["selected_strategy"] != frozen_recipe["selected_strategy"]:
        raise ValueError("validation did not reproduce the frozen selected strategy")
    report["loaded_thread_pools"] = threadpool_info()
    write_json(output / "selection.json", report)
    write_csv(output / "validation_metrics.csv", [
        {"strategy": name, **{k: entry["validation_selection"][k] for k in SCALAR_METRICS},
         "training_seconds": entry["training"]["wall_seconds"], "model_bytes": entry["model_size_bytes"]}
        for name, entry in report["models"].items()])
    return report


def evaluate(rows, manifest, output: Path, *, trained: Path | None = None):
    trained = output if trained is None else trained
    selection = trained / "selection.json"
    frozen = json.loads(selection.read_text())
    if frozen["manifest"] != manifest:
        raise ValueError("evaluation dataset or feature fingerprint differs from frozen training manifest")
    holdout = [r for r in rows if r["split"] == "holdout"]
    x, y = matrix(holdout), labels(holdout)
    report = {"run_id": frozen["run_id"], "dataset": frozen["dataset"],
              "selected_strategy": frozen["selected_strategy"], "holdout": cohort(holdout),
              "selection_sha256": digest(selection), "models": {}}
    all_predictions = []
    for strategy, entry in frozen["models"].items():
        bundle_path = trained / strategy / "bundle.joblib"
        if digest(bundle_path) != entry["bundle_sha256"]:
            raise ValueError("model bundle changed after selection was frozen")
        bundle = joblib.load(bundle_path)
        p, latency = timed_prediction(bundle, x)
        cold = x[:, FEATURES.index("cold_start")] == 1
        result = {"metrics": evaluate_metrics(y, p, bundle.threshold), "inference": latency,
                  "cold_start": evaluate_metrics(y[cold], p[cold], bundle.threshold),
                  "established": evaluate_metrics(y[~cold], p[~cold], bundle.threshold)}
        report["models"][strategy] = result
        model_dir = output / strategy
        model_dir.mkdir(parents=True, exist_ok=True)
        write_json(model_dir / "holdout_metrics.json", result)
        predictions = [{"dataset": manifest["dataset"], "strategy": strategy,
                        **{k: row[k] for k in KEYS}, "actual_verdict": row["failed"],
                        "predicted_failure_probability": float(prob),
                        "predicted_failure": int(prob >= bundle.threshold), "cold_start": row["cold_start"]}
                       for row, prob in zip(holdout, p)]
        write_csv(model_dir / "holdout_predictions.csv", predictions)
        all_predictions.extend(predictions)
    write_json(output / "holdout_report.json", report)
    write_csv(output / "holdout_predictions.csv", all_predictions)
    write_csv(output / "holdout_metrics.csv", [
        {"strategy": s, **{k: entry["metrics"][k] for k in SCALAR_METRICS},
         "confusion_matrix": json.dumps(entry["metrics"]["confusion_matrix"]),
         "median_batch_seconds": entry["inference"]["median_batch_seconds"]}
        for s, entry in report["models"].items()])
    return report


def predict(bundle_path: Path, feature_path: Path, output: Path):
    """Load trusted local joblib only. Input must be generated under feature schema v1."""
    bundle = joblib.load(bundle_path)
    with feature_path.open(newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames is None or not set((*KEYS, *FEATURES)) <= set(reader.fieldnames):
            raise ValueError("prediction CSV is missing join keys or required features")
        if [k for k in reader.fieldnames if k in FEATURES] != list(FEATURES):
            raise ValueError("prediction feature order differs from bundle schema")
        rows = [{**{k: r[k] for k in KEYS},
                 **{f: float(r[f]) if r[f] else None for f in FEATURES}} for r in reader]
    if not rows:
        raise ValueError("prediction CSV is empty")
    p = bundle.predict_probability(matrix(rows))
    output.parent.mkdir(parents=True, exist_ok=True)
    write_csv(output, [{**{k: r[k] for k in KEYS}, "predicted_failure_probability": float(prob),
                        "predicted_failure": int(prob >= bundle.threshold)} for r, prob in zip(rows, p)])
    return len(rows)
