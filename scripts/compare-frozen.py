"""Compare a fixed-recipe DVC run with trusted local frozen benchmark files."""

import argparse
import csv
import json
import math
from pathlib import Path

from parikshakai.features import digest

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("data", type=Path, help="reference directory containing normalized, m2 and m3")
parser.add_argument("reproduction", type=Path, help="DVC m4-reproduction directory")
args = parser.parse_args()
if not __debug__:
    parser.error("run with Python assertions enabled")
data = args.data
reproduction = args.reproduction


def read_json(path):
    return json.loads(path.read_text())


TOLERANCE = 1e-12
PROBABILITY = "predicted_failure_probability"


def compare_values(a, b):
    if isinstance(a, dict):
        assert a.keys() == b.keys()
        for key in a:
            compare_values(a[key], b[key])
    elif isinstance(a, list):
        for old, new in zip(a, b, strict=True):
            compare_values(old, new)
    elif isinstance(a, float):
        assert math.isclose(a, b, rel_tol=0, abs_tol=TOLERANCE), (a, b)
    else:
        assert a == b, (a, b)


def compare_predictions(a, b):
    records = changed = 0
    max_error = 0.0
    with a.open(newline="") as old, b.open(newline="") as new:
        for left, right in zip(csv.DictReader(old), csv.DictReader(new), strict=True):
            error = abs(float(left.pop(PROBABILITY)) - float(right.pop(PROBABILITY)))
            assert left == right and error <= TOLERANCE, (left, right, error)
            records += 1
            changed += error > 0
            max_error = max(max_error, error)
    return {"records": records, "last_bit_differences": changed, "max_absolute_error": max_error,
            "sha256_matches": digest(a) == digest(b)}


def stable_cycle_rows(path):
    with path.open(newline="") as stream:
        for row in csv.DictReader(stream):
            yield {name: value for name, value in row.items()
                   if name not in {"ranking_ns", "prefix_ns", "scheduler_ns"}}


results = {}
for dataset in ("paintcontrol", "iofrol"):
    original = data / "m2" / dataset
    features = reproduction / "features" / dataset
    training = reproduction / "training" / dataset
    evaluation = reproduction / "evaluation" / dataset
    before_schedule = data / "m3" / dataset
    after_schedule = reproduction / "scheduling" / dataset
    paths = (
        (data / "normalized" / f"{dataset}.sqlite3", reproduction / "normalized" / f"{dataset}.sqlite3"),
        (original / "feature_manifest.json", features / "feature_manifest.json"),
        (original / "features.csv", features / "features.csv"),
    )
    for reference, regenerated in paths:
        assert digest(reference) == digest(regenerated), regenerated

    old_selection = read_json(original / "selection.json")
    new_selection = read_json(training / "selection.json")
    assert new_selection["selected_strategy"] == old_selection["selected_strategy"] == "xgboost_tuned"
    assert new_selection["config"]["reproduces_frozen_run"] == old_selection["run_id"]
    assert new_selection["tuning_trials"] == []
    assert new_selection["config"]["versions"] == old_selection["config"]["versions"]
    assert new_selection["validation_selection"] == old_selection["validation_selection"]
    assert new_selection["validation_calibration"] == old_selection["validation_calibration"]
    old_metrics = read_json(original / "holdout_report.json")["models"]
    new_metrics = read_json(evaluation / "holdout_report.json")["models"]
    output = {"reproduction_run_id": new_selection["run_id"], "holdout_rows_per_strategy": new_metrics["constant"]["metrics"]["records"],
              "models": len(old_metrics), "probability_tolerance": TOLERANCE,
              "predictions": compare_predictions(original / "holdout_predictions.csv", evaluation / "holdout_predictions.csv"),
              "by_strategy": {},
              "max_effective_fit_threads": 0, "exact_scheduling_files": 0, "total_fit_seconds": 0.0}
    for strategy, model in new_selection["models"].items():
        for field in ("params", "calibration", "validation_selection", "train_descriptive"):
            compare_values(old_selection["models"][strategy][field], model[field])
        for field in ("metrics", "cold_start", "established"):
            compare_values(old_metrics[strategy][field], new_metrics[strategy][field])
        path = Path(strategy, "holdout_predictions.csv")
        output["by_strategy"][strategy] = compare_predictions(original / path, evaluation / path)
        output["max_effective_fit_threads"] = max(output["max_effective_fit_threads"],
                                                 *(pool["num_threads"] for pool in model["thread_pools_during_fit"]))
        assert all(pool["num_threads"] == 1 for pool in model["thread_pools_during_fit"] if pool["user_api"] == "blas")
        output["total_fit_seconds"] += model["training"]["wall_seconds"]
    assert output["max_effective_fit_threads"] <= 4

    excluded = {"fingerprints.json", "per_cycle.csv", "scheduler_latency.csv"}
    for path in before_schedule.iterdir():
        if path.name not in excluded:
            assert digest(path) == digest(after_schedule / path.name), path
            output["exact_scheduling_files"] += 1
    old_cycles = list(stable_cycle_rows(before_schedule / "per_cycle.csv"))
    new_cycles = list(stable_cycle_rows(after_schedule / "per_cycle.csv"))
    assert old_cycles == new_cycles
    output["scheduling_cycle_rows"] = len(new_cycles)
    results[dataset] = output

for name in ("cost_candidates.csv", "cost_validation.json"):
    assert digest(data / "m3" / "synthetic" / name) == digest(reproduction / "scheduling" / "synthetic" / name)
assert digest(data / "m3" / "protocol.json") == digest(reproduction / "scheduling" / "protocol.json")
print(json.dumps(results, indent=2))
