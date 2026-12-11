import json
from copy import deepcopy

import pytest

# Import resource setup before numpy, including in tests.
from parikshakai import ml_runtime
from parikshakai.experiments import calibrate, evaluate, predict, train, validation_parts
from parikshakai.features import FEATURES, VERSION, build_features, split_statistics, write_csv
from parikshakai.metrics import evaluate_metrics, threshold_from_validation
from parikshakai.models import STRATEGIES, fit_bundle, labels, logit_input, matrix
from sklearn.pipeline import Pipeline
from sklearn.linear_model import LogisticRegression
import joblib
import numpy as np


@pytest.fixture
def experiment_data():
    records = []
    for cycle in range(1, 21):
        for case in range(4):
            records.append({"execution_id": len(records) + 1, "test_case_id": str(case),
                            "cycle_id": cycle, "failed": int((case + cycle) % 3 == 0),
                            "split": "train" if cycle <= 12 else "validation" if cycle <= 16 else "holdout"})
    rows = build_features(records)
    manifest = {"dataset": "fixture", "source": {"sha256": "fixture-source"},
                "snapshot_sha256": "fixture-snapshot", "features_sha256": "fixture-features",
                "feature_version": VERSION, "ordered_features": list(FEATURES), "splits": split_statistics(rows)}
    return rows, manifest


def test_preprocessor_is_fitted_only_on_training(experiment_data):
    rows, _ = experiment_data
    training, _, selection = validation_parts(rows)
    x, y = matrix(training), labels(training)
    bundle, pools = fit_bundle("logistic", x, y)
    scaler = bundle.pipeline.named_steps["scale"]
    imputed = np.where(np.isnan(x), -1, x)
    np.testing.assert_allclose(scaler.mean_, imputed.mean(axis=0))
    assert scaler.n_samples_seen_ == len(training)
    frozen_mean = scaler.mean_.copy()
    exaggerated = matrix(selection)
    exaggerated[:] = 1e9
    bundle.predict_probability(exaggerated)
    np.testing.assert_array_equal(scaler.mean_, frozen_mean)
    assert all(p["num_threads"] <= 4 for p in pools)


def test_validation_calibration_and_selection_cycles_are_separate(experiment_data):
    rows, _ = experiment_data
    training, calibration, selection = validation_parts(rows)
    assert max(r["cycle_id"] for r in training) < min(r["cycle_id"] for r in calibration)
    assert max(r["cycle_id"] for r in calibration) < min(r["cycle_id"] for r in selection)
    assert max(r["cycle_id"] for r in selection) < min(r["cycle_id"] for r in rows if r["split"] == "holdout")
    changed = deepcopy(rows)
    for row in changed:
        if row["split"] == "holdout":
            row["failed"] ^= 1
            for name in FEATURES:
                row[name] = 1e9
    assert validation_parts(changed) == (training, calibration, selection)


def test_calibrator_fits_only_earlier_validation_segment(experiment_data, monkeypatch):
    rows, _ = experiment_data
    training, calibration, selection = validation_parts(rows)
    bundle, _ = fit_bundle("logistic", matrix(training), labels(training))
    expected_x = logit_input(bundle.predict_probability(matrix(calibration)))
    expected_y = labels(calibration)
    original = LogisticRegression.fit
    calls = []

    def checked_fit(self, x, y, *args, **kwargs):
        np.testing.assert_allclose(x, expected_x)
        np.testing.assert_array_equal(y, expected_y)
        calls.append(len(y))
        return original(self, x, y, *args, **kwargs)

    monkeypatch.setattr(LogisticRegression, "fit", checked_fit)
    calibrate(bundle, calibration, selection)
    assert calls == [len(calibration)]


def test_numerical_imports_start_with_thread_environment_limits():
    import os
    import subprocess
    import sys
    command = '''
import json, os
from parikshakai.models import ml_runtime
from threadpoolctl import threadpool_info
print(json.dumps({"env": [os.environ[k] for k in ml_runtime.THREAD_ENV],
                  "pools": [p["num_threads"] for p in threadpool_info()]}))
'''
    result = subprocess.run([sys.executable, "-c", command], check=True, capture_output=True,
                            text=True, env={**os.environ, **dict.fromkeys(ml_runtime.THREAD_ENV, "16")})
    runtime = json.loads(result.stdout)
    assert runtime["env"] == ["4"] * 4
    assert runtime["pools"] and max(runtime["pools"]) <= 4


def test_all_strategies_artifacts_frozen_evaluation_and_prediction(experiment_data, tmp_path, monkeypatch):
    import parikshakai.experiments as experiments
    rows, manifest = experiment_data
    calls = []
    original_fit = experiments.fit_bundle

    def checked_fit(strategy, x, y, params=None):
        np.testing.assert_array_equal(x, matrix([r for r in rows if r["split"] == "train"]))
        np.testing.assert_array_equal(y, labels([r for r in rows if r["split"] == "train"]))
        calls.append(strategy)
        return original_fit(strategy, x, y, params)

    monkeypatch.setattr(experiments, "fit_bundle", checked_fit)
    frozen = train(rows, manifest, tmp_path, max_trials=1)
    assert calls == list(STRATEGIES)
    assert not (tmp_path / "holdout_report.json").exists()
    assert len(frozen["tuning_trials"]) == 1
    assert not frozen["holdout_used_for_selection"]
    for name, entry in frozen["models"].items():
        bundle = joblib.load(tmp_path / name / "bundle.joblib")
        assert tuple(bundle.ordered_features) == FEATURES
        assert bundle.threshold == entry["validation_selection"]["threshold"]
        assert all(pool["num_threads"] <= 4 for pool in entry["thread_pools_during_fit"])
        if bundle.pipeline:
            assert bundle.pipeline.named_steps["model"].n_jobs == 4
    selection_bytes = (tmp_path / "selection.json").read_bytes()

    def no_refit(*args, **kwargs):
        raise AssertionError("evaluation must never refit")

    monkeypatch.setattr(experiments, "fit_bundle", no_refit)
    monkeypatch.setattr(Pipeline, "fit", no_refit)
    monkeypatch.setattr(LogisticRegression, "fit", no_refit)
    result = evaluate(rows, manifest, tmp_path)
    assert set(result["models"]) == set(STRATEGIES)
    assert (tmp_path / "selection.json").read_bytes() == selection_bytes
    assert all(e["metrics"]["records"] == 16 for e in result["models"].values())
    for strategy in STRATEGIES:
        assert (tmp_path / strategy / "holdout_predictions.csv").exists()
    changed = deepcopy(manifest)
    changed["snapshot_sha256"] = "changed"
    with pytest.raises(ValueError, match="fingerprint"):
        evaluate(rows, changed, tmp_path)
    with pytest.raises(ValueError, match="already frozen"):
        train(rows, manifest, tmp_path)
    inputs = [{k: v for k, v in r.items() if k not in ("failed", "split")} for r in rows[-16:]]
    write_csv(tmp_path / "unlabeled.csv", inputs)
    assert predict(tmp_path / "logistic/bundle.joblib", tmp_path / "unlabeled.csv", tmp_path / "predictions.csv") == 16
    saved = np.genfromtxt(tmp_path / "predictions.csv", delimiter=",", names=True)
    expected = np.genfromtxt(tmp_path / "logistic/holdout_predictions.csv", delimiter=",", names=True, encoding=None)
    np.testing.assert_allclose(saved["predicted_failure_probability"], expected["predicted_failure_probability"])
    with (tmp_path / "constant/bundle.joblib").open("ab") as stream:
        stream.write(b"changed")
    with pytest.raises(ValueError, match="bundle changed"):
        evaluate(rows, manifest, tmp_path)


def test_probability_metrics_and_threshold_edge_cases():
    y, p = np.array([0, 0, 1, 1]), np.array([0.1, 0.2, 0.7, 0.9])
    threshold = threshold_from_validation(y, p)
    result = evaluate_metrics(y, p, threshold)
    assert result["average_precision"] == result["roc_auc"] == result["f1"] == 1
    assert result["confusion_matrix"] == [[2, 0], [0, 2]]
    assert result["brier_score"] == pytest.approx(0.0375)
    assert sum(b["records"] for b in result["reliability_bins"]) == 4
    assert evaluate_metrics(y[:0], p[:0], 0.5)["records"] == 0
    assert evaluate_metrics(np.zeros(4), p, 0.5)["roc_auc"] is None
    assert threshold_from_validation(np.zeros(4), p) > 1


def test_training_rejects_more_than_five_trials(experiment_data, tmp_path):
    with pytest.raises(ValueError, match="one and five"):
        train(*experiment_data, tmp_path, max_trials=6)
