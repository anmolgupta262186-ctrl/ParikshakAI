"""Independent M7 fixtures for temporal boundaries, metrics and registry recovery."""

from parikshakai import ml_runtime

from dataclasses import replace
import json
import sqlite3
from types import SimpleNamespace

import joblib
import numpy as np
import pytest

from parikshakai.features import FEATURES, VERSION, CycleHistory, digest
from parikshakai.models import Bundle, matrix
from parikshakai.monitoring import replay
from parikshakai.monitoring.candidates import assessment, compare, fit_candidate, fit_windows
from parikshakai.monitoring.drift import monitor
from parikshakai.monitoring.lifecycle import ACTIVE, REPLAY, SYNTHETIC, Lifecycle
from parikshakai.monitoring.policy import Policy, TriggerState, signals
from parikshakai.monitoring.scoring import evaluate, summarize
from parikshakai.monitoring.store import AdaptiveStore
from parikshakai.registry import _package_model, model_name
from parikshakai.tracking import HISTORICAL, TrackingStore, local_artifact_path
from test_api import app, artifacts, get, settings


@pytest.fixture
def policy():
    return replace(Policy.read(), reference_cycles=4, batch_cycles=2, minimum_window_cycles=2,
                   minimum_window_rows=10, minimum_column_rows=5, minimum_monitor_class=2,
                   minimum_new_cycles=4, periodic_cycles=4, cooldown_cycles=4,
                   training_cycles=4, calibration_cycles=2, comparison_cycles=4,
                   minimum_fit_rows=8, minimum_fit_class=2, minimum_failure_cycles=3,
                   bootstrap_samples=100, bootstrap_block=2)


def rows(cycles):
    return [
        {**dict.fromkeys(FEATURES, float(i)), "execution_id": cycle * 10 + i, "test_case_id": str(i),
         "cycle_id": cycle, "failed": int(i >= 8), "previous_outcome": int(i >= 8),
         "cold_start": int(i == 0), "smoothed_failure_rate": 0.01 if i < 8 else 0.99}
        for cycle in cycles for i in range(10)
    ]


def test_evidently_stable_constants_known_shift_missing_and_invalid(policy):
    before, after = rows([1, 2]), rows([3, 4])
    for row in before + after:
        row["consecutive_passes"] = 0
        row["cycles_since_last_failure"] = None
    scores = [0.25] * len(before)
    stable, report = monitor(before, after, scores, scores, policy)
    by_name = {entry["column"]: entry for entry in stable["columns"]}
    assert report["metrics"] and all(metric["value"] == 0 for metric in report["metrics"])
    assert by_name["consecutive_passes"]["score"] == 0
    assert by_name["cycles_since_last_failure"]["status"] == "insufficient_nonmissing"
    assert stable["alerts"] == []

    for row in after:
        for feature in ("historical_execution_count", "historical_failure_count", "consecutive_passes", "consecutive_failures"):
            row[feature] += 1000
        row["rolling_failure_rate_3"] = None
    after[-1]["rolling_failure_rate_5"] = float("inf")
    shifted, evidence = monitor(before, after, scores, [0.9] * len(after), policy)
    assert shifted["alerts"] == ["feature_drift", "prediction_drift", "missingness", "invalid_values"]
    by_name = {entry["column"]: entry for entry in shifted["columns"]}
    assert by_name["prediction"]["score"] == pytest.approx(1)
    assert by_name["rolling_failure_rate_5"]["current_invalid"] == 1
    assert by_name["rolling_failure_rate_3"]["missingness_alert"]
    assert evidence["metrics"][0]["config"]["column"] == "historical_execution_count"


def test_drift_inclusive_threshold_and_insufficient_windows(policy):
    before, after = rows([1, 2]), rows([3, 4])
    score_before = [0.1] * 20
    score_after = [0.1] * 15 + [0.9] * 5
    measured, _ = monitor(before, after, score_before, score_after, policy)
    boundary = measured["columns"][-1]["score"]
    for threshold, expected in ((boundary, True), (boundary + 1e-5, False), (boundary - 1e-5, True)):
        observed, _ = monitor(before, after, score_before, score_after, replace(policy, drift_distance=threshold))
        assert observed["columns"][-1]["drift"] is expected
    insufficient, report = monitor(before, after[:3], score_before, score_after[:3], policy)
    assert not insufficient["eligible"] and not report["metrics"]
    with pytest.raises(ValueError, match="precede"):
        monitor(after, before, score_after, score_before, policy)


@pytest.mark.parametrize("target", [0, 1])
def test_single_class_windows_have_explicit_metrics(policy, target):
    test_rows = [{**row, "failed": target} for row in rows([3, 4])]
    observations = evaluate(test_rows, [0.5] * len(test_rows))
    metrics = summarize(observations)
    assert metrics["roc_auc"] is None
    assert metrics["brier_score"] == 0.25
    assert metrics["recall20"] == (0.2 if target else None)
    assert metrics["average_precision"] == (1.0 if target else None)
    assert metrics["apfd"] == (pytest.approx(0.5) if target else None)
    other = summarize(evaluate(rows([1, 2]), [0.5] * 20))
    assert signals({"alerts": [], "eligible": True}, metrics, other, policy) == ["prevalence_change"]


def test_retraining_alert_streaks_and_cooldown_are_reproducible(policy):
    def decisions():
        state = TriggerState("triggered")
        return [state.evaluate(policy, completed, alerts, None, final=completed == 14) for completed, alerts in [
            (2, ["feature_drift"]), (4, ["feature_drift"]), (6, ["feature_drift"]), (8, []),
            (10, ["feature_drift"]), (12, ["performance"]), (14, ["performance"]),
        ]]
    results = decisions()
    assert results == decisions()
    assert [result["trigger"] for result in results] == [False, True, False, False, False, False, False]
    assert results[2]["blockers"] == ["cooldown"]
    assert results[-1]["blockers"] == ["no next replay cycle"]
    assert not TriggerState("periodic").evaluate(policy, 4, [], "insufficient calibration")["trigger"]
    assert TriggerState("periodic").evaluate(policy, 4, [], None)["trigger"]


def test_cycle_history_freezes_every_candidate_before_current_and_future_feedback():
    def processing(future):
        history = CycleHistory()
        pair = [{"execution_id": index, "test_case_id": "same", "cycle_id": 1, "failed": failed}
                for index, failed in enumerate((0, 1))]
        view = history.project(pair)
        history.complete(pair)
        next_cycle = [{**pair[0], "cycle_id": 3, "failed": future}]
        next_view = history.project(next_cycle)
        history.complete(next_cycle)
        return view, next_view
    first, second = processing(0)
    assert (first, second) == processing(1)
    assert all("failed" not in row and row["historical_execution_count"] == 0 for row in first)
    assert second[0]["historical_execution_count"] == 2
    assert second[0]["historical_failure_rate"] == 0.5


@pytest.mark.parametrize("strategy", ["logistic", "xgboost_tuned", "smoothed"])
def test_fit_train_calibration_comparison_and_cutoff(policy, strategy):
    history = rows(range(1, 11))
    partitions, issue = fit_windows(history, 10, policy)
    assert issue is None
    params = {"n_estimators": 3, "max_depth": 2} if strategy == "xgboost_tuned" else None
    fitted = fit_candidate(strategy, partitions, 10, params, policy)
    windows = fitted.metadata["windows"]
    assert [windows[key]["last_cycle"] for key in ("train", "calibration", "comparison")] == [4, 6, 10]
    assert all(pool["num_threads"] <= 4 for pool in fitted.metadata["threadpools"])
    assert all(pool["num_threads"] == 1 for pool in fitted.metadata["threadpools"] if pool["user_api"] == "blas")
    changed = {**partitions, "comparison": [{**r, "failed": 1 - r["failed"]} for r in partitions["comparison"]]}
    perturbed = fit_candidate(strategy, changed, 10, params, policy)
    np.testing.assert_allclose(fitted.predict_probability(matrix(history)), perturbed.predict_probability(matrix(history)),
                               rtol=0, atol=0)
    with pytest.raises(ValueError, match="cutoff"):
        fit_windows(history, 9, policy)


def test_paired_promotion_acceptance_and_rejection(policy):
    fixture = rows(range(1, 5))
    best = compare(Bundle("smoothed", 0.2), fixture)
    flat = compare(Bundle("constant", 0.2), fixture)
    evidence = assessment(best, flat, best, policy)
    assert evidence["eligible"] and evidence["comparisons"]["champion"]["paired_lower_bound"] == 1
    assert assessment(best, flat, best, policy) == evidence
    assert not assessment(flat, best, best, policy)["eligible"]
    assert assessment(best[:1], flat[:1], flat[:1], policy)["reasons"] == ["insufficient evidence"]


def historical(tracking, dataset, directory):
    client = tracking.client
    name = model_name(dataset)
    client.create_registered_model(name)
    for alias, bundle in (("validation-selected", Bundle("constant", 0.2)),
                          ("historical-reference", Bundle("smoothed", 0.2))):
        run = client.create_run(tracking.ensure_experiment(dataset))
        run_id = run.info.run_id
        path = directory / "example.joblib"
        joblib.dump(bundle, path)
        sha = digest(path)
        tags = {"parikshakai.origin": HISTORICAL, "parikshakai.dataset": dataset,
                "parikshakai.bundle_sha256": sha, "parikshakai.strategy": bundle.strategy,
                "parikshakai.feature_version": VERSION}
        for key, value in tags.items():
            client.set_tag(run_id, key, value)
        model = directory / f"model-{alias}"
        _package_model(path, sha, model)
        client.log_artifacts(run_id, str(model), "model")
        client.set_terminated(run_id, "FINISHED")
        root = local_artifact_path(run.info.artifact_uri)
        version = client.create_model_version(name, (root / "model").as_uri(), run_id=run_id,
                                              tags={**tags, "parikshakai.mlmodel_sha256": digest(model / "MLmodel")})
        client.set_registered_model_alias(name, alias, version.version)


@pytest.fixture
def synthetic(tmp_path, policy):
    tracking = TrackingStore(f"sqlite:///{tmp_path / 'mlflow' / 'tracking.db'}")
    store = AdaptiveStore(tmp_path / "app.db")
    historical(tracking, "synthetic", tmp_path)
    lifecycle = Lifecycle(tracking, store, "synthetic", "fixture", "local", SYNTHETIC)
    initial, incumbent = lifecycle.initialize()
    test_rows = rows(range(1, 5))
    challenger = Bundle("smoothed", 0.2)
    run = lifecycle.begin_run("smoothed", initial.version, {"reasons": ["synthetic control"]}, 4)
    evidence = assessment(compare(challenger, test_rows), compare(incumbent, test_rows),
                          compare(challenger, test_rows), policy)
    assert evidence["eligible"], evidence["reasons"]
    version = lifecycle.register(run, challenger, test_rows[:10], 4)
    lifecycle.report_run(run, {**evidence, "strategy": "smoothed", "cutoff": 4, "parent_version": "1",
                               "version": version.version, "decision": "awaiting_approval"}, {}, None)
    return lifecycle, version, store, tracking


def test_synthetic_promotion_rollback_and_original_alias_preservation(synthetic):
    lifecycle, challenger, store, tracking = synthetic
    with pytest.raises(ValueError, match="approval"):
        lifecycle.promote(challenger.version, "synthetic", approved=False, cutoff=4)
    lifecycle.promote(challenger.version, "synthetic passed paired policy", approved=True)
    assert str(lifecycle.active()[0].version) == "2"
    lifecycle.rollback("1", "synthetic rollback verification")
    assert str(lifecycle.active()[0].version) == "1"
    events = store.lifecycle("synthetic", "fixture", "local")
    assert [(e["payload"]["action"], e["payload"]["status"]) for e in events] == [
        ("initialize", "committed"), ("promote", "committed"), ("rollback", "committed"),
    ]
    assert events[1]["payload"]["decision_cutoff"] == events[1]["cutoff"] == 4
    assert events[-1]["payload"]["source_version"] == "2"
    assert events[-1]["payload"]["target_version"] == "1"
    assert str(tracking.resolve_alias("synthetic", "validation-selected").version) == "1"
    assert str(tracking.resolve_alias("synthetic", "historical-reference").version) == "2"


@pytest.mark.parametrize("failure", ["missing", "modified", "schema", "prediction"])
def test_invalid_candidate_leaves_champion(synthetic, failure):
    lifecycle, challenger, _, tracking = synthetic
    bundle = local_artifact_path(challenger.source) / "data/bundle/bundle.joblib"
    if failure == "missing":
        bundle.unlink()
    elif failure == "modified":
        bundle.write_bytes(b"invalid joblib")
    elif failure == "schema":
        tracking.client.set_model_version_tag(lifecycle.name, challenger.version, "parikshakai.feature_version", "wrong")
    else:
        path = local_artifact_path(challenger.source).parent / "verification.json"
        probe = json.loads(path.read_text())
        probe["probabilities"][0] = 0.99
        path.write_text(json.dumps(probe))
        tracking.client.set_model_version_tag(lifecycle.name, challenger.version, "parikshakai.probe_sha256", digest(path))
    with pytest.raises((ValueError, OSError)):
        lifecycle.promote(challenger.version, "invalid", approved=True, cutoff=4)
    assert str(lifecycle.active()[0].version) == "1"


def test_candidate_pending_round_selection_cannot_be_promoted(synthetic):
    lifecycle, challenger, _, tracking = synthetic
    tracking.client.set_tag(challenger.run_id, "parikshakai.decision", "eligible")
    with pytest.raises(ValueError, match="eligible evidence"):
        lifecycle.promote(challenger.version, "incomplete round", approved=True)
    assert str(lifecycle.active()[0].version) == "1"


def test_candidate_requires_eligible_artifact_and_matching_champion(synthetic):
    lifecycle, challenger, _, tracking = synthetic
    tracking.client.set_tag(challenger.run_id, "parikshakai.eligible", "false")
    with pytest.raises(ValueError, match="eligible evidence"):
        lifecycle.promote(challenger.version, "synthetic", approved=True, cutoff=4)
    assert str(lifecycle.active()[0].version) == "1"


@pytest.mark.parametrize("after_update", [False, True])
def test_alias_update_error_keeps_previous_champion(synthetic, monkeypatch, after_update):
    lifecycle, challenger, store, tracking = synthetic
    original = tracking.client.set_registered_model_alias

    def fail(name, alias, version):
        if str(version) == "2":
            if after_update:
                original(name, alias, version)
            raise OSError("simulated alias update problem")
        return original(name, alias, version)

    monkeypatch.setattr(tracking.client, "set_registered_model_alias", fail)
    with pytest.raises(ValueError, match="alias change failed"):
        lifecycle.promote(challenger.version, "synthetic", approved=True, cutoff=4)
    assert str(lifecycle.active()[0].version) == "1"
    assert store.lifecycle("synthetic", "fixture", "local")[-1]["payload"]["status"] == "aborted"


def test_reconcile_retries_restoration_after_reported_alias_write_failure(synthetic, monkeypatch):
    lifecycle, challenger, store, tracking = synthetic
    original = tracking.client.set_registered_model_alias

    def fail_twice(name, alias, version):
        if str(version) == "2":
            original(name, alias, version)
        raise OSError("simulated alias write failed")

    with monkeypatch.context() as failure:
        failure.setattr(tracking.client, "set_registered_model_alias", fail_twice)
        with pytest.raises(OSError, match="alias write failed"):
            lifecycle.promote(challenger.version, "synthetic", approved=True, cutoff=4)
    pending = store.lifecycle("synthetic", "fixture", "local")[-1]["payload"]
    assert pending["status"] == "pending" and pending["abort_requested"]
    lifecycle.reconcile()
    assert str(lifecycle.active()[0].version) == "1"
    assert store.lifecycle("synthetic", "fixture", "local")[-1]["payload"]["status"] == "aborted"


def test_partial_commit_can_reconcile_on_next_command(synthetic, monkeypatch):
    lifecycle, challenger, store, tracking = synthetic

    def fail(*args):
        raise sqlite3.OperationalError("simulated durable acknowledgement failure")

    with monkeypatch.context() as failure:
        failure.setattr(store, "finish_transition", fail)
        with pytest.raises(sqlite3.OperationalError, match="acknowledgement"):
            lifecycle.promote(challenger.version, "synthetic", approved=True, cutoff=4)
    assert str(tracking.client.get_model_version_by_alias(lifecycle.name, ACTIVE).version) == "2"
    assert store.lifecycle("synthetic", "fixture", "local")[-1]["payload"]["status"] == "pending"
    lifecycle.reconcile()
    assert str(lifecycle.active()[0].version) == "2"
    event = store.lifecycle("synthetic", "fixture", "local")[-1]["payload"]
    assert (event["status"], event["detail"]) == ("committed", "reconciled registry alias")


def test_monitoring_api_pagination_scope_and_missing_storage(app, settings):
    path = "/datasets/fixture/monitoring/"
    assert get(app, path + "summary")[2]["status"] == "unavailable"
    assert not settings.database.exists()
    assert get(app, "/datasets/wrong/monitoring/drift")[0] == 404
    assert get(app, path + "drift?limit=201")[0] == 422
    store = AdaptiveStore(settings.database)
    for name in ("monitoring", "drift", "performance", "retraining", "candidate", "lifecycle", "comparison"):
        payload = ({"model": "parikshakai-fixture-m7-replay-triggered",
                    "alias": ACTIVE, "status": "committed", "source_version": None,
                    "target_version": "1"} if name == "lifecycle" else {"actual": True})
        store.add("fixture", "replay", REPLAY, [(name, "triggered", cycle, payload) for cycle in (2, 4)])
    for route in ("summary", "drift", "performance", "retraining", "candidates", "lifecycle", "comparison"):
        status, _, page = get(app, path + route + "?limit=1&offset=1")
        assert status == 200
        assert page["total"] == 2 and page["items"][0]["cutoff"] == 2
    assert get(app, path + "active")[2]["items"][0]["status"] == "unavailable"


def test_dry_replay_ranks_before_label_queries_and_is_reproducible(tmp_path, policy, monkeypatch):
    snapshot = tmp_path / "fixture.sqlite"
    with sqlite3.connect(snapshot) as db:
        db.executescript("""
            CREATE TABLE cycles (cycle_id INTEGER PRIMARY KEY, split TEXT);
            CREATE TABLE executions (execution_id INTEGER PRIMARY KEY, test_case_id TEXT, cycle_id INTEGER, failed INTEGER);
        """)
        db.executemany("INSERT INTO cycles VALUES (?, ?)", [
            (i, "train" if i <= 6 else "validation" if i <= 10 else "holdout") for i in range(1, 17)
        ])
        db.executemany("INSERT INTO executions VALUES (:execution_id, :test_case_id, :cycle_id, :failed)", rows(range(1, 17)))
    monkeypatch.setattr(replay, "_frozen_inputs", lambda *args: (snapshot, {}, {}, {}))
    monkeypatch.setattr(replay, "_frozen_bundle", lambda *args: Bundle("smoothed", 0.2))
    monkeypatch.setattr(replay, "_validate_frozen_scores", lambda *args: None)
    calls = []
    for name in ("rank", "_outcomes"):
        original = getattr(replay, name)

        def tracked(*args, _original=original, _name=name):
            cycle = args[0] if _name == "rank" else args[1]
            if cycle > 10:
                calls.append((_name, cycle))
            return _original(*args)

        monkeypatch.setattr(replay, name, tracked)
    tracker = SimpleNamespace(uri=f"sqlite:///{tmp_path / 'not-used.db'}", client=None)
    store = AdaptiveStore(tmp_path / "not-written.db")
    summaries = [replay.run_dataset(None, "synthetic", tmp_path, None, tmp_path / name,
                                    name, policy, tracker, store, "dry-run") for name in ("first", "second")]
    for index, cycle in enumerate([*range(11, 17)] * 2):
        assert calls[index * 5:index * 5 + 5] == [("rank", cycle)] * 4 + [("_outcomes", cycle)]
    assert summaries[0]["policies"] == summaries[1]["policies"]
    assert summaries[0]["results"] == summaries[1]["results"]
    assert not store.path.exists()
