"""Read-only API projection of TrackingStore data."""

import os
from pathlib import Path
from threading import Lock

from ..tracking import HISTORICAL, TrackingStore, tracking_uri
from .config import ALIASES
from .errors import ApiError

from mlflow.exceptions import MlflowException


def metadata_unavailable():
    return ApiError(503, "tracking_unavailable", "Local MLflow metadata is unavailable.")


def tags(values):
    return {key.removeprefix("parikshakai."): value
            for key, value in values.items() if key.startswith("parikshakai.")}


class Registry:
    def __init__(self, uri):
        self.uri = uri
        self.store = None
        self.lock = Lock()

    def tracking_store(self):
        with self.lock:
            uri = tracking_uri(self.uri)
            if uri.startswith("sqlite:///") and not Path(uri.removeprefix("sqlite:///")).is_file():
                raise metadata_unavailable()
            if self.store is None or self.store.uri != uri:
                os.environ.setdefault("MLFLOW_HTTP_REQUEST_TIMEOUT", "2")
                os.environ.setdefault("MLFLOW_HTTP_REQUEST_MAX_RETRIES", "0")
                self.store = TrackingStore(uri)
            return self.store

    def historical_runs(self, experiment_id, limit, token=None):
        return self.tracking_store().client.search_runs(
            [experiment_id], filter_string=f"tags.`parikshakai.origin` = '{HISTORICAL}'",
            max_results=limit, page_token=token,
        )

    def experiments(self):
        experiments = []
        for experiment in self.tracking_store().list_experiments():
            runs = self.historical_runs(experiment.experiment_id, 200)
            total = len(runs)
            while runs.token:
                runs = self.historical_runs(experiment.experiment_id, 200, runs.token)
                total += len(runs)
            experiments.append({"id": experiment.experiment_id, "name": experiment.name, "historical_runs": total})
        return experiments

    def runs(self, experiment_id, limit, token):
        self.tracking_store().client.get_experiment(experiment_id)
        runs = self.historical_runs(experiment_id, limit, token)
        return {"items": [self.run_summary(run) for run in runs], "next_token": runs.token}

    @staticmethod
    def run_summary(run):
        return {"id": run.info.run_id, "name": run.info.run_name, "experiment_id": run.info.experiment_id,
                "status": run.info.status, "started_at_ms": run.info.start_time, "tags": tags(run.data.tags)}

    def run(self, run_id):
        store = self.tracking_store()
        run = store.client.get_run(run_id)
        return {**self.run_summary(run), "parameters": run.data.params, "metrics": store.experiment_metrics(run_id)}

    @staticmethod
    def version(version, aliases=()):
        return {"name": version.name, "version": version.version, "run_id": version.run_id,
                "status": version.status, "created_at_ms": version.creation_timestamp,
                "tags": tags(version.tags), "aliases": list(aliases)}

    def versions(self, dataset):
        store = self.tracking_store()
        aliases = {}
        for alias in ALIASES:
            try:
                version = store.resolve_alias(dataset, alias)
            except MlflowException as error:
                if error.error_code not in {"RESOURCE_DOES_NOT_EXIST", "NOT_FOUND", "INVALID_PARAMETER_VALUE"}:
                    raise
            else:
                aliases.setdefault(version.version, []).append(alias)
        return [self.version(item, aliases.get(item.version, ())) for item in store.list_model_versions(dataset)]

    def alias(self, dataset, alias):
        if alias not in ALIASES:
            raise ApiError(404, "alias_not_found", "Model alias was not found.")
        try:
            version = self.tracking_store().resolve_alias(dataset, alias)
        except MlflowException as error:
            if error.error_code in {"RESOURCE_DOES_NOT_EXIST", "NOT_FOUND", "INVALID_PARAMETER_VALUE"}:
                raise ApiError(404, "alias_not_found", "Model alias was not found.") from None
            raise
        return self.version(version, [alias])
