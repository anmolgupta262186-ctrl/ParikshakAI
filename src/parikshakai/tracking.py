"""Local MLflow tracking and read interfaces for ParikshakAI."""

from . import ml_runtime

import hashlib
import json
import math
import os
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import unquote, urlsplit

from mlflow import MlflowClient
from mlflow.entities import Metric, Param
from mlflow.exceptions import MlflowException

from .features import digest

DEFAULT_STORE = Path("data/mlflow")
HISTORICAL = "historical-import"
LIVE = "live-training"
EXPERIMENTS = {"paintcontrol": "ABB Paint Control", "iofrol": "ABB IOF/ROL"}
TRAINING_REPORTS = ("selection.json", "validation_metrics.csv")
HOLDOUT_REPORTS = ("holdout_report.json", "holdout_metrics.csv", "holdout_predictions.csv")


def tracking_uri(uri: str | None = None) -> str:
    uri = uri or os.environ.get("MLFLOW_TRACKING_URI") or f"sqlite:///{DEFAULT_STORE / 'tracking.db'}"
    if uri.startswith("sqlite:///"):
        path = uri.removeprefix("sqlite:///")
        if path and path != ":memory:" and not any(char in path for char in "?#"):
            return f"sqlite:///{Path(path).resolve().as_posix()}"
    else:
        parsed = urlsplit(uri)
        if (parsed.scheme in {"http", "https"} and parsed.hostname in {"127.0.0.1", "::1", "localhost"}
                and not (parsed.username or parsed.password or parsed.query or parsed.fragment)
                and parsed.path in {"", "/"}):
            return uri.rstrip("/")
    raise ValueError("tracking URI must point to a SQLite file or a loopback MLflow server")


def local_artifact_path(uri: str) -> Path:
    parsed = urlsplit(uri)
    if parsed.scheme != "file" or parsed.netloc or not parsed.path.startswith("/"):
        raise ValueError(f"expected a local file artifact URI, got {uri}")
    return Path(unquote(parsed.path))


def _json(path: Path) -> dict:
    return json.loads(path.read_text())


def _artifact_hashes(files: list[tuple[str, Path]]) -> dict[str, str]:
    return {f"{folder}/{path.name}": digest(path) for folder, path in files}


def _fingerprint(value: dict) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def _values(prefix: str, values: dict) -> dict:
    return {f"{prefix}.{key}": value for key, value in values.items()
            if type(value) in (int, float) and math.isfinite(value)}


class TrackingStore:
    def __init__(self, uri: str | None = None):
        self.uri = tracking_uri(uri)
        self.artifact_root = None
        if self.uri.startswith("sqlite:///"):
            database = Path(self.uri.removeprefix("sqlite:///"))
            database.parent.mkdir(parents=True, exist_ok=True)
            self.artifact_root = database.parent / "artifacts"
            self.artifact_root.mkdir(exist_ok=True)
        self.client = MlflowClient(tracking_uri=self.uri, registry_uri=self.uri)

    def list_experiments(self):
        return list(self.client.search_experiments())

    def experiment_metrics(self, run_id: str) -> dict[str, float]:
        return self.client.get_run(run_id).data.metrics

    def list_model_versions(self, dataset: str):
        from .registry import model_name

        return list(self.client.search_model_versions(f"name = '{model_name(dataset)}'"))

    def resolve_alias(self, dataset: str, alias: str):
        from .registry import model_name

        return self.client.get_model_version_by_alias(model_name(dataset), alias)

    def load_selected_model(self, dataset: str, alias: str = "validation-selected"):
        from .registry import load_version

        return load_version(self, dataset, self.resolve_alias(dataset, alias))

    def dataset_lineage(self, run_id: str) -> dict:
        with TemporaryDirectory() as directory:
            path = self.download(run_id, "lineage/dataset.json", directory)
            return _json(path)

    def download(self, run_id: str, artifact: str, directory: str) -> Path:
        local_artifact_path(self.client.get_run(run_id).info.artifact_uri)
        return Path(self.client.download_artifacts(run_id, artifact, dst_path=directory))

    def ensure_experiment(self, dataset: str) -> str:
        name = EXPERIMENTS.get(dataset, f"ParikshakAI {dataset}")
        experiment = self.client.get_experiment_by_name(name)
        if experiment is None:
            location = (self.artifact_root / dataset).as_uri() if self.artifact_root else None
            try:
                return self.client.create_experiment(name, artifact_location=location)
            except MlflowException as error:
                if error.error_code != "RESOURCE_ALREADY_EXISTS":
                    raise
                experiment = self.client.get_experiment_by_name(name)
        local_artifact_path(experiment.artifact_location)
        return experiment.experiment_id

    def _write(self, run_id, params, metrics, files, documents):
        local_artifact_path(self.client.get_run(run_id).info.artifact_uri)
        timestamp = int(time.time() * 1000)
        self.client.log_batch(
            run_id,
            params=[Param(key, json.dumps(value) if not isinstance(value, str) else value)
                    for key, value in params.items() if value is not None],
            metrics=[Metric(key, value, timestamp, 0) for key, value in metrics.items()],
            synchronous=True,
        )
        for folder, path in files:
            self.client.log_artifact(run_id, str(path), artifact_path=folder)
        for path, document in documents.items():
            self.client.log_dict(run_id, document, path)

    def _log_strategy(self, experiment_id, selection, trained, manifest_path, strategy, origin,
                      *, evaluated=None, benchmark=None):
        manifest = selection["manifest"]
        entry = selection["models"][strategy]
        config = selection["config"]
        model_dir = trained / strategy
        bundle = model_dir / "bundle.joblib"
        if digest(bundle) != entry["bundle_sha256"] or bundle.stat().st_size != entry["model_size_bytes"]:
            raise ValueError(f"{bundle}: bundle fingerprint or size mismatch")
        files = [
            ("training", trained / report) for report in TRAINING_REPORTS
        ] + [("model_bundle", bundle), ("model_bundle", model_dir / "metadata.json"),
             ("lineage", manifest_path)]
        if _json(manifest_path) != manifest:
            raise ValueError(f"{manifest_path}: feature manifest differs from training")
        if (_json(model_dir / "metadata.json")["dataset_fingerprint"] != manifest["source"]["sha256"]):
            raise ValueError(f"{model_dir}: dataset fingerprint differs from training")

        selected = strategy == selection["selected_strategy"]
        params = {
            "strategy": strategy, "validation_selected": selected, "seed": config["seed"],
            "maximum_threads": config["maximum_threads"], "model_version": config["model_version"],
            "model_size_bytes": entry["model_size_bytes"], "source_sha256": manifest["source"]["sha256"],
            "snapshot_sha256": manifest["snapshot_sha256"], "features_sha256": manifest["features_sha256"],
            "feature_version": manifest["feature_version"], "ordered_features": manifest["ordered_features"],
            "selection_metric": config["selection_metric"], "calibration_protocol": config["calibration_protocol"],
            "threshold_objective": config["threshold_objective"], "xgboost_trial_count": len(selection["tuning_trials"]),
            **{f"model.{key}": value for key, value in entry["params"].items()},
            **{f"calibration.{key}": value for key, value in entry["calibration"].items()},
        }
        for name, part in {**manifest["splits"], **{key: selection[key] for key in
                                                   ("validation_calibration", "validation_selection")}}.items():
            for bound in ("first_cycle", "last_cycle", "cycles", "records"):
                params[f"splits.{name}.{bound}"] = part[bound]
        metrics = {}
        for key in ("validation_selection", "train_descriptive", "training", "calibration_timing",
                    "validation_inference"):
            metrics.update(_values(key, entry[key]))
        metrics["model_size_bytes"] = entry["model_size_bytes"]

        if evaluated is not None:
            evaluation_metrics, evaluation_files = _evaluation(selection, evaluated, strategy, trained)
            metrics.update(evaluation_metrics)
            files.extend(evaluation_files)
        if benchmark is not None:
            scheduling_metrics, scheduling_files = _scheduling(benchmark, strategy)
            metrics.update(scheduling_metrics)
            files.extend(scheduling_files)

        hashes = _artifact_hashes(files)
        artifact_key = _fingerprint(hashes)
        dataset = manifest["dataset"]
        # The frozen ID alone identifies historical experiments. Live fits to the same inputs
        # have the same M2 ID, so use the measured selection report to distinguish executions.
        selection_hash = hashes["training/selection.json"]
        source_run = selection["run_id"] if origin == HISTORICAL else selection_hash
        key = _fingerprint({"origin": origin, "dataset": dataset, "run": source_run, "strategy": strategy})
        existing = self.client.search_runs(
            [experiment_id], filter_string=f"tags.`parikshakai.import_key` = '{key}'", max_results=2,
        )
        if len(existing) > 1:
            raise ValueError(f"duplicate MLflow runs for {dataset}/{source_run}/{strategy}")
        if existing:
            run = existing[0]
            if run.data.tags.get("parikshakai.content_sha256") != artifact_key:
                raise ValueError(f"MLflow already has {dataset}/{source_run}/{strategy} with different artifact bytes")
            if run.info.status == "FINISHED":
                return run.info.run_id
        else:
            run = self.client.create_run(experiment_id, run_name=strategy, tags={
                "parikshakai.import_key": key, "parikshakai.content_sha256": artifact_key,
                "parikshakai.origin": origin, "parikshakai.dataset": dataset,
                "parikshakai.strategy": strategy, "parikshakai.m2_run_id": selection["run_id"],
                "parikshakai.validation_selected": str(selected).lower(),
                "parikshakai.holdout_used_for_selection": "false",
                "parikshakai.bundle_sha256": entry["bundle_sha256"],
                "parikshakai.source_sha256": manifest["source"]["sha256"],
            })
        run_id = run.info.run_id
        try:
            self._write(run_id, params, metrics, files, {
                "lineage/dataset.json": manifest, "lineage/artifact_sha256.json": hashes,
            })
        except Exception:
            self.client.set_terminated(run_id, "FAILED")
            raise
        self.client.set_terminated(run_id, "FINISHED")
        return run_id

    def log_training(self, selection: dict, trained: Path, manifest_path: Path) -> dict[str, str]:
        experiment = self.ensure_experiment(selection["dataset"])
        return {
            strategy: self._log_strategy(experiment, selection, trained, manifest_path, strategy, LIVE)
            for strategy in selection["models"]
        }

    def log_evaluation(self, trained: Path, evaluated: Path, manifest_path: Path) -> dict[str, str]:
        selection = _json(trained / "selection.json")
        runs = self.log_training(selection, trained, manifest_path)
        for strategy, run_id in runs.items():
            metrics, files = _evaluation(selection, evaluated, strategy, trained)
            hashes = _artifact_hashes(files)
            fingerprint = _fingerprint(hashes)
            existing = self.client.get_run(run_id).data.tags.get("parikshakai.evaluation_sha256")
            if existing == fingerprint:
                continue
            if existing is not None:
                raise ValueError(f"{strategy}: this training run already has a different evaluation")
            self._write(run_id, {}, metrics, files, {"lineage/evaluation_sha256.json": hashes})
            self.client.set_tag(run_id, "parikshakai.evaluation_sha256", fingerprint)
        return runs


def _evaluation(selection: dict, evaluated: Path, strategy: str, trained: Path):
    report = _json(evaluated / "holdout_report.json")
    entry = report["models"][strategy]
    sidecar = evaluated / strategy / "holdout_metrics.json"
    if (report["selection_sha256"] != digest(trained / "selection.json")
            or report["run_id"] != selection["run_id"] or _json(sidecar) != entry):
        raise ValueError(f"{sidecar}: holdout report differs from frozen selection or strategy sidecar")
    metrics = {}
    for name in ("metrics", "cold_start", "established", "inference"):
        prefix = "holdout" if name == "metrics" else f"holdout.{name}"
        metrics.update(_values(prefix, entry[name]))
    files = [("holdout", evaluated / name) for name in HOLDOUT_REPORTS]
    files += [("holdout/strategy", sidecar), ("holdout/strategy", sidecar.with_name("holdout_predictions.csv"))]
    return metrics, files


def _scheduling(benchmark: Path, strategy: str):
    summary = _json(benchmark / "dataset_summary.json")
    metrics = {}
    for name, namespace in (("budget_metrics", "schedule.execution"), ("case_sensitivity_budget_metrics", "schedule.case")):
        for row in summary[name]:
            if row["strategy"] == strategy:
                metrics.update(_values(f'{namespace}.budget_{row["budget_percent"]}', row))
    for name, namespace in (("ranking_metrics", "schedule.execution"), ("case_sensitivity_ranking_metrics", "schedule.case")):
        for row in summary[name]:
            if row["strategy"] == strategy:
                metrics.update(_values(namespace, row))
    files = [("scheduling", benchmark / filename) for filename in
             ("dataset_summary.json", "fingerprints.json", "scheduler_latency.csv")]
    return metrics, files


def import_historical(store: TrackingStore, config, datasets: list[str], m2: Path, m3: Path | None):
    """Verify M2 bytes and M3 lineage before importing the measured results."""
    from .m3_inputs import load_holdout

    result = {}
    for dataset in datasets:
        holdout = load_holdout(config, dataset, m2)
        directory = m2 / dataset
        benchmark = m3 / dataset if m3 is not None else None
        if benchmark is not None and _json(benchmark / "fingerprints.json") != holdout.fingerprints:
            raise ValueError(f"{dataset}: scheduling benchmark fingerprint differs from M2 artifacts")
        if benchmark is not None:
            summary = _json(benchmark / "dataset_summary.json")
            if summary["dataset"] != dataset or summary["cohort"] != holdout.fingerprints["holdout"]:
                raise ValueError(f"{dataset}: scheduling benchmark cohort differs from M2")
        selection = _json(directory / "selection.json")
        experiment = store.ensure_experiment(dataset)
        result[dataset] = {
            strategy: store._log_strategy(
                experiment, selection, directory, directory / "feature_manifest.json", strategy,
                HISTORICAL, evaluated=directory, benchmark=benchmark,
            )
            for strategy in selection["models"]
        }
    return result
