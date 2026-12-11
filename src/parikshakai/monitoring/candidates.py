"""Cutoff-bound challenger fitting and paired promotion evidence."""

from .. import ml_runtime

import hashlib
import json
from dataclasses import asdict
from itertools import groupby

import numpy as np
from sklearn.linear_model import LogisticRegression

from ..features import FEATURES, VERSION
from ..models import budget, fit_bundle, labels, logit_input, matrix, measured
from .policy import reaches
from .scoring import evaluate, summarize

STRATEGIES = ("logistic", "xgboost_tuned", "smoothed")


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def fit_windows(rows, cutoff, policy):
    # Freeze each slice as complete cohorts and reject any model-view labels past the cutoff.
    groups = []
    for cycle, group in groupby(rows, key=lambda row: row["cycle_id"]):
        if cycle > cutoff or (groups and cycle <= groups[-1][0]):
            raise ValueError("candidate history violates the decision cutoff")
        groups.append((cycle, list(group)))
    if not groups or groups[-1][0] != cutoff:
        raise ValueError("candidate history must end at the decision cutoff")
    comparison_start = len(groups) - policy.comparison_cycles
    calibration_start = comparison_start - policy.calibration_cycles
    if calibration_start < 1:
        return {}, "insufficient chronological fit windows"
    buckets = {
        "train": groups[max(0, calibration_start - policy.training_cycles):calibration_start],
        "calibration": groups[calibration_start:comparison_start],
        "comparison": groups[comparison_start:],
    }
    partitions = {name: [row for _, batch in window for row in batch] for name, window in buckets.items()}
    for name, batch in partitions.items():
        failures = sum(row["failed"] for row in batch)
        if len(batch) < policy.minimum_fit_rows or min(failures, len(batch) - failures) < policy.minimum_fit_class:
            return partitions, f"insufficient records or classes in {name}"
    if sum(any(row["failed"] for row in batch) for _, batch in buckets["comparison"]) < policy.minimum_failure_cycles:
        return partitions, "insufficient comparison failure cycles"
    return partitions, None


def window_metadata(rows):
    return {"first_cycle": rows[0]["cycle_id"], "last_cycle": rows[-1]["cycle_id"], "records": len(rows),
            "cycles": len({row["cycle_id"] for row in rows}), "failures": sum(row["failed"] for row in rows),
            "records_sha256": fingerprint(rows)}


def fit_candidate(strategy, partitions, cutoff, params, policy):
    if strategy not in STRATEGIES:
        raise ValueError("unsupported challenger strategy")
    checked, issue = fit_windows(
        [row for name in ("train", "calibration", "comparison") for row in partitions[name]], cutoff, policy
    )
    if issue or checked != partitions:
        raise ValueError(issue or "candidate partitions differ from the frozen protocol")

    def fit():
        bundle, pools = fit_bundle(strategy, matrix(partitions["train"]), labels(partitions["train"]), params)
        calibration = {"method": "none", "reason": "fixed smoothed probabilities"}
        if bundle.pipeline is not None:
            rows = partitions["calibration"]
            raw = bundle.predict_probability(matrix(rows))
            with budget("logistic"):
                sigmoid = LogisticRegression(C=1.0, max_iter=1000, random_state=42, n_jobs=4)
                sigmoid.fit(logit_input(raw), labels(rows))
            slope = float(sigmoid.coef_[0, 0])
            calibration = {"method": "sigmoid_on_logit" if slope > 0 else "none", "slope": slope,
                           "intercept": float(sigmoid.intercept_[0])}
            if slope > 0:
                bundle.calibrator = sigmoid
        return bundle, pools, calibration

    (bundle, pools, calibration), timing = measured(fit)
    bundle.metadata = {
        "decision_cutoff": cutoff, "feature_version": VERSION, "ordered_features": FEATURES, "seed": 42,
        "policy": asdict(policy), "params": params, "timing": timing, "threadpools": pools,
        "calibration": calibration, "windows": {name: window_metadata(rows) for name, rows in partitions.items()},
    }
    return bundle


def compare(bundle, rows):
    return evaluate(rows, bundle.predict_probability(matrix(rows)))


def paired_lower(candidate, reference, policy):
    if len(candidate) != len(reference) or len(candidate) != policy.comparison_cycles or any(
        (a["cycle_id"], a["failures"]) != (b["cycle_id"], b["failures"])
        for a, b in zip(candidate, reference)
    ):
        raise ValueError("paired comparison must use the same complete cycles and outcomes")
    diffs = np.array([a["detected"][20] - b["detected"][20] for a, b in zip(candidate, reference)])
    failures = np.array([entry["failures"] for entry in candidate])
    block_size = policy.bootstrap_block
    blocks = diffs.reshape(-1, block_size).sum(axis=1)
    positives = failures.reshape(-1, block_size).sum(axis=1)
    draw = np.random.default_rng(42).integers(len(blocks), size=(policy.bootstrap_samples, len(blocks)))
    denominator = positives[draw].sum(axis=1)
    valid = denominator > 0
    if not valid.any():
        raise ValueError("bootstrap contains no failure events")
    return float(np.quantile(blocks[draw].sum(axis=1)[valid] / denominator[valid], policy.bootstrap_lower_quantile))


def assessment(candidate, champion, baseline, policy):
    summaries = {key: summarize(value) for key, value in (
        ("candidate", candidate), ("champion", champion), ("baseline", baseline))}
    metrics = summaries["candidate"]
    if (metrics["cycles"] != policy.comparison_cycles or metrics["records"] < policy.minimum_fit_rows
            or metrics["failure_cycles"] < policy.minimum_failure_cycles
            or min(metrics["failures"], metrics["records"] - metrics["failures"]) < policy.minimum_fit_class):
        return {"metrics": summaries, "comparisons": {}, "eligible": False, "reasons": ["insufficient evidence"]}
    evidence = {}
    rejections = []
    for name, reference in (("champion", champion), ("baseline", baseline)):
        other = summaries[name]
        delta = metrics["recall20"] - other["recall20"]
        lower = paired_lower(candidate, reference, policy)
        evidence[name] = {"recall20_delta": delta, "paired_lower_bound": lower}
        if name == "champion" and (not reaches(delta, policy.recall_margin) or lower <= 0):
            rejections.append("champion recall improvement or paired confidence margin")
        if name == "baseline" and (not reaches(delta, -policy.baseline_recall_loss)
                                   or not reaches(lower, -policy.baseline_interval_loss)):
            rejections.append("historical baseline recall guardrail")
        for key, delta_loss, limit in (
            ("AP", other["average_precision"] - metrics["average_precision"], policy.ap_loss),
            ("Brier", metrics["brier_score"] - other["brier_score"], policy.brier_loss),
            ("ECE", metrics["expected_calibration_error"] - other["expected_calibration_error"], policy.ece_loss),
        ):
            if not reaches(limit, delta_loss):
                rejections.append(f"{name} {key} guardrail")
    return {"metrics": summaries, "comparisons": evidence, "eligible": not rejections, "reasons": rejections}
