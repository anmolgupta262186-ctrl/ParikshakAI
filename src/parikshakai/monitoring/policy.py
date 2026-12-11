"""Frozen policy parameters and pure decision rules."""

from dataclasses import dataclass, fields
from pathlib import Path
import math
import tomllib


@dataclass(frozen=True)
class Policy:
    version: str
    reference_cycles: int
    batch_cycles: int
    minimum_window_cycles: int
    minimum_window_rows: int
    minimum_column_rows: int
    minimum_monitor_class: int
    drift_distance: float
    minimum_drift_features: int
    drift_share: float
    missingness_increase: float
    prevalence_change: float
    recall_drop: float
    ap_drop: float
    brier_increase: float
    ece_increase: float
    sustained_windows: int
    periodic_cycles: int
    cooldown_cycles: int
    minimum_new_cycles: int
    training_cycles: int
    calibration_cycles: int
    comparison_cycles: int
    minimum_fit_rows: int
    minimum_fit_class: int
    minimum_failure_cycles: int
    recall_margin: float
    baseline_recall_loss: float
    baseline_interval_loss: float
    ap_loss: float
    brier_loss: float
    ece_loss: float
    bootstrap_samples: int
    bootstrap_block: int
    bootstrap_lower_quantile: float

    def __post_init__(self):
        for field in fields(self):
            value = getattr(self, field.name)
            if field.type is int and (type(value) is not int or value < 1):
                raise ValueError(f"{field.name} must be a positive integer")
            if field.type is float and (type(value) not in (float, int) or not 0 < value <= 1):
                raise ValueError(f"{field.name} must be in (0, 1]")
        if not isinstance(self.version, str) or not self.version.strip():
            raise ValueError("policy version is required")
        if not (
            self.minimum_window_cycles <= min(self.batch_cycles, self.reference_cycles)
            and self.minimum_failure_cycles <= self.comparison_cycles
            and self.comparison_cycles % self.bootstrap_block == 0
            and self.comparison_cycles // self.bootstrap_block >= 2
            and self.bootstrap_lower_quantile < 0.5
            and self.minimum_drift_features <= 13
        ):
            raise ValueError("inconsistent policy windows or thresholds")

    @classmethod
    def read(cls, path=Path("config/m7.toml")):
        return cls(**tomllib.loads(path.read_text()))


def reaches(value, threshold):
    return value >= threshold or math.isclose(value, threshold, rel_tol=0, abs_tol=1e-12)


def signals(drift, current, reference, policy):
    alerts = list(drift["alerts"])
    enough = all(m["failures"] >= policy.minimum_monitor_class
                 and m["records"] - m["failures"] >= policy.minimum_monitor_class
                 for m in (current, reference))
    if drift["eligible"]:
        if reaches(abs(current["prevalence"] - reference["prevalence"]), policy.prevalence_change):
            alerts.append("prevalence_change")
        if enough:
            if any(reaches(reference[key] - current[key], threshold) for key, threshold in (
                ("recall20", policy.recall_drop), ("average_precision", policy.ap_drop)
            )):
                alerts.append("performance")
            if any(reaches(current[key] - reference[key], threshold) for key, threshold in (
                ("brier_score", policy.brier_increase), ("expected_calibration_error", policy.ece_increase)
            )):
                alerts.append("calibration")
    return alerts


class TriggerState:
    def __init__(self, strategy):
        if strategy not in {"periodic", "triggered"}:
            raise ValueError("unknown adaptive strategy")
        self.strategy = strategy
        self.last_attempt = 0
        self.reset()

    def reset(self):
        self.streaks = dict.fromkeys(("feature_drift", "performance", "calibration"), 0)

    def evaluate(self, policy, completed, alerts, evidence_issue, *, final=False):
        since = completed - self.last_attempt
        self.streaks = {key: count + 1 if key in alerts else 0 for key, count in self.streaks.items()}
        reasons = (["scheduled"] if since >= policy.periodic_cycles else []) if self.strategy == "periodic" else [
            key for key, count in self.streaks.items() if count >= policy.sustained_windows
        ]
        blockers = []
        if completed < policy.minimum_new_cycles:
            blockers.append("minimum new cycles")
        if self.last_attempt and since < policy.cooldown_cycles:
            blockers.append("cooldown")
        if evidence_issue:
            blockers.append(evidence_issue)
        if final:
            blockers.append("no next replay cycle")
        trigger = bool(reasons and not blockers)
        if trigger:
            self.last_attempt = completed
        return {"reasons": reasons, "blockers": blockers, "trigger": trigger,
                "completed_cycles": completed, "cycles_since_attempt": since,
                "streaks": self.streaks.copy()}
