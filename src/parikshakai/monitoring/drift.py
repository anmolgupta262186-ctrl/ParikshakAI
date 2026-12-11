"""Unlabeled Evidently drift reports with explicit data quality and coverage."""

from .. import ml_runtime

import json
import math
import os

import numpy as np
import pandas as pd

from ..features import FEATURES
from .policy import reaches

PREDICTION = "prediction"
BINARY = {"previous_outcome", "cold_start"}
COLUMNS = (*FEATURES, PREDICTION)
JS_NATURAL_SCALE = math.sqrt(math.log(2))


def _array(rows, scores):
    frame = pd.DataFrame([{column: row[column] for column in FEATURES} for row in rows],
                         columns=list(FEATURES), dtype=float)
    frame[PREDICTION] = np.asarray(scores, dtype=float)
    return frame


def _distribution(reference, current, binary):
    if binary:
        edges = []
        ref_bins = reference.astype(int)
        cur_bins = current.astype(int)
        names = ["0", "1"]
    else:
        edges = np.unique(np.quantile(reference, np.arange(1, 10) / 10))
        # Exclude the upper endpoint when there are multiple distinct reference values.
        if reference.min() != reference.max():
            edges = edges[edges < reference.max()]
            if not len(edges):
                edges = np.array([reference.min()])
        ref_bins = np.searchsorted(edges, reference, side="left")
        cur_bins = np.searchsorted(edges, current, side="left")
        bounds = ["−∞", *[f"{edge:.5g}" for edge in edges], "+∞"]
        names = [f"({lo}, {hi}]" for lo, hi in zip(bounds, bounds[1:])]
    bins = [{"bin": name, "reference": int((ref_bins == index).sum()),
             "current": int((cur_bins == index).sum())} for index, name in enumerate(names)]
    return ref_bins, cur_bins, [float(edge) for edge in edges], bins


def monitor(reference, current, reference_scores, current_scores, policy):
    # Evidently reports computations locally.
    os.environ.setdefault("DO_NOT_TRACK", "1")
    from evidently import DataDefinition, Dataset, Report
    from evidently.metrics import ValueDrift

    left = _array(reference, reference_scores)
    right = _array(current, current_scores)
    sizes = [len(left), len(right)]
    bounds = []
    for rows in (reference, current):
        cycles = sorted({row["cycle_id"] for row in rows})
        bounds.append({"cycles": len(cycles), "first_cycle": cycles[0] if cycles else None,
                       "last_cycle": cycles[-1] if cycles else None, "records": len(rows)})
    if reference and current and bounds[0]["last_cycle"] >= bounds[1]["first_cycle"]:
        raise ValueError("monitoring reference must precede current window")
    enough = all(item["records"] >= policy.minimum_window_rows
                 and item["cycles"] >= policy.minimum_window_cycles for item in bounds)
    details, encoded_left, encoded_right, metrics = [], {}, {}, []
    for column in COLUMNS:
        values = [frame[column].to_numpy() for frame in (left, right)]
        missing = [float(np.isnan(value).mean()) if len(value) else None for value in values]
        invalid = []
        finite_values = []
        for value in values:
            mask = np.isinf(value)
            if column in BINARY:
                mask |= np.isfinite(value) & ~np.isin(value, [0, 1])
            elif column == PREDICTION:
                mask |= (value < 0) | (value > 1)
            invalid.append(int(mask.sum()))
            finite_values.append(value[~(mask | np.isnan(value))])
        counts = [len(value) for value in finite_values]
        status = "eligible"
        if not enough:
            status = "insufficient_window"
        elif min(counts) < policy.minimum_column_rows:
            status = "insufficient_nonmissing"
        elif any(invalid):
            status = "invalid_values"
        detail = {"column": column, "feature_type": "binary" if column in BINARY else "numeric",
                  "status": status, "score": None, "drift": None, "method": "jensenshannon",
                  "threshold": policy.drift_distance, "distribution": [], "bin_edges": [],
                  "reference_nonmissing": counts[0], "current_nonmissing": counts[1],
                  "reference_missing": missing[0], "current_missing": missing[1],
                  "reference_invalid": invalid[0], "current_invalid": invalid[1],
                  "missingness_alert": enough and reaches(missing[1] - missing[0], policy.missingness_increase)}
        if min(counts):
            ref_bins, cur_bins, detail["bin_edges"], detail["distribution"] = _distribution(
                *finite_values, column in BINARY
            )
            if status == "eligible":
                # Keep missing values missing for Evidently's per-column statistic.
                encoded_left[column] = pd.Series(ref_bins, dtype="object").reindex(range(sizes[0]))
                encoded_right[column] = pd.Series(cur_bins, dtype="object").reindex(range(sizes[1]))
                metrics.append(ValueDrift(column=column, method="jensenshannon", threshold=policy.drift_distance * JS_NATURAL_SCALE))
        details.append(detail)

    public = {"metrics": [], "tests": []}
    if metrics:
        definition = DataDefinition(categorical_columns=list(encoded_left))
        report = Report(metrics).run(
            current_data=Dataset.from_pandas(pd.DataFrame(encoded_right), data_definition=definition),
            reference_data=Dataset.from_pandas(pd.DataFrame(encoded_left), data_definition=definition),
        )
        public = json.loads(report.json())
        evaluated = [item for item in details if item["status"] == "eligible"]
        by_column = {metric["config"]["column"]: metric for metric in public["metrics"]}
        if set(by_column) != {detail["column"] for detail in evaluated}:
            raise ValueError("Evidently report columns differ from eligible monitoring columns")
        for detail in evaluated:
            metric = by_column[detail["column"]]
            detail["score"] = float(metric["value"]) / JS_NATURAL_SCALE
            if not np.isfinite(detail["score"]):
                raise ValueError(f"invalid Evidently drift statistic for {detail['column']}")
            detail["drift"] = reaches(detail["score"], policy.drift_distance)
    eligible = [item for item in details[:-1] if item["drift"] is not None]
    shifted = sum(item["drift"] for item in eligible)
    alerts = []
    if len(eligible) >= policy.minimum_drift_features and reaches(shifted / len(eligible), policy.drift_share):
        alerts.append("feature_drift")
    if details[-1]["drift"]:
        alerts.append("prediction_drift")
    if any(item["missingness_alert"] for item in details):
        alerts.append("missingness")
    if any(item["reference_invalid"] or item["current_invalid"] for item in details):
        alerts.append("invalid_values")
    return {"reference": bounds[0], "current": bounds[1], "eligible": enough, "alerts": alerts,
            "eligible_features": len(eligible), "shifted_features": shifted, "columns": details}, public
