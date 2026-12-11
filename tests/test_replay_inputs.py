import csv
import hashlib
import json

import pytest

from parikshakai.features import digest, export_features, write_csv, write_json
from parikshakai.ingest import ingest
from parikshakai.m3_inputs import PREDICTION_FIELDS, load_holdout
from parikshakai.replay import benchmark_dataset
from parikshakai.sources import Config, Dataset, SplitPolicy

FIXTURE_STRATEGIES = (
    "constant", "historical", "smoothed", "logistic", "random_forest", "xgboost_default", "xgboost_tuned",
)


@pytest.fixture
def artifacts(tmp_path):
    raw = tmp_path / "raw"
    raw.mkdir()
    raw_csv = raw / "fixture.csv"
    raw_csv.write_text(
        "Id;Name;Duration;LastRun;LastResults;Verdict;Cycle\n"
        "1;01;10;;[];0;1\n"
        "2;01;22;;[0];1;2\n"
        "3;01;26;;[1,0];0;2\n"
        "4;01;30;;[0,1,0];1;3\n"
        "5;01;100;;[1,0,1,0];0;4\n"
        "6;01;200;;[0,1,0,1,0];1;4\n"
        "7;88;15;;[];1;4\n",
    )
    source = Dataset("fixture", raw_csv.name, "fixture-v1", raw_csv.as_uri(),
                     raw_csv.stat().st_size, digest(raw_csv), 7)
    config = Config(raw, tmp_path / "normalized", SplitPolicy(50, 25), {"fixture": source})
    snapshot = ingest(config, source)
    root = tmp_path / "predictions"
    directory = root / "fixture"
    _, manifest = export_features(snapshot, directory, source)
    settings = {"model_version": "fixture-v1"}
    run_id = hashlib.sha256(json.dumps({"manifest": manifest, "config": settings}, sort_keys=True).encode()).hexdigest()[:16]
    models, predictions = {}, []
    for strategy in FIXTURE_STRATEGIES:
        model = directory / strategy
        model.mkdir()
        bundle = model / "bundle.joblib"
        bundle.write_bytes(f"fixture bytes, deliberately not loadable: {strategy}".encode())
        models[strategy] = {"bundle_sha256": digest(bundle), "calibration": {}, "validation_selection": {}}
        write_json(model / "metadata.json", {
            "run_id": run_id, "dataset": "fixture", "dataset_fingerprint": source.sha256,
            "snapshot_sha256": manifest["snapshot_sha256"], "feature_version": manifest["feature_version"],
            "ordered_features": manifest["ordered_features"], "splits": manifest["splits"], "config": settings,
            "model_version": "fixture-v1", "calibration": {}, "validation_metrics": {},
        })
        established, cold = {
            "constant": (1 / 3, 1 / 3), "historical": (0.5, 1 / 3), "smoothed": (0.5, 0.5),
        }.get(strategy, (0.7, 0.3))
        rows = [
            dict(zip(PREDICTION_FIELDS, ("fixture", strategy, key, case, 4, verdict, prob, int(prob >= 0.5), is_cold)))
            for key, case, verdict, prob, is_cold in (
                (5, "01", 0, established, 0), (6, "01", 1, established, 0), (7, "88", 1, cold, 1),
            )
        ]
        write_csv(model / "holdout_predictions.csv", rows)
        predictions.extend(rows)
    selection = directory / "selection.json"
    write_json(selection, {
        "manifest": manifest, "run_id": run_id, "config": settings, "dataset": "fixture",
        "selected_strategy": "xgboost_tuned", "models": models, "holdout_used_for_selection": False,
    })
    write_json(directory / "holdout_report.json", {
        "dataset": "fixture", "run_id": run_id, "selected_strategy": "xgboost_tuned",
        "selection_sha256": digest(selection), "holdout": manifest["splits"]["holdout"], "models": models,
    })
    write_csv(directory / "holdout_predictions.csv", predictions)
    return config, root, directory


def test_validate_and_benchmark_independent_fixture(artifacts, tmp_path):
    config, root, _ = artifacts
    holdout = load_holdout(config, "fixture", root)
    assert holdout.fingerprints["combined_prediction_rows"] == 21
    assert holdout.fingerprints["frozen_selected_strategy"] == "xgboost_tuned"
    (cycle,) = holdout.cycles
    established, repeat, cold = cycle.candidates["historical"]
    assert established.test_case_id == repeat.test_case_id == "01"
    assert established.probability == repeat.probability == 0.5
    assert cold.probability == 1 / 3 and cycle.candidates["smoothed"][-1].probability == 0.5
    assert all(candidate.estimated_cost is None for candidate in (established, repeat, cold))
    assert holdout.runtime["covered_holdout_executions"] == 2
    assert holdout.runtime["matches_current_exported_value"] == 0
    assert holdout.runtime["median_absolute_relative_difference_vs_exported_field"] == pytest.approx((0.7 + 0.85) / 2)
    directory = tmp_path / "benchmark"
    benchmark_dataset(holdout, directory)
    report = json.loads((directory / "dataset_summary.json").read_text())
    assert report["repeat_counts"]["mixed_verdict_groups"] == 1
    assert report["repeat_counts"]["holdout_case_cycle_candidates"] == 2
    assert report["repeat_counts"]["failing_case_cycle_events"] == 2
    row = next(row for row in report["budget_metrics"] if row["strategy"] == "constant" and row["budget_percent"] == 100)
    assert (row["selected"], row["detected"], row["pooled_recall"], row["macro_precision"]) == (3, 2, 1, 2 / 3)
    row = next(row for row in report["budget_metrics"] if row["strategy"] == "constant" and row["budget_percent"] == 10)
    assert row["selected"] == 0 and row["pooled_precision"] is None and row["pooled_recall"] == 0
    with (directory / "random_seed_results.csv").open(newline="") as stream:
        assert len(list(csv.DictReader(stream))) == 100


@pytest.mark.parametrize(("mutation", "message"), [
    ("missing", "incomplete holdout coverage"), ("duplicate", "duplicate execution"),
    ("label", "verdict or cold-start mismatch"), ("case", "verdict or cold-start mismatch"),
    ("cycle", "verdict or cold-start mismatch"), ("identity", "invalid holdout prediction"),
    ("nan", "invalid failure probability"), ("blank", "invalid holdout prediction"),
    ("disagreement", "combined and per-strategy predictions disagree"),
])
def test_invalid_prediction_exports(artifacts, mutation, message):
    config, root, directory = artifacts
    path = directory / "holdout_predictions.csv"
    with path.open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    if mutation == "missing":
        rows.pop()
    elif mutation == "duplicate":
        rows.append(rows[-1])
    else:
        column, value = {
            "label": ("actual_verdict", "0"), "case": ("test_case_id", "missing"),
            "cycle": ("cycle_id", "3"), "identity": ("execution_id", "100"),
            "nan": ("predicted_failure_probability", "nan"), "blank": ("predicted_failure_probability", ""),
            "disagreement": ("predicted_failure_probability", "0.4"),
        }[mutation]
        rows[-1][column] = value
    write_csv(path, rows)
    with pytest.raises(ValueError, match=message):
        load_holdout(config, "fixture", root)


@pytest.mark.parametrize(("target", "message"), [
    ("source", "source integrity check failed"), ("snapshot", "fingerprint/schema mismatch"),
    ("features", "fingerprint/schema mismatch"), ("selection", "frozen run"),
    ("bundle", "bundle fingerprint mismatch"), ("metadata", "model metadata mismatch"),
])
def test_invalid_fingerprints(artifacts, target, message):
    config, root, directory = artifacts
    paths = {
        "source": config.raw_dir / "fixture.csv", "snapshot": config.output_dir / "fixture.sqlite3",
        "features": directory / "features.csv", "selection": directory / "selection.json",
        "bundle": directory / "logistic/bundle.joblib", "metadata": directory / "logistic/metadata.json",
    }
    path = paths[target]
    if target == "metadata":
        value = json.loads(path.read_text())
        value["run_id"] = "wrong"
        write_json(path, value)
    else:
        with path.open("ab") as stream:
            stream.write(b"\n")
    with pytest.raises(ValueError, match=message):
        load_holdout(config, "fixture", root)
