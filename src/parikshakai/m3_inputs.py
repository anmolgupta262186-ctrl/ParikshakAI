"""Evaluation adapter for the frozen M2 exports and pinned ABB snapshots."""

import csv
import hashlib
import json
import sqlite3
from collections import defaultdict
from contextlib import closing
from dataclasses import asdict, dataclass
from itertools import groupby
from pathlib import Path
from statistics import median

from .features import FEATURES, VERSION, digest
from .scheduling import Candidate
from .sources import Config, verify

STRATEGIES = (
    "constant", "historical", "smoothed", "logistic", "random_forest", "xgboost_default", "xgboost_tuned",
)
PREDICTION_FIELDS = (
    "dataset", "strategy", "execution_id", "test_case_id", "cycle_id", "actual_verdict",
    "predicted_failure_probability", "predicted_failure", "cold_start",
)


@dataclass(frozen=True)
class Cycle:
    cycle_id: int
    candidates: dict[str, tuple[Candidate, ...]]
    verdicts: dict[int, int]


@dataclass(frozen=True)
class Holdout:
    dataset: str
    cycles: tuple[Cycle, ...]
    fingerprints: dict
    runtime: dict


def _read_predictions(path: Path, dataset: str, allowed: tuple[str, ...], expected: dict, prevalence: float) -> dict:
    predictions = {strategy: {} for strategy in allowed}
    with path.open(newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != list(PREDICTION_FIELDS):
            raise ValueError(f"{path}: invalid M2 prediction columns")
        for row in reader:
            try:
                if None in row or row["dataset"] != dataset or row["strategy"] not in predictions:
                    raise ValueError("unexpected dataset, strategy or extra values")
                strategy = row["strategy"]
                key = int(row["execution_id"])
                cycle, case, verdict, runs, failures = expected[key]
                cold = int(runs == 0)
                if (int(row["cycle_id"]), row["test_case_id"], int(row["actual_verdict"]),
                        int(row["cold_start"])) != (cycle, case, verdict, cold):
                    raise ValueError(f"execution {key}: cycle, case, verdict or cold-start mismatch")
                if key in predictions[strategy]:
                    raise ValueError(f"duplicate execution {key} for {strategy}")
                candidate = Candidate(key, case, float(row["predicted_failure_probability"]))
                historical = {
                    "constant": prevalence,
                    "historical": failures / runs if runs else prevalence,
                    "smoothed": (failures + 1) / (runs + 2),
                }
                if strategy in historical and candidate.probability != historical[strategy]:
                    raise ValueError(f"execution {key}: {strategy} probability differs from frozen history")
                predicted_failure = int(row["predicted_failure"])
                if predicted_failure not in (0, 1):
                    raise ValueError("invalid thresholded prediction")
                predictions[strategy][key] = candidate, predicted_failure
            except (ValueError, KeyError, TypeError) as error:
                raise ValueError(f"{path}:{reader.line_num}: invalid holdout prediction ({error})") from error
    for strategy, rows in predictions.items():
        if rows.keys() != expected.keys():
            raise ValueError(f"{path}: incomplete holdout coverage for {strategy}")
    return predictions


def _runtime_audit(db: sqlite3.Connection, duration_manifest: dict) -> dict:
    rows = db.execute("""
        SELECT cycle_id, split, test_case_id, source_duration
        FROM executions JOIN cycles USING (cycle_id)
        WHERE split IS NOT NULL ORDER BY cycle_id, execution_id
    """)
    latest = {}
    case_bounds = {}
    holdout_rows = 0
    covered = 0
    exact_matches = 0
    errors = []
    for _, group in groupby(rows, key=lambda row: row[0]):
        current = defaultdict(list)
        for _, split, case, duration in group:
            low, high = case_bounds.get(case, (duration, duration))
            case_bounds[case] = (min(low, duration), max(high, duration))
            current[case].append(duration)
            if split == "holdout":
                holdout_rows += 1
                if case in latest:
                    covered += 1
                    exact_matches += latest[case] == duration
                    errors.append(abs(latest[case] - duration) / duration)
        latest.update({case: median(values) for case, values in current.items()})
    return {
        "status": "industrial cost replay deferred",
        "estimate": "Median exported duration for the same case in its most recent strictly earlier eligible cycle",
        "holdout_executions": holdout_rows,
        "prior_estimate_coverage": covered / holdout_rows,
        "covered_holdout_executions": covered,
        "no_prior_estimate": holdout_rows - covered,
        "matches_current_exported_value": exact_matches,
        "median_absolute_relative_difference_vs_exported_field": median(errors) if errors else None,
        "observed_cases": len(case_bounds),
        "cases_with_varying_duration": sum(low != high for low, high in case_bounds.values()),
        "source_min": duration_manifest["min"],
        "source_max": duration_manifest["max"],
        "runtime_units": None,
        "export_documentation": (
            "https://github.com/yourkevin/atcs-data/blob/85bae8b6dd58ef7d49c4c15690ba628a5187d4f7/README.md"
        ),
        "reason": (
            "Duration is an approximate per-case field. Units, estimation window and pre-cycle availability "
            "are unverified. Agreement with the same export field cannot establish per-run runtime accuracy."
        ),
        "apfdc": None,
    }


def _cohort(expected: dict) -> dict:
    cycles = {row[0] for row in expected.values()}
    if not cycles:
        raise ValueError("empty frozen holdout")
    failures = sum(row[2] for row in expected.values())
    return {
        "records": len(expected), "cycles": len(cycles), "first_cycle": min(cycles), "last_cycle": max(cycles),
        "failures": failures, "failure_prevalence": failures / len(expected),
        "cold_start_records": sum(row[3] == 0 for row in expected.values()),
    }


def load_holdout(config: Config, dataset: str, root: Path, *,
                 trained: Path | None = None, features: Path | None = None) -> Holdout:
    directory = root / dataset
    training_dir = directory if trained is None else trained / dataset
    feature_dir = directory if features is None else features / dataset
    source = config.datasets[dataset]
    with (config.raw_dir / source.filename).open("rb") as stream:
        verify(stream, source)
    selection_path = training_dir / "selection.json"
    selection_hash = digest(selection_path)
    selection = json.loads(selection_path.read_text())
    manifest = json.loads((feature_dir / "feature_manifest.json").read_text())
    report = json.loads((directory / "holdout_report.json").read_text())
    snapshot = config.output_dir / f"{dataset}.sqlite3"
    snapshot_hash = digest(snapshot)
    features_hash = digest(feature_dir / "features.csv")

    if (
        selection["manifest"] != manifest
        or selection["dataset"] != dataset or report["dataset"] != dataset or manifest["dataset"] != dataset
        or manifest["source"] != asdict(source)
        or manifest["snapshot_sha256"] != snapshot_hash or manifest["features_sha256"] != features_hash
        or manifest["ordered_features"] != list(FEATURES) or manifest["feature_version"] != VERSION
    ):
        raise ValueError(f"{dataset}: frozen source, snapshot or feature fingerprint/schema mismatch")
    run_id = hashlib.sha256(json.dumps(
        {"manifest": manifest, "config": selection["config"]}, sort_keys=True
    ).encode()).hexdigest()[:16]
    if (
        run_id != selection["run_id"] or run_id != report["run_id"]
        or selection_hash != report["selection_sha256"]
        or selection["holdout_used_for_selection"] is not False
        or selection["selected_strategy"] not in STRATEGIES
        or report["selected_strategy"] != selection["selected_strategy"]
        or set(selection["models"]) != set(STRATEGIES) or set(report["models"]) != set(STRATEGIES)
    ):
        raise ValueError(f"{dataset}: inconsistent frozen run or model selection metadata")

    with closing(sqlite3.connect(f"{snapshot.resolve().as_uri()}?mode=ro", uri=True)) as db:
        partitions = dict(db.execute("SELECT cycle_id, split FROM cycles WHERE split IS NOT NULL ORDER BY cycle_id"))
        if partitions != config.split.assign(list(partitions)):
            raise ValueError(f"{dataset}: snapshot cycle assignments do not match chronological split policy")
        stats = db.execute("""
            SELECT split, COUNT(*), COUNT(DISTINCT cycle_id), MIN(cycle_id), MAX(cycle_id), SUM(failed)
            FROM executions JOIN cycles USING (cycle_id) WHERE split IS NOT NULL GROUP BY split
        """)
        keys = ("records", "cycles", "first_cycle", "last_cycle", "failures")
        for split, *observed in stats:
            if observed != [manifest["splits"][split][key] for key in keys]:
                raise ValueError(f"{dataset}: snapshot {split} boundaries or counts differ from frozen manifest")
        expected = {
            key: (cycle, case, verdict, runs, failures)
            for key, cycle, case, verdict, runs, failures in db.execute("""
                SELECT e.execution_id, e.cycle_id, e.test_case_id, e.failed,
                       f.prior_observed_runs, f.prior_observed_failures
                FROM executions AS e JOIN cycles USING (cycle_id)
                JOIN model_features AS f ON f.execution_id = e.execution_id
                WHERE split = 'holdout' ORDER BY e.cycle_id, e.execution_id
            """)
        }
        runtime = _runtime_audit(db, manifest["duration_audit"])
    cohort = _cohort(expected)
    if cohort != report["holdout"] or cohort != manifest["splits"]["holdout"]:
        raise ValueError(f"{dataset}: holdout snapshot and frozen cohort disagree")

    combined = directory / "holdout_predictions.csv"
    prevalence = manifest["splits"]["train"]["failure_prevalence"]
    predictions = _read_predictions(combined, dataset, STRATEGIES, expected, prevalence)
    models = {}
    for strategy in STRATEGIES:
        model_dir = training_dir / strategy
        entry = selection["models"][strategy]
        bundle_hash = digest(model_dir / "bundle.joblib")
        if bundle_hash != entry["bundle_sha256"]:
            raise ValueError(f"{dataset}/{strategy}: frozen model bundle fingerprint mismatch")
        metadata_path = model_dir / "metadata.json"
        metadata = json.loads(metadata_path.read_text())
        expected_metadata = {
            "run_id": run_id, "dataset": dataset, "dataset_fingerprint": source.sha256,
            "snapshot_sha256": snapshot_hash, "feature_version": VERSION, "ordered_features": list(FEATURES),
            "splits": manifest["splits"], "config": selection["config"],
            "model_version": selection["config"]["model_version"],
            "calibration": entry["calibration"], "validation_metrics": entry["validation_selection"],
        }
        if any(metadata[key] != value for key, value in expected_metadata.items()):
            raise ValueError(f"{dataset}/{strategy}: model metadata mismatch")
        sidecar = directory / strategy / "holdout_predictions.csv"
        if _read_predictions(sidecar, dataset, (strategy,), expected, prevalence)[strategy] != predictions[strategy]:
            raise ValueError(f"{dataset}/{strategy}: combined and per-strategy predictions disagree")
        models[strategy] = {
            "bundle_sha256": bundle_hash, "metadata_sha256": digest(metadata_path),
            "holdout_predictions_sha256": digest(sidecar), "executions": len(expected),
        }

    cycles = []
    for cycle, keys_in_cycle in groupby(expected, key=lambda key: expected[key][0]):
        keys_in_cycle = tuple(keys_in_cycle)
        cycles.append(Cycle(
            cycle,
            {strategy: tuple(predictions[strategy][key][0] for key in keys_in_cycle) for strategy in STRATEGIES},
            {key: expected[key][2] for key in keys_in_cycle},
        ))
    fingerprints = {
        "dataset": dataset, "source_sha256": source.sha256, "source_revision": source.revision,
        "snapshot_sha256": snapshot_hash, "features_sha256": features_hash,
        "selection_sha256": selection_hash, "holdout_predictions_sha256": digest(combined),
        "run_id": run_id, "frozen_selected_strategy": selection["selected_strategy"], "models": models,
        "holdout": cohort, "cycle_ids": [cycle.cycle_id for cycle in cycles],
        "combined_prediction_rows": len(expected) * len(STRATEGIES),
        "validation": "passed",
        "prediction_provenance": (
            "Combined and per-strategy predictions agree and identities match the pinned snapshot. "
            "M2 did not freeze a hash of its probability exports; M3 records the consumed bytes."
        ),
    }
    return Holdout(dataset, tuple(cycles), fingerprints, runtime)
