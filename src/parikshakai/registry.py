"""MLflow pyfunc loader and local registry for frozen probability bundles."""

from . import ml_runtime

import importlib.metadata
import json
import re
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

import joblib
import numpy as np
import pandas as pd
from mlflow import pyfunc
from mlflow.exceptions import MlflowException
from mlflow.models import ModelSignature
from mlflow.types import ColSpec, Schema

from .features import FEATURES, VERSION, digest, write_json
from .models import Bundle
from .tracking import HISTORICAL, TrackingStore, local_artifact_path

ALIASES = {"validation-selected": "xgboost_tuned", "historical-reference": "smoothed"}
PROBABILITY_ATOL = 1e-12


def model_name(dataset: str) -> str:
    if not re.fullmatch(r"[a-z0-9_-]+", dataset):
        raise ValueError(f"invalid registry dataset key: {dataset}")
    return f"parikshakai-{dataset}"


class ProbabilityModel:
    def __init__(self, bundle: Bundle):
        self.bundle = bundle

    def predict(self, model_input: pd.DataFrame) -> np.ndarray:
        return self.bundle.predict_probability(model_input.loc[:, list(FEATURES)].to_numpy(dtype=float))


def _verified_bundle(path: Path, expected_sha256: str) -> Bundle:
    if digest(path) != expected_sha256:
        raise ValueError(f"{path}: serialized bundle fingerprint mismatch")
    bundle = joblib.load(path)
    if (not isinstance(bundle, Bundle) or bundle.feature_version != VERSION
            or tuple(bundle.ordered_features) != FEATURES):
        raise ValueError(f"{path}: invalid probability bundle or feature schema")
    return bundle


def _load_pyfunc(data_path: str) -> ProbabilityModel:
    directory = Path(data_path)
    metadata = json.loads((directory / "bundle_manifest.json").read_text())
    return ProbabilityModel(_verified_bundle(directory / "bundle.joblib", metadata["bundle_sha256"]))


def _package_model(bundle: Path, sha256: str, output: Path) -> None:
    with TemporaryDirectory() as directory:
        data = Path(directory) / "bundle"
        data.mkdir()
        shutil.copyfile(bundle, data / "bundle.joblib")
        if digest(data / "bundle.joblib") != sha256:
            raise ValueError(f"{bundle}: bundle bytes changed during registration")
        write_json(data / "bundle_manifest.json", {"bundle_sha256": sha256, "feature_version": VERSION})
        pyfunc.save_model(
            path=str(output), loader_module=__name__, data_path=str(data),
            signature=ModelSignature(
                inputs=Schema([ColSpec("double", name) for name in FEATURES]),
                outputs=Schema([ColSpec("double")]),
            ),
            pip_requirements=[
                f"{package}=={importlib.metadata.version(package)}" for package in
                ("mlflow", "numpy", "pandas", "joblib", "scikit-learn", "xgboost-cpu", "threadpoolctl")
            ],
        )


def register_historical(store: TrackingStore, dataset: str, trained: Path, runs: dict[str, str]):
    """Attach aliases to the two frozen M2 bundles after verifying local lineage."""
    selection = json.loads((trained / "selection.json").read_text())
    if selection["dataset"] != dataset or selection["selected_strategy"] != ALIASES["validation-selected"]:
        raise ValueError(f"{dataset}: registry expects the frozen validation-selected tuned XGBoost bundle")

    client = store.client
    name = model_name(dataset)
    try:
        client.create_registered_model(name, tags={"parikshakai.dataset": dataset},
                                       description="Frozen ABB probability benchmarks for retrospective evaluation.")
    except MlflowException as error:
        if error.error_code != "RESOURCE_ALREADY_EXISTS":
            raise

    result = {}
    for alias, strategy in ALIASES.items():
        run = client.get_run(runs[strategy])
        sha256 = selection["models"][strategy]["bundle_sha256"]
        expected = {
            "parikshakai.origin": HISTORICAL, "parikshakai.dataset": dataset,
            "parikshakai.strategy": strategy, "parikshakai.m2_run_id": selection["run_id"],
            "parikshakai.bundle_sha256": sha256,
        }
        if run.info.status != "FINISHED" or any(run.data.tags.get(key) != value for key, value in expected.items()):
            raise ValueError(f"{dataset}/{strategy}: registry source is not the verified historical run")
        artifact_root = local_artifact_path(run.info.artifact_uri)
        bundle = trained / strategy / "bundle.joblib"
        if digest(bundle) != sha256:
            raise ValueError(f"{bundle}: frozen bundle fingerprint mismatch")
        try:
            aliased = store.resolve_alias(dataset, alias)
        except MlflowException as error:
            if error.error_code not in {"RESOURCE_DOES_NOT_EXIST", "INVALID_PARAMETER_VALUE"}:
                raise
            aliased = None
        if aliased is not None and aliased.run_id != run.info.run_id:
            raise ValueError(f"{name}@{alias} already points to a different run")
        versions = [version for version in store.list_model_versions(dataset) if version.run_id == run.info.run_id]
        if len(versions) > 1:
            raise ValueError(f"{name}: duplicate versions for run {run.info.run_id}")
        if versions:
            version = versions[0]
            if any(version.tags.get(key) != value for key, value in expected.items()):
                raise ValueError(f"{name}/{version.version}: registered version metadata mismatch")
        else:
            with TemporaryDirectory() as directory:
                output = Path(directory) / "model"
                _package_model(bundle, sha256, output)
                client.log_artifacts(run.info.run_id, str(output), artifact_path="model")
                version = client.create_model_version(
                    name, (artifact_root / "model").as_uri(), run_id=run.info.run_id,
                    tags={**expected, "parikshakai.role": alias, "parikshakai.feature_version": VERSION,
                          "parikshakai.source_sha256": selection["manifest"]["source"]["sha256"],
                          "parikshakai.threshold": str(selection["models"][strategy]["validation_selection"]["threshold"]),
                          "parikshakai.mlmodel_sha256": digest(output / "MLmodel")},
                )
        client.set_registered_model_alias(name, alias, version.version)
        result[alias] = version.version
    return result


def load_version(store: TrackingStore, dataset: str, version):
    """Load only local model packages written by this historical registry workflow."""
    tags = version.tags
    if (version.name != model_name(dataset) or tags.get("parikshakai.dataset") != dataset
            or tags.get("parikshakai.origin") != HISTORICAL or tags.get("parikshakai.feature_version") != VERSION
            or tags.get("parikshakai.strategy") not in ALIASES.values() or not version.run_id):
        raise ValueError("registry version lacks trusted local bundle provenance")
    run = store.client.get_run(version.run_id)
    root = local_artifact_path(run.info.artifact_uri)
    if local_artifact_path(version.source) != root / "model":
        raise ValueError("registry model source differs from the expected local run artifact")
    with TemporaryDirectory() as directory:
        path = store.download(version.run_id, "model", directory)
        if digest(path / "MLmodel") != tags["parikshakai.mlmodel_sha256"]:
            raise ValueError("registry MLmodel fingerprint mismatch")
        bundle = path / "data" / "bundle" / "bundle.joblib"
        metadata = json.loads(bundle.with_name("bundle_manifest.json").read_text())
        if (metadata["bundle_sha256"] != tags["parikshakai.bundle_sha256"]
                or digest(bundle) != tags["parikshakai.bundle_sha256"]):
            raise ValueError("registry bundle fingerprint mismatch")
        return pyfunc.load_model(str(path))


def verify_registered(store: TrackingStore, config, datasets: list[str], m2: Path):
    """Compare every registered strategy's probabilities to its frozen holdout export."""
    from .features import load_snapshot
    from .m3_inputs import load_holdout
    from .models import matrix

    results = {}
    for dataset in datasets:
        holdout = load_holdout(config, dataset, m2)
        rows, _ = load_snapshot(config.output_dir / f"{dataset}.sqlite3", config.datasets[dataset])
        rows = [row for row in rows if row["split"] == "holdout"]
        frame = pd.DataFrame(matrix(rows), columns=FEATURES)
        results[dataset] = {}
        for alias, strategy in ALIASES.items():
            by_execution = {candidate.execution_id: candidate.probability for cycle in holdout.cycles
                            for candidate in cycle.candidates[strategy]}
            expected = np.array([by_execution[row["execution_id"]] for row in rows])
            actual = np.asarray(store.load_selected_model(dataset, alias).predict(frame), dtype=float)
            if actual.shape != expected.shape or not np.allclose(actual, expected, atol=PROBABILITY_ATOL, rtol=0):
                raise ValueError(f"{dataset}@{alias}: registered probabilities differ from the frozen export")
            results[dataset][alias] = {
                "records": len(expected), "max_absolute_error": float(np.max(np.abs(actual - expected))),
                "absolute_tolerance": PROBABILITY_ATOL,
            }
    return results
