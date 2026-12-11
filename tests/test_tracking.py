import json
import random
import shutil
import tomllib
from dataclasses import asdict
from pathlib import Path

import pytest
import yaml

from parikshakai import ml_runtime
from parikshakai.cli import main
from parikshakai.features import FEATURES, digest, load_snapshot
from parikshakai.m3_inputs import load_holdout
from parikshakai.registry import register_historical, verify_registered
from parikshakai.replay import benchmark_dataset
from parikshakai.sources import Config
from parikshakai.tracking import HISTORICAL, LIVE, TrackingStore, import_historical, local_artifact_path, tracking_uri


@pytest.fixture(scope="module")
def live_workflow(tmp_path_factory):
    directory = tmp_path_factory.mktemp("tracking")
    raw_dir = directory / "raw"
    raw_dir.mkdir()
    raw_csv = raw_dir / "fixture.csv"
    generator = random.Random(0)
    lines = ["Id;Name;Duration;LastRun;LastResults;Verdict;Cycle"]
    for cycle in range(1, 21):
        for case in range(8):
            failed = int(generator.random() < (0.25 if (case + cycle) % 5 else 0.8))
            lines.append(f"{len(lines)};{case + 1};10;;[];{failed};{cycle}")
    raw_csv.write_text("\n".join(lines) + "\n")
    config_path = directory / "dataset.toml"
    config_path.write_text(f'''
raw_dir = "raw"
output_dir = "normalized"
[split]
train_percent = 60
validation_percent = 20
[datasets.fixture]
filename = "fixture.csv"
revision = "fixture-v1"
url = "{raw_csv.as_uri()}"
size_bytes = {raw_csv.stat().st_size}
sha256 = "{digest(raw_csv)}"
published_records = 160
''')
    output = directory / "m2"
    base = ["--config", str(config_path)]
    uri = f"sqlite:///{directory / 'live' / 'tracking.db'}"
    tracking_args = ["--output", str(output), "--tracking-uri", uri]
    assert main([*base, "ingest"]) == 0
    assert main([*base, "train", *tracking_args, "--max-trials", "1"]) == 0
    assert main([*base, "evaluate", *tracking_args]) == 0
    config = Config.read(config_path)
    benchmark = directory / "m3"
    benchmark.mkdir()
    benchmark_dataset(load_holdout(config, "fixture", output), benchmark / "fixture")
    return config, output, benchmark, uri


def test_tracking_uri_and_experiment_names(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("MLFLOW_TRACKING_URI", raising=False)
    assert tracking_uri() == f"sqlite:///{tmp_path / 'data/mlflow/tracking.db'}"
    monkeypatch.setenv("MLFLOW_TRACKING_URI", "http://127.0.0.1:5000/")
    assert tracking_uri() == "http://127.0.0.1:5000"
    assert tracking_uri("sqlite:///custom/tracking.db") == f"sqlite:///{tmp_path / 'custom/tracking.db'}"
    for invalid in ("sqlite:///:memory:", "file:///tmp/mlruns", "https://remote.example", "sqlite:///path?mode=ro"):
        with pytest.raises(ValueError, match="tracking URI"):
            tracking_uri(invalid)
    store = TrackingStore("sqlite:///custom/tracking.db")
    ids = [store.ensure_experiment(dataset) for dataset in ("paintcontrol", "iofrol")]
    assert len(set(ids)) == 2
    experiments = {item.name: item for item in store.list_experiments()}
    assert experiments["ABB Paint Control"].experiment_id == ids[0]
    artifact_root = local_artifact_path(experiments["ABB IOF/ROL"].artifact_location)
    assert artifact_root == tmp_path / "custom" / "artifacts" / "iofrol"


def test_live_training_and_evaluation_report(live_workflow):
    config, m2, _, uri = live_workflow
    store = TrackingStore(uri)
    experiment = store.ensure_experiment("fixture")
    runs = store.client.search_runs([experiment])
    selection = json.loads((m2 / "fixture" / "selection.json").read_text())
    assert len(runs) == 7
    assert len(selection["tuning_trials"]) == 1
    run = next(item for item in runs if item.data.tags["parikshakai.strategy"] == "xgboost_tuned")
    assert run.info.status == "FINISHED"
    assert run.data.tags["parikshakai.origin"] == LIVE
    assert run.data.params["seed"] == "42"
    assert run.data.params["model.max_depth"] == "2"
    assert run.data.params["splits.holdout.first_cycle"] == "17"
    assert run.data.params["calibration.method"] in {"none", "sigmoid_on_logit"}
    assert json.loads(run.data.params["ordered_features"]) == list(FEATURES)
    metrics = store.experiment_metrics(run.info.run_id)
    assert metrics["validation_selection.records"] == 16
    assert metrics["holdout.records"] == 32
    assert metrics["training.wall_seconds"] > 0
    assert metrics["holdout.inference.median_batch_seconds"] > 0
    assert metrics["model_size_bytes"] > 0
    lineage = store.dataset_lineage(run.info.run_id)
    assert lineage == selection["manifest"]
    assert lineage["source"] == asdict(config.datasets["fixture"])
    assert lineage["features_sha256"] == digest(m2 / "fixture" / "features.csv")
    assert run.data.tags["parikshakai.evaluation_sha256"]


def test_historical_import_preserves_artifact_hashes_and_is_idempotent(live_workflow, tmp_path):
    config, m2, m3, _ = live_workflow
    store = TrackingStore(f"sqlite:///{tmp_path / 'tracking.db'}")
    runs = import_historical(store, config, ["fixture"], m2, m3)["fixture"]
    assert len(runs) == 7
    assert import_historical(store, config, ["fixture"], m2, m3) == {"fixture": runs}
    assert len(store.client.search_runs([store.ensure_experiment("fixture")])) == 7
    run_id = runs["smoothed"]
    run = store.client.get_run(run_id)
    assert run.data.tags["parikshakai.origin"] == HISTORICAL
    assert run.data.tags["parikshakai.validation_selected"] == "false"
    assert run.data.metrics["schedule.execution.budget_100.pooled_recall"] == 1
    assert run.data.metrics["schedule.execution.macro_apfd_style"] is not None
    assert store.dataset_lineage(run_id)["source"]["sha256"] == config.datasets["fixture"].sha256
    hashes = json.loads(store.download(run_id, "lineage/artifact_sha256.json", str(tmp_path)).read_text())
    path = "holdout/strategy/holdout_predictions.csv"
    predictions = m2 / "fixture" / "smoothed" / "holdout_predictions.csv"
    assert hashes[path] == digest(predictions) == digest(store.download(run_id, path, str(tmp_path)))
    assert hashes["model_bundle/bundle.joblib"] == digest(m2 / "fixture" / "smoothed" / "bundle.joblib")
    copied = tmp_path / "copy"
    shutil.copytree(m2, copied)
    with (copied / "fixture" / "validation_metrics.csv").open("a") as output:
        output.write("\n")
    with pytest.raises(ValueError, match="different artifact bytes"):
        import_historical(store, config, ["fixture"], copied, m3)


def test_registry_versions_aliases_and_prediction_equivalence(live_workflow, tmp_path):
    config, m2, _, _ = live_workflow
    store = TrackingStore(f"sqlite:///{tmp_path / 'tracking.db'}")
    runs = import_historical(store, config, ["fixture"], m2, None)["fixture"]
    aliases = register_historical(store, "fixture", m2 / "fixture", runs)
    assert aliases == {"validation-selected": 1, "historical-reference": 2}
    assert register_historical(store, "fixture", m2 / "fixture", runs) == aliases
    versions = store.list_model_versions("fixture")
    assert len(versions) == 2
    assert store.resolve_alias("fixture", "validation-selected").run_id == runs["xgboost_tuned"]
    assert store.resolve_alias("fixture", "historical-reference").run_id == runs["smoothed"]
    assert all(version.tags["parikshakai.source_sha256"] == config.datasets["fixture"].sha256 for version in versions)
    for measured in verify_registered(store, config, ["fixture"], m2)["fixture"].values():
        assert measured["records"] == 32
        assert measured["max_absolute_error"] <= measured["absolute_tolerance"]

    version = store.resolve_alias("fixture", "validation-selected")
    bundle = local_artifact_path(version.source) / "data" / "bundle" / "bundle.joblib"
    bundle.write_bytes(b"corrupted bundle")
    with pytest.raises(ValueError, match="registry bundle fingerprint mismatch"):
        store.load_selected_model("fixture")
    bundle.unlink()
    with pytest.raises(FileNotFoundError):
        store.load_selected_model("fixture")


@pytest.mark.parametrize("mutation", ["missing", "corrupted"])
def test_historical_import_rejects_damaged_bundle(live_workflow, tmp_path, mutation):
    config, m2, _, _ = live_workflow
    copied = tmp_path / "m2"
    shutil.copytree(m2, copied)
    bundle = copied / "fixture" / "constant" / "bundle.joblib"
    store = TrackingStore(f"sqlite:///{tmp_path / 'tracking.db'}")
    if mutation == "missing":
        bundle.unlink()
        with pytest.raises(FileNotFoundError):
            import_historical(store, config, ["fixture"], copied, None)
    else:
        bundle.write_bytes(b"corrupted bundle")
        with pytest.raises(ValueError, match="frozen model bundle fingerprint mismatch"):
            import_historical(store, config, ["fixture"], copied, None)
    assert all(not store.client.search_runs([exp.experiment_id]) for exp in store.list_experiments())


def test_frozen_recipe_refits_without_search(live_workflow, tmp_path, monkeypatch):
    from parikshakai import experiments

    config, m2, _, _ = live_workflow
    selection = json.loads((m2 / "fixture" / "selection.json").read_text())
    rows, _ = load_snapshot(config.output_dir / "fixture.sqlite3", config.datasets["fixture"])
    expected = selection["models"]["xgboost_tuned"]["params"]
    recipe = {"source_sha256": selection["manifest"]["source"]["sha256"], "xgboost_tuned": expected,
              "run_id": selection["run_id"], "selected_strategy": selection["selected_strategy"]}
    original_fit = experiments.fit_bundle
    tuned_fits = []

    def record_fit(strategy, x, y, params=None):
        if strategy == "xgboost_tuned":
            tuned_fits.append(params)
        return original_fit(strategy, x, y, params)

    monkeypatch.setattr(experiments, "fit_bundle", record_fit)
    report = experiments.train(rows, selection["manifest"], tmp_path, frozen_recipe=recipe)
    assert tuned_fits == [expected]
    assert report["tuning_trials"] == []
    assert report["config"]["reproduces_frozen_run"] == selection["run_id"]
    assert report["selected_strategy"] == selection["selected_strategy"] == "xgboost_tuned"
    assert (report["models"]["xgboost_tuned"]["validation_selection"]
            == selection["models"]["xgboost_tuned"]["validation_selection"])


def test_dvc_pipeline_paths_parameters_and_raw_pointers():
    root = Path(__file__).resolve().parents[1]
    config = Config.read(root / "config" / "abb.toml")
    stages = yaml.safe_load((root / "dvc.yaml").read_text())["stages"]
    recipe = tomllib.loads((root / "config" / "m4-reproduction.toml").read_text())["datasets"]
    assert list(stages) == ["ingest", "features", "train", "evaluate", "benchmark"]
    outputs = [Path(*stage["outs"]) for stage in stages.values()]
    assert all(path.is_relative_to("data/m4-reproduction") for path in outputs)
    assert all(not a.is_relative_to(b) for a in outputs for b in outputs if a != b)
    for index, stage in enumerate(stages.values()):
        assert stage["cmd"].startswith("uv run --locked parikshakai")
        assert outputs[index].as_posix() not in stage["deps"]
        if index:
            assert outputs[index - 1].as_posix() in stage["deps"]
    assert "--frozen-recipe config/m4-reproduction.toml" in stages["train"]["cmd"]
    assert "--max-trials" not in stages["train"]["cmd"]
    for dataset, source in config.datasets.items():
        assert recipe[dataset]["source_sha256"] == source.sha256
        pointer = yaml.safe_load((root / "data" / "raw" / f"{source.filename}.dvc").read_text())["outs"][0]
        assert pointer["path"] == source.filename
        assert pointer["size"] == source.size_bytes
        assert f"data/raw/{source.filename}" in stages["ingest"]["deps"]
