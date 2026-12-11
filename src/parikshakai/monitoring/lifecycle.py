"""Verified MLflow registry mutations with a durable SQLite transition journal."""

from .. import ml_runtime

from contextlib import contextmanager
import fcntl
import json
from pathlib import Path
import re
import time
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import joblib
import numpy as np
import pandas as pd
from mlflow import pyfunc
from mlflow.entities import Metric, Param
from mlflow.exceptions import MlflowException

from ..features import FEATURES, VERSION, digest, write_json
from ..models import matrix
from ..registry import PROBABILITY_ATOL, _package_model, _verified_bundle, model_name
from ..tracking import HISTORICAL, _values, local_artifact_path
from .store import now

ACTIVE = "adaptive-champion"
ORIGIN = "adaptive-training"
REPLAY = "exploratory-retrospective-replay"
LOCAL = "local-lifecycle"
SYNTHETIC = "synthetic-demonstration"
ABSENT = {"RESOURCE_DOES_NOT_EXIST", "NOT_FOUND"}
REGISTRY_ERRORS = (MlflowException, OSError, ValueError, KeyError, TypeError)


def identity(dataset, namespace, strategy):
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,39}", namespace) or strategy not in {"periodic", "triggered", "local"}:
        raise ValueError("invalid adaptive registry namespace or strategy")
    return f"{model_name(dataset)}-m7-{namespace}-{strategy}"


def _equivalent(actual, expected):
    if actual.shape != expected.shape or not np.allclose(actual, expected, atol=PROBABILITY_ATOL, rtol=0):
        raise ValueError("registry prediction equivalence check failed")


def _same_boundary(version, dataset, name):
    return (version.name == name and version.status == "READY" and version.run_id
            and version.tags.get("parikshakai.dataset") == dataset
            and version.tags.get("parikshakai.feature_version") == VERSION)


def _verified_model(tracking, version, dataset, name):
    if not _same_boundary(version, dataset, name):
        raise ValueError("registry version has invalid status, provenance, or feature schema")
    tags = version.tags
    client = tracking.client
    run = client.get_run(version.run_id)
    root = local_artifact_path(run.info.artifact_uri).resolve()
    source = local_artifact_path(version.source).resolve()
    frozen = tags.get("parikshakai.origin") == HISTORICAL
    if (source != root / "model" or run.info.status != "FINISHED"
            or run.data.tags.get("parikshakai.origin") != tags.get("parikshakai.origin")
            or run.data.tags.get("parikshakai.dataset") != dataset
            or run.data.tags.get("parikshakai.bundle_sha256") != tags.get("parikshakai.bundle_sha256")
            or tags.get("parikshakai.origin") not in {HISTORICAL, ORIGIN}):
        raise ValueError("registry source is outside the expected trusted local run or has invalid lineage")
    if not frozen and (run.data.tags.get("parikshakai.registry_name") != name
                       or run.data.tags.get("parikshakai.strategy") != tags.get("parikshakai.strategy")):
        raise ValueError("candidate run belongs to a different adaptive registry")
    if digest(source / "MLmodel") != tags["parikshakai.mlmodel_sha256"]:
        raise ValueError("MLmodel fingerprint mismatch")
    bundle_path = source / "data/bundle/bundle.joblib"
    if bundle_path.resolve() != bundle_path:
        raise ValueError("symlinked model bundle is outside the trusted artifact contract")
    manifest = json.loads(bundle_path.with_name("bundle_manifest.json").read_text())
    if manifest != {"bundle_sha256": tags["parikshakai.bundle_sha256"], "feature_version": VERSION}:
        raise ValueError("incompatible bundle manifest")
    bundle = _verified_bundle(bundle_path, tags["parikshakai.bundle_sha256"])
    if bundle.strategy != tags.get("parikshakai.strategy"):
        raise ValueError("bundle strategy differs from registry metadata")

    probe_path = root / "verification.json"
    if frozen:
        probe = [{**dict.fromkeys(FEATURES), "smoothed_failure_rate": 0.5, "cold_start": 1}]
        expected = bundle.predict_probability(matrix(probe))
    else:
        if digest(probe_path) != tags["parikshakai.probe_sha256"]:
            raise ValueError("verification probe fingerprint mismatch")
        evidence = json.loads(probe_path.read_text())
        probe, expected = evidence["features"], np.asarray(evidence["probabilities"])
        _equivalent(bundle.predict_probability(matrix(probe)), expected)
    loaded = pyfunc.load_model(str(source))
    _equivalent(np.asarray(loaded.predict(pd.DataFrame(matrix(probe), columns=FEATURES))), expected)
    return bundle


class Lifecycle:
    def __init__(self, tracking, store, dataset, namespace, strategy, origin):
        if not tracking.uri.startswith("sqlite:///"):
            raise ValueError("adaptive lifecycle changes require the local SQLite MLflow URI")
        self.tracking = tracking
        self.store = store
        self.client = tracking.client
        self.name = identity(dataset, namespace, strategy)
        self.dataset, self.namespace, self.strategy, self.origin = dataset, namespace, strategy, origin
        db = Path(tracking.uri.removeprefix("sqlite:///"))
        self.lock_path = db.with_suffix(db.suffix + ".adaptive.lock")

    @contextmanager
    def locked(self):
        # Shared across CLI processes using this MLflow database.
        with self.lock_path.open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield

    def _alias(self):
        try:
            return self.client.get_model_version_by_alias(self.name, ACTIVE)
        except MlflowException as error:
            if error.error_code in ABSENT or (
                error.error_code == "INVALID_PARAMETER_VALUE" and "alias" in str(error).lower()
            ):
                return None
            raise

    def active(self):
        with self.locked():
            self._reconcile()
            version = self._alias()
            if version is None:
                raise ValueError("adaptive champion is uninitialized")
            if str(version.version) != self._expected():
                raise ValueError("adaptive alias differs from the lifecycle journal")
            return version, _verified_model(self.tracking, version, self.dataset, self.name)

    def _record(self, kind, cutoff, payload):
        return self.store.add(self.dataset, self.namespace, self.origin,
                              [(kind, self.strategy, cutoff, payload)])[0]

    def _events(self):
        return self.store.lifecycle(self.dataset, self.namespace, self.strategy)

    def _expected(self):
        return next((row["payload"]["target_version"] for row in reversed(self._events())
                     if row["payload"]["status"] == "committed"), None)

    def initialize(self):
        with self.locked():
            self._reconcile()
            version = self._alias()
            if version is not None:
                if str(version.version) != self._expected():
                    raise ValueError("adaptive alias differs from the lifecycle journal")
                return version, _verified_model(self.tracking, version, self.dataset, self.name)
            if self._expected() is not None:
                raise ValueError("adaptive champion alias is missing; reconcile the registry before initialization")
            historical = self.tracking.resolve_alias(self.dataset, "validation-selected")
            _verified_model(self.tracking, historical, self.dataset, model_name(self.dataset))
            try:
                self.client.create_registered_model(self.name, tags={
                    "parikshakai.dataset": self.dataset, "parikshakai.origin": self.origin,
                    "parikshakai.namespace": self.namespace, "parikshakai.policy": self.strategy,
                })
            except MlflowException as error:
                if error.error_code != "RESOURCE_ALREADY_EXISTS":
                    raise
            tags = {**historical.tags, "parikshakai.frozen_parent": f"{historical.name}/{historical.version}"}
            existing = [item for item in self.client.search_model_versions(f"name = '{self.name}'")
                        if item.run_id == historical.run_id and item.tags == tags]
            version = existing[0] if existing else self.client.create_model_version(
                self.name, historical.source, run_id=historical.run_id, tags=tags
            )
            bundle = _verified_model(self.tracking, version, self.dataset, self.name)
            self._transition("initialize", None, version, "frozen validation-selected initialization", None)
            return version, bundle

    def register(self, run_id, bundle, probe_rows, cutoff):
        with self.locked(), TemporaryDirectory() as directory:
            temp = Path(directory)
            bundle_path = temp / "bundle.joblib"
            joblib.dump(bundle, bundle_path, compress=3)
            sha = digest(bundle_path)
            local_artifact_path(self.client.get_run(run_id).info.artifact_uri)
            self.client.set_tag(run_id, "parikshakai.bundle_sha256", sha)
            package = temp / "model"
            _package_model(bundle_path, sha, package)
            probe_path = temp / "verification.json"
            probe = [{key: row[key] for key in FEATURES} for row in probe_rows]
            write_json(probe_path, {"features": probe, "probabilities": bundle.predict_probability(matrix(probe)).tolist()})
            self.client.log_artifacts(run_id, str(package), "model")
            self.client.log_artifact(run_id, str(probe_path))
            self.client.set_terminated(run_id, "FINISHED")
            run_root = local_artifact_path(self.client.get_run(run_id).info.artifact_uri)
            # Check the uploaded package and schema before creating a registry version.
            tags = {"parikshakai.dataset": self.dataset, "parikshakai.origin": ORIGIN,
                    "parikshakai.strategy": bundle.strategy, "parikshakai.feature_version": VERSION,
                    "parikshakai.bundle_sha256": sha, "parikshakai.mlmodel_sha256": digest(package / "MLmodel"),
                    "parikshakai.probe_sha256": digest(probe_path), "parikshakai.cutoff": str(cutoff),
                    "parikshakai.parent_version": self.client.get_run(run_id).data.tags["parikshakai.parent_version"]}
            source = (run_root / "model").as_uri()
            _verified_model(self.tracking, SimpleNamespace(name=self.name, status="READY", tags=tags,
                                                           source=source, run_id=run_id),
                            self.dataset, self.name)
            version = self.client.create_model_version(self.name, source, run_id=run_id, tags=tags)
            _verified_model(self.tracking, version, self.dataset, self.name)
            return version

    def promote(self, target, reason, *, approved, cutoff=None):
        if not approved or not reason.strip():
            raise ValueError("promotion requires approval and a reason")
        with self.locked():
            self._reconcile()
            source = self._alias()
            version = self.client.get_model_version(self.name, str(target))
            run = self.client.get_run(version.run_id)
            if (source is None or str(source.version) != self._expected()
                    or version.tags.get("parikshakai.origin") != ORIGIN
                    or run.data.tags.get("parikshakai.eligible") != "true"
                    or run.data.tags.get("parikshakai.decision") not in {"selected", "awaiting_approval"}
                    or str(source.version) != run.data.tags.get("parikshakai.parent_version")
                    or str(source.version) == str(target)):
                raise ValueError("promotion requires eligible evidence against the current champion")
            if cutoff is not None and str(cutoff) != version.tags.get("parikshakai.cutoff"):
                raise ValueError("promotion cutoff differs from candidate assessment")
            _verified_model(self.tracking, source, self.dataset, self.name)
            _verified_model(self.tracking, version, self.dataset, self.name)
            self._transition("promote", source, version, reason, int(version.tags["parikshakai.cutoff"]))

    def rollback(self, target, reason):
        if not reason.strip():
            raise ValueError("rollback requires a reason")
        with self.locked():
            self._reconcile()
            source = self._alias()
            verified = {event["payload"]["target_version"] for event in self._events()
                        if event["payload"]["status"] == "committed"}
            if (source is None or str(source.version) != self._expected()
                    or str(target) not in verified or str(source.version) == str(target)):
                raise ValueError("rollback requires a different previously active version")
            version = self.client.get_model_version(self.name, str(target))
            _verified_model(self.tracking, version, self.dataset, self.name)
            self._transition("rollback", source, version, reason, None)

    def reconcile(self):
        with self.locked():
            self._reconcile()

    def _finish(self, event_id, payload, status, detail=None):
        self.store.finish_transition(event_id, {**payload, "status": status, "resolved_at": now(), "detail": detail})

    def _transition(self, action, source, target, reason, cutoff):
        payload = {"action": action, "model": self.name, "alias": ACTIVE, "status": "pending",
                   "source_version": str(source.version) if source else None, "target_version": str(target.version),
                   "reason": reason, "run_id": target.run_id, "decision_cutoff": cutoff}
        event_id = self._record("lifecycle", cutoff, payload)
        try:
            self.client.set_registered_model_alias(self.name, ACTIVE, target.version)
        except REGISTRY_ERRORS as error:
            payload["abort_requested"] = True
            self.store.finish_transition(event_id, payload)
            self._recover(event_id, payload)
            raise ValueError(f"{action} alias change failed") from error
        if not self._recover(event_id, payload, verified_target=True):
            raise ValueError(f"{action} did not activate the requested version")

    def _reconcile(self):
        for event in self._events():
            if event["payload"]["status"] == "pending":
                self._recover(event["id"], event["payload"])

    def _recover(self, event_id, payload, *, verified_target=False):
        abort = payload.get("abort_requested", False)
        current = self._alias()
        actual = str(current.version) if current else None
        source, target = payload["source_version"], payload["target_version"]
        if actual == source:
            self._finish(event_id, payload, "aborted", "registry retained source alias")
        elif actual == target:
            if not abort and not verified_target:
                try:
                    _verified_model(self.tracking, current, self.dataset, self.name)
                except REGISTRY_ERRORS:
                    abort = True
            if abort:
                if source is None:
                    self.client.delete_registered_model_alias(self.name, ACTIVE)
                else:
                    previous = self.client.get_model_version(self.name, source)
                    _verified_model(self.tracking, previous, self.dataset, self.name)
                    self.client.set_registered_model_alias(self.name, ACTIVE, source)
                restored = self._alias()
                if (str(restored.version) if restored else None) != source:
                    raise ValueError("previous champion could not be restored; transition remains pending")
                self._finish(event_id, payload, "aborted", "restored previous alias after verification or write failure")
            else:
                self._finish(event_id, payload, "committed", None if verified_target else "reconciled registry alias")
                return True
        else:
            self._finish(event_id, payload, "conflict", "registry alias changed outside this journal")
            raise ValueError("adaptive registry alias conflicts with the lifecycle journal")
        return False

    def begin_run(self, strategy, parent, decision, cutoff):
        run = self.client.create_run(self.tracking.ensure_experiment(self.dataset), tags={
            "parikshakai.origin": ORIGIN, "parikshakai.dataset": self.dataset, "parikshakai.strategy": strategy,
            "parikshakai.registry_name": self.name, "parikshakai.namespace": self.namespace,
            "parikshakai.parent_version": str(parent), "parikshakai.cutoff": str(cutoff),
            "parikshakai.trigger": ",".join(decision["reasons"]), "parikshakai.evidence_origin": self.origin,
        }, run_name=f"{self.namespace}-{self.strategy}-{cutoff}-{strategy}")
        return run.info.run_id

    def report_run(self, run_id, result, provenance, fit, *, status=None):
        metrics = {key: value for prefix, values in result.get("metrics", {}).items()
                   for key, value in _values(prefix, values).items()}
        if fit:
            metrics.update(_values("fit", fit["timing"]))
        timestamp = int(time.time() * 1000)
        params = {"feature_version": VERSION, "ordered_features": list(FEATURES),
                  "decision_cutoff": result["cutoff"], "parent_version": result["parent_version"],
                  "source_sha256": provenance.get("source_sha256"), "policy_sha256": provenance.get("policy_sha256")}
        if fit:
            params.update(windows=fit["windows"], hyperparameters=fit["params"], seed=fit["seed"])
        self.client.log_batch(
            run_id, metrics=[Metric(key, value, timestamp, 0) for key, value in metrics.items()],
            params=[Param(key, json.dumps(value) if not isinstance(value, str) else value)
                    for key, value in params.items() if value is not None],
            synchronous=True,
        )
        self.client.log_dict(run_id, {**result, "provenance": provenance, "fit": fit}, "adaptive/evaluation.json")
        for key, value in {
            "eligible": str(result["eligible"]).lower(), "decision": result["decision"],
            "rejection_reason": "; ".join(result["reasons"]), "registered_version": result.get("version") or "",
        }.items():
            self.client.set_tag(run_id, f"parikshakai.{key}", value)
        if status:
            self.client.set_terminated(run_id, status)
