"""Exploratory retrospective replay of frozen and adaptive ABB policies."""

from .. import ml_runtime

from collections import Counter
from contextlib import closing
from dataclasses import asdict
from enum import StrEnum
from itertools import batched
import json
from pathlib import Path
import resource
import sqlite3
import time
import tomllib

import numpy as np

from ..features import FEATURES, VERSION, CycleHistory, digest, write_json
from ..models import matrix
from ..registry import PROBABILITY_ATOL, model_name
from ..sources import verify
from .candidates import STRATEGIES, assessment, compare, fingerprint, fit_candidate, fit_windows
from .drift import monitor
from .lifecycle import ACTIVE, REPLAY, REGISTRY_ERRORS, Lifecycle, _verified_model, identity
from .policy import TriggerState, signals
from .scoring import evaluate, observe, rank, summarize


class Strategy(StrEnum):
    FROZEN = "frozen_validation_selected"
    BASELINE = "frozen_smoothed"
    PERIODIC = "periodic"
    TRIGGERED = "triggered"


POLICIES = (Strategy.PERIODIC, Strategy.TRIGGERED)


def _frozen_inputs(config, dataset, m2, recipe_path):
    source = config.datasets[dataset]
    directory = m2 / dataset
    with (config.raw_dir / source.filename).open("rb") as stream:
        verify(stream, source)
    snapshot = config.output_dir / f"{dataset}.sqlite3"
    selection = json.loads((directory / "selection.json").read_text())
    manifest = json.loads((directory / "feature_manifest.json").read_text())
    selection_sha = digest(directory / "selection.json")
    holdout_report = json.loads((directory / "holdout_report.json").read_text())
    recipe = tomllib.loads(recipe_path.read_text())["datasets"][dataset]
    if (manifest != selection["manifest"] or selection["dataset"] != dataset or manifest["source"] != asdict(source)
            or digest(snapshot) != manifest["snapshot_sha256"]
            or digest(directory / "features.csv") != manifest["features_sha256"]
            or manifest["ordered_features"] != list(FEATURES) or manifest["feature_version"] != VERSION
            or selection["holdout_used_for_selection"] is not False
            or holdout_report["selection_sha256"] != selection_sha
            or recipe["run_id"] != selection["run_id"] or recipe["source_sha256"] != source.sha256
            or recipe["selected_strategy"] != selection["selected_strategy"]):
        raise ValueError(f"{dataset}: frozen source, M2 selection, recipe or feature lineage mismatch")
    provenance = {"source_sha256": source.sha256, "source_revision": source.revision,
                  "snapshot_sha256": manifest["snapshot_sha256"], "features_sha256": manifest["features_sha256"],
                  "selection_sha256": selection_sha, "m2_run_id": selection["run_id"],
                  "recipe_sha256": digest(recipe_path), "ordered_features": list(FEATURES), "feature_version": VERSION}
    return snapshot, selection, provenance, recipe["xgboost_tuned"]


def _frozen_bundle(tracking, dataset, alias, selection):
    version = tracking.resolve_alias(dataset, alias)
    strategy = selection["selected_strategy"] if alias == "validation-selected" else "smoothed"
    if (version.tags["parikshakai.m2_run_id"] != selection["run_id"]
            or version.tags["parikshakai.bundle_sha256"] != selection["models"][strategy]["bundle_sha256"]
            or version.tags["parikshakai.strategy"] != strategy):
        raise ValueError(f"{dataset}: original registry alias differs from frozen selection metadata")
    return _verified_model(tracking, version, dataset, model_name(dataset))


def _candidates(db, cycle):
    return [dict(row) for row in db.execute("""
        SELECT execution_id, test_case_id, cycle_id FROM executions
        WHERE cycle_id = ? ORDER BY execution_id
    """, (cycle,))]


def _outcomes(db, cycle):
    return dict(db.execute("SELECT execution_id, failed FROM executions WHERE cycle_id = ?", (cycle,)))


def _complete(history, rows, outcomes):
    completed = [{**row, "failed": outcomes[row["execution_id"]]} for row in rows]
    history.complete(completed)
    return completed


def _trial_round(lifecycle, parent, champion, baseline, partitions, cutoff, recipe, policy,
                 trigger, provenance, promotion_mode):
    comparison = partitions["comparison"]
    anchor, historical = compare(champion, comparison), compare(baseline, comparison)
    results = []
    for strategy in STRATEGIES:
        result = {"strategy": strategy, "eligible": False, "decision": "rejected", "reasons": [],
                  "fit_completed": False, "fit": None, "version": None, "cutoff": cutoff,
                  "parent_version": str(parent.version), "model": lifecycle.name}
        run_id = lifecycle.begin_run(strategy, parent.version, trigger, cutoff)
        result["run_id"] = run_id
        try:
            bundle = fit_candidate(strategy, partitions, cutoff,
                                   recipe if strategy == "xgboost_tuned" else None, policy)
            result.update(fit_completed=True, fit=bundle.metadata)
            candidate = compare(bundle, comparison)
            result.update(assessment(candidate, anchor, historical, policy))
            if result["eligible"]:
                result["decision"] = "eligible"
            stride = max(1, len(comparison) // 32)
            version = lifecycle.register(run_id, bundle, comparison[::stride][:32], cutoff)
            result["version"] = str(version.version)
            lifecycle.report_run(run_id, result, provenance, bundle.metadata)
        except REGISTRY_ERRORS as error:
            result.update(eligible=False, decision="rejected", reasons=[f"candidate validation or training failed ({type(error).__name__}): {error}"])
            lifecycle.report_run(run_id, result, provenance, result["fit"], status="FAILED")
        results.append(result)

    eligible = [result for result in results if result["eligible"]]
    eligible.sort(key=lambda result: (
        -result["metrics"]["candidate"]["recall20"], -result["metrics"]["candidate"]["average_precision"],
        result["metrics"]["candidate"]["brier_score"], STRATEGIES.index(result["strategy"])
    ))
    for index, result in enumerate(eligible):
        if index > 0:
            result.update(decision="rejected", reasons=["another eligible challenger ranked first"])
        elif promotion_mode == "review":
            result.update(decision="awaiting_approval", reasons=["local approval required"])
        else:
            result["decision"] = "selected"
            lifecycle.report_run(result["run_id"], result, provenance, result["fit"])
            try:
                lifecycle.promote(result["version"], "frozen replay policy criteria met", approved=True, cutoff=cutoff)
            except REGISTRY_ERRORS as error:
                result.update(decision="rejected", reasons=[f"promotion failed ({type(error).__name__}): {error}"])
            else:
                result["decision"] = "promoted"
        lifecycle.report_run(result["run_id"], result, provenance, result["fit"])
    return results


def _validate_frozen_scores(frozen_rows, directory, selection):
    import csv

    for strategy, key in ((selection["selected_strategy"], Strategy.FROZEN), ("smoothed", Strategy.BASELINE)):
        with (directory / strategy / "holdout_predictions.csv").open(newline="") as stream:
            expected = {int(row["execution_id"]): float(row["predicted_failure_probability"]) for row in csv.DictReader(stream)}
        actual = frozen_rows[key]
        if actual.keys() != expected.keys() or not np.allclose(
            [actual[key] for key in expected], list(expected.values()), rtol=0, atol=PROBABILITY_ATOL
        ):
            raise ValueError(f"replay probabilities disagree with frozen {strategy} export")


def run_dataset(config, dataset, m2, recipe, output, namespace, policy, tracking, store, mode):
    start = time.perf_counter()
    snapshot, selection, provenance, params = _frozen_inputs(config, dataset, m2, recipe)
    provenance.update(policy_sha256=fingerprint(asdict(policy)), origin=REPLAY)
    frozen = _frozen_bundle(tracking, dataset, "validation-selected", selection)
    baseline = _frozen_bundle(tracking, dataset, "historical-reference", selection)
    states = {strategy: TriggerState(strategy) for strategy in POLICIES}
    lifecycles = {strategy: Lifecycle(tracking, store, dataset, namespace, strategy, REPLAY) for strategy in POLICIES}
    if mode != "dry-run":
        with lifecycles[Strategy.PERIODIC].locked():
            if (store.page(dataset, "replay_start", 0, 1, namespace=namespace)["total"]
                    or any(lifecycle._events() or lifecycle._alias() is not None for lifecycle in lifecycles.values())):
                raise ValueError("adaptive replay namespace already exists; choose a fresh namespace and output")
            store.add(dataset, namespace, REPLAY, [("replay_start", None, None, {"mode": mode})])
        for lifecycle in lifecycles.values():
            lifecycle.initialize()

    history = CycleHistory()
    completed = []
    observations = {strategy: [] for strategy in Strategy}
    frozen_rows = {strategy: {} for strategy in (Strategy.FROZEN, Strategy.BASELINE)}
    stats = {strategy: Counter() for strategy in POLICIES}
    alerts_total = {strategy: Counter() for strategy in POLICIES}
    changes = {strategy: [] for strategy in POLICIES}
    diagnostics = []
    output.mkdir(parents=True)
    write_json(output / "protocol.json", {"config": asdict(policy), "provenance": provenance,
                                        "mode": mode, "namespace": namespace})

    with closing(sqlite3.connect(f"{snapshot.as_uri()}?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        cycles = list(db.execute("SELECT cycle_id, split FROM cycles WHERE split IS NOT NULL ORDER BY cycle_id"))
        pre, holdout = ([row["cycle_id"] for row in cycles if (row["split"] == "holdout") == match]
                        for match in (False, True))
        validation = [row["cycle_id"] for row in cycles if row["split"] == "validation"]
        reference_cycles = set(validation[-policy.reference_cycles:])
        if not pre or not holdout or pre[-1] >= holdout[0] or len(reference_cycles) != policy.reference_cycles:
            raise ValueError("insufficient or out-of-order frozen partitions for the replay protocol")
        reference = []
        for cycle in pre:
            features = history.project(_candidates(db, cycle))
            batch = _complete(history, features, _outcomes(db, cycle))
            completed.extend(batch)
            if cycle in reference_cycles:
                reference.extend(batch)
        reference_scores = frozen.predict_probability(matrix(reference))
        reference_metrics = summarize(evaluate(reference, reference_scores))
        for index, batch_cycles in enumerate(batched(holdout, policy.batch_cycles), 1):
            cutoff = batch_cycles[-1]
            final = cutoff == holdout[-1]
            models = {Strategy.FROZEN: frozen, Strategy.BASELINE: baseline}
            active = {}
            monitored_scores = {strategy: [] for strategy in POLICIES}
            current = []
            window_observations = {strategy: [] for strategy in Strategy}
            for strategy, lifecycle in lifecycles.items():
                version, models[strategy] = (None, frozen) if mode == "dry-run" else lifecycle.active()
                active[strategy] = version
            for cycle in batch_cycles:
                features = history.project(_candidates(db, cycle))
                x = matrix(features)
                probabilities = {strategy: model.predict_probability(x) for strategy, model in models.items()}
                rankings = {strategy: rank(cycle, features, scores) for strategy, scores in probabilities.items()}
                outcomes = _outcomes(db, cycle)
                batch = _complete(history, features, outcomes)
                completed.extend(batch)
                current.extend(batch)
                for strategy, ranking in rankings.items():
                    inspected = observe(ranking, outcomes)
                    observations[strategy].append(inspected)
                    window_observations[strategy].append(inspected)
                    if strategy in monitored_scores:
                        monitored_scores[strategy].extend(probabilities[strategy])
                    else:
                        frozen_rows[strategy].update((row["execution_id"], float(p)) for row, p in
                                                     zip(features, probabilities[strategy], strict=True))

            partitions, issue = fit_windows(completed, cutoff, policy)
            audit_records = []
            for strategy in POLICIES:
                drift, report = monitor(reference, current, reference_scores, monitored_scores[strategy], policy)
                metrics = summarize(window_observations[strategy])
                alerts = signals(drift, metrics, reference_metrics, policy)
                alerts_total[strategy].update(alerts)
                trigger = states[strategy].evaluate(policy, min(index * policy.batch_cycles, len(holdout)),
                                                    alerts, issue, final=final)
                version = active[strategy]
                scope = {"model_version": str(version.version) if version is not None else None,
                         "strategy": strategy, "cutoff": cutoff, "window_index": index,
                         "first_cycle": batch_cycles[0], "reference": drift["reference"], "origin": REPLAY,
                         "first_eligible_cycle_after_decision": None if final else holdout[index * policy.batch_cycles]}
                report_path = f"evidently-{strategy}-{cutoff}.json"
                write_json(output / report_path, {**report, "scope": scope, "policy_version": policy.version})
                drift.update(scope=scope, report=report_path)
                metrics.update(scope=scope, reference_metrics=reference_metrics)
                decision = {**trigger, "scope": scope, "alerts": alerts, "candidate_count": 0,
                            "mode": mode, "comparison_last_cycle": cutoff if partitions else None}
                audit_records.extend([
                    ("monitoring", strategy, cutoff, {**scope, "current": drift["current"], "alerts": alerts,
                                                     "eligible": drift["eligible"], "shifted_features": drift["shifted_features"],
                                                     "report": report_path}),
                    ("drift", strategy, cutoff, drift),
                    ("performance", strategy, cutoff, metrics),
                ])
                stats[strategy]["windows"] += 1
                if trigger["trigger"]:
                    stats[strategy]["triggers"] += 1
                if trigger["trigger"] and mode != "dry-run":
                    results = _trial_round(lifecycles[strategy], version, models[strategy], baseline,
                                           partitions, cutoff, params, policy, trigger, provenance, mode)
                    decision["candidate_count"] = len(results)
                    stats[strategy]["rounds"] += 1
                    for result in results:
                        stats[strategy]["fits"] += int(result["fit_completed"])
                        stats[strategy]["estimator_fits"] += int(result["fit_completed"] and result["strategy"] != "smoothed")
                        stats[strategy]["rejections"] += int(result["decision"] == "rejected")
                        stats[strategy]["promotions"] += int(result["decision"] == "promoted")
                        stats[strategy]["fit_seconds"] += result["fit"]["timing"]["wall_seconds"] if result["fit"] else 0
                        audit_records.append(("candidate", strategy, cutoff, result))
                        if result["decision"] == "promoted":
                            states[strategy].reset()
                            changes[strategy].append({"from": str(version.version), "to": result["version"], "cutoff": cutoff,
                                                      "effective_cycle": scope["first_eligible_cycle_after_decision"]})
                audit_records.append(("retraining", strategy, cutoff, decision))
            diagnostics.extend({"kind": kind, "strategy": strategy, "cutoff": cut, "payload": payload}
                               for kind, strategy, cut, payload in audit_records)
            if mode != "dry-run":
                store.add(dataset, namespace, REPLAY, audit_records)

    _validate_frozen_scores(frozen_rows, m2 / dataset, selection)
    summary = {
        "dataset": dataset, "namespace": namespace, "origin": REPLAY, "mode": mode,
        "cohort": {"cycles": len(holdout), "first_cycle": holdout[0], "last_cycle": holdout[-1]},
        "reference": {**reference_metrics, "first_cycle": min(reference_cycles), "last_cycle": max(reference_cycles)},
        "results": {strategy: summarize(observations[strategy]) for strategy in Strategy},
        "policies": {strategy: {**dict.fromkeys(("windows", "triggers", "rounds", "fits", "estimator_fits",
                                                 "rejections", "promotions", "fit_seconds"), 0),
                                **stats[strategy], "alerts": dict(alerts_total[strategy]), "changes": changes[strategy],
                                "model": identity(dataset, namespace, strategy) if mode != "dry-run" else None,
                                "alias": ACTIVE if mode != "dry-run" else None}
                     for strategy in POLICIES},
        "provenance": provenance, "elapsed_seconds": time.perf_counter() - start,
        "process_peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
    }
    write_json(output / "diagnostics.json", {"records": diagnostics})
    write_json(output / "summary.json", summary)
    if mode != "dry-run":
        store.add(dataset, namespace, REPLAY, [("comparison", None, holdout[-1], summary)])
    return summary
