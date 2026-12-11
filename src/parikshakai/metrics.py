"""Classification and equal-width reliability metrics with explicit degenerate cases."""

from . import ml_runtime

import numpy as np
from sklearn.metrics import (average_precision_score, balanced_accuracy_score, brier_score_loss,
                             confusion_matrix, f1_score, precision_recall_curve, precision_score,
                             recall_score, roc_auc_score)


def threshold_from_validation(y, p) -> float:
    if not np.any(y):
        return 1.0000001
    precision, recall, thresholds = precision_recall_curve(y, p)
    f1 = 2 * precision[:-1] * recall[:-1] / np.maximum(precision[:-1] + recall[:-1], 1e-15)
    # Highest threshold breaks an F1 tie deterministically.
    return float(thresholds[np.flatnonzero(f1 == f1.max())[-1]])


def evaluate_metrics(y, p, threshold) -> dict:
    if not len(y):
        return {"records": 0, "reason": "no observations"}
    predicted = p >= threshold
    bins = []
    assignments = np.minimum((p * 10).astype(int), 9)
    for index in range(10):
        mask = assignments == index
        bins.append({"lower": index / 10, "upper": (index + 1) / 10,
                     "records": int(mask.sum()),
                     "mean_probability": float(p[mask].mean()) if mask.any() else None,
                     "observed_failure_rate": float(y[mask].mean()) if mask.any() else None})
    two_classes = len(np.unique(y)) == 2
    return {
        "records": len(y), "failures": int(y.sum()), "prevalence": float(y.mean()),
        "average_precision": float(average_precision_score(y, p)) if y.any() else None,
        "roc_auc": float(roc_auc_score(y, p)) if two_classes else None,
        "precision": float(precision_score(y, predicted, zero_division=0)),
        "recall": float(recall_score(y, predicted, zero_division=0)),
        "f1": float(f1_score(y, predicted, zero_division=0)),
        "balanced_accuracy": float(balanced_accuracy_score(y, predicted)) if two_classes else None,
        "brier_score": float(brier_score_loss(y, p)),
        "confusion_matrix": confusion_matrix(y, predicted, labels=[0, 1]).tolist(),
        "threshold": threshold,
        "expected_calibration_error": sum(b["records"] / len(y) * abs(
            b["mean_probability"] - b["observed_failure_rate"]) for b in bins if b["records"]),
        "reliability_bins": bins,
        "limitation": None if two_classes else "single-class cohort; ROC-AUC and balanced accuracy undefined",
    }
