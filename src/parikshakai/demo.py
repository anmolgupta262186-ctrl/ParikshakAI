"""Generate and measure an independent, deliberately failing offline pytest fixture."""

from . import ml_runtime

import argparse
import fcntl
from hashlib import sha256
import json
import os
import random
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp
from time import perf_counter

from .pytest_ci.planning import export_csv, make_plan, read_json, write_json
from .pytest_ci.runner import Checkout, discover, execute

SEED = 42
ORIGIN = "generated-fixture"
REPOSITORY = "parikshakai-demo"
MODEL = "generated-pytest-baseline"
ALIAS = "fixture-active"


def fixture_source():
    rng = random.Random(SEED)
    values = [rng.randint(1, 99) for _ in range(2)]
    return f"""import time

import pytest


def test_a_smoke():
    time.sleep(0.05)
    assert 2 + 2 == 4


@pytest.mark.parametrize("value", {values!r}, ids=["first", "second"])
def test_b_positive(value):
    time.sleep(0.05)
    assert value > 0


@pytest.mark.skip(reason="controlled fixture skip")
def test_c_skip():
    raise AssertionError


def test_z_controlled_failure():
    time.sleep(0.05)
    assert "generated" == "controlled failure"
"""


def fixture_checkout(root):
    (root / "test_demo.py").write_text(fixture_source(), encoding="utf-8")
    (root / ".gitignore").write_text("__pycache__/\n.pytest_cache/\n", encoding="utf-8")
    environment = {**os.environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null",
                   "GIT_AUTHOR_DATE": "2026-01-01T00:00:00Z", "GIT_COMMITTER_DATE": "2026-01-01T00:00:00Z"}
    for options in (["init", "-q", "--object-format=sha1", "--template="], ["add", "--", ".gitignore", "test_demo.py"],
                    ["-c", "user.name=ParikshakAI fixture", "-c", "user.email=fixture@example.invalid",
                     "commit", "-qm", "Create generated demonstration fixture"]):
        subprocess.run(["git", *options], cwd=root, env=environment, check=True, capture_output=True)
    return Checkout(root, REPOSITORY, Path(sys.executable))


def measure(checkout, root):
    results = []
    for name, mode in (("cold", "prioritized-full"), ("informed", "fast-feedback")):
        directory = root / name
        directory.mkdir()
        manifest = discover(checkout, directory, timeout=60)
        start = perf_counter()
        plan = make_plan(manifest, root, count=2)
        planning_seconds = perf_counter() - start
        write_json(directory / "plan.json", plan)
        export_csv(directory / "plan.csv", plan)
        execution = execute(checkout, directory, timeout=60, mode=mode, plan=plan)
        failure = "test_demo.py::test_z_controlled_failure"
        if (execution["exit_status"] != 1 or execution["manifest_coverage"] != 1
                or execution["tests"][failure]["outcome"] != "failed"
                or execution["fallback_reason"] is not None):
            raise ValueError("the controlled failure fixture did not produce the expected complete validation")
        if (failure in plan["selected"]) != (name == "informed"):
            raise ValueError("the controlled failure did not move into the history-informed selection")
        results.append({"name": name, "mode": mode, "plan": plan, "execution": execution,
                        "discovery_seconds": read_json(directory / "discovery.json")["wall_seconds"],
                        "planning_seconds": planning_seconds})
    return results


def track(root, results):
    from mlflow import MlflowClient
    from mlflow.exceptions import MlflowException

    client = MlflowClient(tracking_uri=f"sqlite:///{root / 'tracking.db'}")
    experiment = client.get_experiment_by_name("Generated pytest fixture")
    experiment_id = experiment.experiment_id if experiment else client.create_experiment(
        "Generated pytest fixture", artifact_location=(root / "mlflow-artifacts").as_uri(),
        tags={"parikshakai.origin": ORIGIN})
    try:
        client.get_registered_model(MODEL)
    except MlflowException as error:
        if error.error_code != "RESOURCE_DOES_NOT_EXIST":
            raise
        client.create_registered_model(MODEL, tags={"parikshakai.origin": ORIGIN},
                                       description="JSON risk and duration baseline from generated pytest fixture runs.")
    evidence = []
    for result in results:
        execution, plan = result["execution"], result["plan"]
        run = client.create_run(experiment_id, run_name=result["name"], tags={"parikshakai.origin": ORIGIN})
        run_id = run.info.run_id
        for key, metric in (("suite_seconds", execution["wall_seconds"]),
                            ("first_failure_seconds", execution["first_failure_seconds"]),
                            ("candidate_coverage", execution["manifest_coverage"])):
            client.log_metric(run_id, key, metric)
        client.log_param(run_id, "schedule_fingerprint", plan["fingerprint"])
        client.log_param(run_id, "seed", SEED)
        client.log_dict(run_id, plan["estimates"], "baseline/estimates.json")
        version = client.create_model_version(MODEL, f"{run.info.artifact_uri}/baseline", run_id,
                                              tags={"parikshakai.origin": ORIGIN})
        client.set_terminated(run_id, "FINISHED")
        client.set_registered_model_alias(MODEL, ALIAS, version.version)
        if client.get_model_version_by_alias(MODEL, ALIAS).version != version.version:
            raise ValueError("fixture registry alias did not resolve to the published version")
        evidence.append({"run_id": run_id, "experiment_id": experiment_id, "model": MODEL,
                         "version": version.version, "alias": ALIAS,
                         "event": "Initialized cold-start baseline" if not evidence else "Activated history baseline"})
    return evidence


def generate(root, *, tracking=True):
    root = root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    completed = root / "evidence.json"
    with (root / "generate.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if completed.exists():
            return read_json(completed)
        work = Path(mkdtemp(prefix="measurement-", dir=root))
        with TemporaryDirectory(prefix="parikshakai-demo-") as checkout_dir:
            checkout = fixture_checkout(Path(checkout_dir))
            measured = measure(checkout, work)
        tracking_rows = track(root, measured) if tracking else [None] * len(measured)
        evidence = {"origin": ORIGIN, "seed": SEED, "fixture_sha256": sha256(fixture_source().encode()).hexdigest(),
                    "runs": []}
        for item, tracked in zip(measured, tracking_rows, strict=True):
            execution, plan = item["execution"], item["plan"]
            evidence["runs"].append({
                "name": item["name"], "mode": item["mode"], "schedule_fingerprint": plan["fingerprint"],
                "execution_fingerprint": execution["fingerprint"], "cutoff": plan["manifest"]["created_at"],
                "eligible": execution["eligible_count"], "selected": execution["selected_count"],
                "deferred": execution["deferred_count"], "completed": execution["manifest_completed_count"],
                "exit_status": execution["exit_status"], "first_failure_seconds": execution["first_failure_seconds"],
                "discovery_seconds": item["discovery_seconds"], "planning_seconds": item["planning_seconds"],
                "suite_seconds": execution["wall_seconds"], "estimated_seconds": execution["matched_estimated_seconds"],
                "actual_seconds": execution["matched_actual_seconds"], "tracking": tracked,
                "tests": [{"node_id": node, "partition": partition, **plan["estimates"][node],
                           "outcome": execution["tests"][node]["outcome"],
                           "actual_seconds": execution["tests"][node]["actual_seconds"]}
                          for partition in ("selected", "deferred") for node in plan[partition]],
            })
        write_json(completed, evidence)
        return evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--no-tracking", action="store_true")
    args = parser.parse_args()
    os.environ.setdefault("MLFLOW_DISABLE_TELEMETRY", "1")
    os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")
    report = generate(args.output, tracking=not args.no_tracking)
    print(json.dumps({"origin": report["origin"], "fixture_sha256": report["fixture_sha256"],
                      "runs": len(report["runs"]), "exit_statuses": [run["exit_status"] for run in report["runs"]]}))


if __name__ == "__main__":
    main()
