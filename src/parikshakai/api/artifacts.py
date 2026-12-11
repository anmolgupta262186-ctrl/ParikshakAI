"""Read allowlisted frozen artifacts independently of the model registry."""

import csv
import json
import sqlite3
from dataclasses import asdict
from pathlib import Path
from threading import Lock

import yaml

from ..features import FEATURES, VERSION, digest
from ..ingest import read_report
from ..m3_inputs import STRATEGIES, load_holdout
from ..sources import Config, SplitPolicy
from .config import Settings
from .errors import ApiError

NAMES = {"paintcontrol": "ABB Paint Control", "iofrol": "ABB IOF/ROL"}
FEATURE_DESCRIPTIONS = (
    "Earlier eligible executions for the same case",
    "Failures in those earlier executions",
    "Earlier failures divided by earlier executions",
    "Beta(1,1) smoothed earlier failure rate",
    "Mean of up to three latest eligible outcomes",
    "Mean of up to five latest eligible outcomes",
    "Mean of up to ten latest eligible outcomes",
    "Most recent eligible outcome",
    "Trailing passes in eligible observations",
    "Trailing failures in eligible observations",
    "Cycle distance from the last eligible failure",
    "Cycle distance from the last eligible execution",
    "Indicator for a case with no eligible history",
)
REPORTS = {
    "budget-recall": "budget_recall_curves.csv",
    "apfd": "apfd_style.csv",
    "first-failure": "first_failure_rank.csv",
    "cycles": "per_cycle.csv",
    "repeat-sensitivity": "test_case_sensitivity.csv",
    "repeat-groups": "repeated_case_groups.csv",
    "random-variability": "random_variability.csv",
    "random-seeds": "random_seed_results.csv",
    "scheduler-latency": "scheduler_latency.csv",
    "historical-comparisons": "historical_comparisons.csv",
}
ARTIFACT_ERRORS = (OSError, ValueError, TypeError, KeyError, sqlite3.Error, yaml.YAMLError)


def unavailable():
    return ApiError(503, "artifacts_unavailable",
                    "A required local artifact is missing or inconsistent. See the setup guide.")


def scalar(value: str):
    if value == "":
        return None
    if value in ("True", "False"):
        return value == "True"
    try:
        return int(value)
    except ValueError:
        try:
            number = float(value)
            if not abs(number) < float("inf"):
                raise unavailable()
            return number
        except ValueError:
            return value


def read_rows(path: Path):
    with path.open(newline="", encoding="utf-8") as stream:
        return [
            {key: value if key == "test_case_id" else scalar(value) for key, value in row.items()}
            for row in csv.DictReader(stream, strict=True)
        ]


class Artifacts:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.config = (Config(settings.demo, settings.demo, SplitPolicy(70, 15), {})
                       if settings.demo else Config.read(settings.config))
        self.cache = {}
        self.lock = Lock()

    def source(self, dataset):
        if dataset not in self.config.datasets:
            raise ApiError(404, "dataset_not_found", "Dataset is not configured.")
        return self.config.datasets[dataset]

    def quality(self, dataset):
        source = self.source(dataset)
        path = self.config.output_dir / f"{dataset}.sqlite3"
        report = self.cached(("quality", dataset), [path], lambda: read_report(path))
        if report["source"] != asdict(source):
            raise unavailable()
        return report

    def datasets(self):
        summaries = []
        for key in self.config.datasets:
            summary = {"key": key, "name": NAMES.get(key, key), "available": False,
                       "executions": None, "cycles": None}
            try:
                quality = self.quality(key)
                summary.update(available=True, executions=quality["accepted_records"], cycles=quality["observed_cycles"])
            except (*ARTIFACT_ERRORS, ApiError):
                pass
            summaries.append(summary)
        return summaries

    def cached(self, key, files, loader):
        def fingerprint():
            return tuple((st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)
                         for st in (path.stat() for path in files))

        try:
            with self.lock:
                stamp = fingerprint()
                entry = self.cache.get(key)
                if entry is None or stamp != entry[0]:
                    value = loader()
                    if stamp != fingerprint():
                        raise unavailable()
                    entry = self.cache[key] = (stamp, value)
                return entry[1]
        except (*ARTIFACT_ERRORS, csv.Error):
            raise unavailable() from None

    def holdout(self, dataset):
        source = self.source(dataset)
        root = self.settings.m2 / dataset
        m3 = self.settings.m3 / dataset / "fingerprints.json"
        files = [self.config.raw_dir / source.filename, self.config.output_dir / f"{dataset}.sqlite3",
                 m3, *(root / name for name in ("selection.json", "holdout_report.json", "feature_manifest.json",
                                                "features.csv", "holdout_predictions.csv"))]
        files.extend(root / strategy / name for strategy in STRATEGIES
                     for name in ("bundle.joblib", "metadata.json", "holdout_predictions.csv"))

        def load():
            holdout = load_holdout(self.config, dataset, self.settings.m2)
            recorded = json.loads(m3.read_text())
            if recorded != holdout.fingerprints:
                raise unavailable()
            return holdout

        return self.cached(("holdout", dataset), files, load)

    def m2_metrics(self, dataset):
        self.source(dataset)
        root = self.settings.m2 / dataset
        selection_path, report_path = root / "selection.json", root / "holdout_report.json"

        def load():
            selection, report = [json.loads(path.read_text()) for path in (selection_path, report_path)]
            if (selection["dataset"] != dataset or report["dataset"] != dataset
                    or report["selection_sha256"] != digest(selection_path)
                    or report["run_id"] != selection["run_id"]
                    or report["selected_strategy"] != selection["selected_strategy"]
                    or selection["manifest"]["source"] != asdict(self.source(dataset))):
                raise unavailable()
            return {
                "dataset": dataset, "scope": "retrospective ABB holdout",
                "selected_strategy": selection["selected_strategy"], "run_id": selection["run_id"],
                "fingerprints": {key: selection["manifest"][key] for key in ("snapshot_sha256", "features_sha256")},
                "validation_calibration": selection["validation_calibration"],
                "validation_selection": selection["validation_selection"], "holdout": report["holdout"],
                "strategies": [
                    {"strategy": key, "validation": selection["models"][key]["validation_selection"],
                     "holdout": report["models"][key]["metrics"]} for key in STRATEGIES
                ],
            }

        return self.cached(("m2", dataset), [selection_path, report_path], load)

    def m3_summary(self, dataset):
        self.source(dataset)
        path = self.settings.m3 / dataset / "dataset_summary.json"
        summary = self.cached(("m3-summary", dataset), [path], lambda: json.loads(path.read_text()))
        if summary["dataset"] != dataset:
            raise unavailable()
        return summary

    def rows(self, dataset, report):
        self.source(dataset)
        path = self.settings.m3 / dataset / REPORTS[report]
        return self.cached(("m3-rows", dataset, report), [path], lambda: read_rows(path))

    def scalability(self):
        if self.settings.demo:
            return []
        path = self.settings.m3 / "synthetic/scheduler_performance.csv"
        return self.cached(("scalability",), [path], lambda: read_rows(path))

    def lineage(self):
        if self.settings.demo:
            return {"scope": "generated fixture", "stages": [], "sources": [], "reproduction": None}
        manifest, lock = (self.settings.pipeline / name for name in ("dvc.yaml", "dvc.lock"))

        def load():
            pipeline = yaml.safe_load(manifest.read_text())["stages"]
            recorded = yaml.safe_load(lock.read_text())["stages"]
            outputs = {path: stage for stage, spec in pipeline.items() for path in spec.get("outs", [])}
            stages = []
            for name, spec in pipeline.items():
                dependencies = spec.get("deps", [])
                stages.append({
                    "name": name, "dependencies": dependencies, "outputs": spec.get("outs", []),
                    "requires": [outputs[path] for path in dependencies if path in outputs],
                    "recorded": name in recorded, "locked_dependencies": recorded.get(name, {}).get("deps", []),
                    "locked_outputs": recorded.get(name, {}).get("outs", []),
                })
            return stages

        stages = self.cached(("pipeline",), [manifest, lock], load)
        path = self.settings.reproduction
        try:
            reproduction = self.cached(("reproduction",), [path], lambda: json.loads(path.read_text()))
        except ApiError:
            reproduction = None
        return {"scope": "recorded M4 reproduction", "stages": stages,
                "sources": [asdict(source) for source in self.config.datasets.values()],
                "reproduction": reproduction}


def feature_contract():
    return {"version": VERSION, "cutoff": "Start of each complete CI cycle",
            "excluded": ["current verdict", "source duration", "source history", "last-run timestamp", "identifiers"],
            "features": [{"name": key, "description": description}
                         for key, description in zip(FEATURES, FEATURE_DESCRIPTIONS, strict=True)]}
