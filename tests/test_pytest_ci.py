from pathlib import Path
import shutil
import sys
from datetime import datetime, timedelta

import pytest

from parikshakai.demo import fixture_checkout, generate
from parikshakai.pytest_ci.__main__ import main
from parikshakai.pytest_ci.planning import (export_csv, make_manifest, make_plan, read_json, seal, utc_now,
                                            validate_plan, write_json)
from parikshakai.pytest_ci.runner import Checkout, discover, execute, final_status, ingest, phase_results


def directory(tmp_path, name):
    path = tmp_path / name
    path.mkdir()
    return path


def checkout(tmp_path, source=None):
    repo = directory(tmp_path, "repo")
    target = fixture_checkout(repo)
    if source is not None:
        (repo / "test_demo.py").write_text(source, encoding="utf-8")
    return target


def test_discovery_history_and_prioritized_comprehensive_execution(tmp_path):
    target = checkout(tmp_path)
    cold = directory(tmp_path, "cold")
    manifest = discover(target, cold, 15)
    failure = "test_demo.py::test_z_controlled_failure"
    smoke = "test_demo.py::test_a_smoke"
    skipped = "test_demo.py::test_c_skip"
    assert len(manifest["eligible"]) == 5
    assert "test_demo.py::test_b_positive[first]" in manifest["eligible"]
    plan = make_plan(manifest, tmp_path, count=2, mandatory=[smoke])
    assert smoke in plan["selected"] and failure in plan["deferred"]
    assert {row["failure_probability"] for row in plan["estimates"].values()} == {0.5}
    assert {row["duration_source"] for row in plan["estimates"].values()} == {"configured-default"}
    write_json(cold / "plan.json", plan)
    export_csv(cold / "plan.csv", plan)
    assert plan["fingerprint"] in (cold / "plan.csv").read_text()
    before = (cold / "plan.json").read_bytes()
    run = execute(target, cold, 15, "fast-feedback", plan=plan, publish=False)
    assert run["exit_status"] == 1
    assert run["manifest_coverage"] == 1
    assert run["phases"][0]["execution_order"] == plan["selected"]
    assert run["phases"][1]["execution_order"] == plan["deferred"]
    assert run["tests"][failure]["outcome"] == "failed"
    assert run["tests"][failure]["actual_seconds"] >= 0.04
    assert run["tests"][skipped]["outcome"] == "skipped"
    assert not (cold / "execution.json").exists()
    assert ingest(cold) == run
    assert (cold / "plan.json").read_bytes() == before
    assert make_plan(manifest, tmp_path, count=2, mandatory=[smoke])["estimates"] == plan["estimates"]
    assert run["schedule_fingerprint"] == plan["fingerprint"]

    informed = directory(tmp_path, "informed")
    next_manifest = discover(target, informed, 15)
    budget = sum(run["tests"][node]["actual_seconds"] for node in (smoke, failure)) + 0.001
    next_plan = make_plan(next_manifest, tmp_path, seconds=budget, mandatory=[smoke])
    assert failure in next_plan["selected"]
    assert next_plan["estimates"][failure]["failure_probability"] == pytest.approx(2 / 3)
    assert next_plan["estimates"][failure]["duration_source"] == "pytest-phase-median"
    assert next_plan["estimates"][skipped]["duration_source"] == "configured-default"
    assert next_plan["estimates"][failure]["estimated_seconds"] >= run["tests"][failure]["actual_seconds"]
    assert sum(next_plan["estimates"][node]["estimated_seconds"] for node in next_plan["selected"]) <= budget
    again = execute(target, informed, 15, "prioritized-full", plan=next_plan)
    assert again["exit_status"] == 1
    assert again["phases"][0]["execution_order"] == next_plan["selected"] + next_plan["deferred"]


def test_cutoff_duplicate_and_renamed_nodes(tmp_path):
    old = "test_old.py::test_same"
    rename = "test_new.py::test_same"
    removed = "test_old.py::test_removed"
    retained = "test_other.py::test_unchanged"
    revision = {"commit_sha": "a" * 40, "working_tree_sha256": "b" * 64}
    now = datetime.fromisoformat(utc_now())
    record = {"schema_version": 1, "kind": "execution", "repository": "target",
              "started_at": (now - timedelta(seconds=4)).isoformat(),
              "finished_at": (now - timedelta(seconds=2)).isoformat(),
              "tests": {node: {"outcome": "passed", "actual_seconds": 0.5, "failure_observed": False}
                        for node in (old, removed, retained)}}
    write_json(directory(tmp_path, "one") / "execution.json", seal(record))
    shutil.copyfile(tmp_path / "one/execution.json", directory(tmp_path, "duplicate") / "execution.json")
    write_json(directory(tmp_path, "other-repo") / "execution.json", seal({**record, "repository": "another"}))
    write_json(directory(tmp_path, "at-cutoff") / "execution.json", seal({**record, "finished_at": now.isoformat()}))
    manifest = make_manifest("target", revision, [rename, retained], now.isoformat())
    plan = make_plan(manifest, tmp_path, count=0)
    assert plan["estimates"][rename]["historical_observations"] == 0
    assert plan["estimates"][retained]["historical_observations"] == 1
    assert plan["estimates"][retained]["estimated_seconds"] == 0.5
    assert old not in plan["estimates"] and removed not in plan["estimates"]
    with pytest.raises(ValueError, match="mandatory"):
        make_plan(manifest, tmp_path, count=0, mandatory=[retained])
    with pytest.raises(ValueError, match="absent"):
        make_plan(manifest, tmp_path, count=1, mandatory=[removed])


def test_stale_plan_falls_back_to_fresh_complete_validation(tmp_path):
    target = checkout(tmp_path, "def test_old(): pass\n")
    stale = directory(tmp_path, "stale")
    plan = make_plan(discover(target, stale, 15), tmp_path, count=1)
    (target.root / "test_demo.py").write_text("def test_renamed(): pass\n", encoding="utf-8")
    run = execute(target, stale, 15, "fast-feedback", plan=plan, manifest=plan["manifest"])
    assert run["fallback_reason"] == "invalid or stale plan"
    assert run["phases"][0]["name"] == "comprehensive"
    assert run["phases"][0]["execution_order"] == ["test_demo.py::test_renamed"]
    assert run["required_completed_count"] == 1
    assert run["missing"] == ["test_demo.py::test_old"]
    assert run["exit_status"] == 0


def test_collection_can_change_without_source_change(tmp_path, monkeypatch):
    target = checkout(tmp_path, """import os

def test_a(): pass

if os.getenv("EXTRA_PYTEST_FIXTURE"):
    def test_b(): pass
""")
    output = directory(tmp_path, "stale")
    plan = make_plan(discover(target, output, 15), tmp_path, count=1)
    monkeypatch.setenv("EXTRA_PYTEST_FIXTURE", "1")
    run = execute(target, output, 15, "prioritized-full", plan=plan)
    assert run["fallback_reason"] == "candidate collection changed"
    assert run["phases"][0]["exit_status"] == 6
    assert run["required_completed_count"] == 2 and run["exit_status"] == 0
    # An abnormal process exit after the stale event still fails the CI job.
    import json
    phases = read_json(output / "phases.json")
    phases["phases"][0]["exit_status"] = 124
    (output / "phases.json").write_text(json.dumps(phases))
    assert ingest(output, publish=False)["exit_status"] == 124


def test_discovery_failure_survives_successful_fallback(tmp_path):
    target = checkout(tmp_path, """from pathlib import Path

if not Path(".collected").exists():
    Path(".collected").touch()
    raise RuntimeError("first collection failed")

def test_recovers(): pass
""")
    output = tmp_path / "fallback"
    code = main(["--repo", str(target.root), "--repository", target.repository, "run",
                 "--output", str(output), "--history", str(tmp_path), "--mode", "prioritized-full", "--count", "1"])
    result = read_json(output / "execution.json")
    assert result["required_completed_count"] == 1
    assert result["phases"][0]["exit_status"] == 0
    assert code == result["exit_status"] == 2


def test_timeout_records_interrupted_and_missing_candidates(tmp_path):
    target = checkout(tmp_path, """import time

def test_a_stalls(): time.sleep(15)

def test_b_never_runs(): pass
""")
    output = directory(tmp_path, "stall")
    plan = make_plan(discover(target, output, 15), tmp_path, count=1)
    run = execute(target, output, 1, "fast-feedback", plan=plan)
    assert run["exit_status"] == 124 and run["manifest_coverage"] == 0
    assert run["started_count"] == 1
    assert run["interrupted"] == ["test_demo.py::test_a_stalls"]
    assert run["missing"] == ["test_demo.py::test_b_never_runs"]
    assert run["tests"]["test_demo.py::test_a_stalls"]["outcome"] == "interrupted"
    assert [item["name"] for item in run["phases"]] == ["selected", "comprehensive"]


def test_collection_failure_and_usage_status(tmp_path):
    target = checkout(tmp_path, "def invalid python")
    output = tmp_path / "collection-error"
    code = main(["--repo", str(target.root), "--repository", target.repository, "run",
                 "--output", str(output), "--history", str(tmp_path), "--mode", "fast-feedback", "--count", "1"])
    result = read_json(output / "execution.json")
    assert code == result["exit_status"] == 2
    assert result["phases"][0]["collection_errors"] == ["test_demo.py"]
    assert result["fallback_reason"].startswith("discovery failed")
    assert final_status([17], True, False) == 125
    assert final_status([0], False, False) == 1


def test_setup_failure_bypasses_early_stop_and_propagates(tmp_path, monkeypatch):
    target = checkout(tmp_path, """import pytest

@pytest.fixture
def broken():
    raise RuntimeError("controlled setup error")

def test_a_setup_error(broken): pass

def test_b_passes(): pass
""")
    monkeypatch.setenv("PYTEST_ADDOPTS", "--exitfirst")
    (target.root / "pytest.ini").write_text("[pytest]\naddopts = --exitfirst\n", encoding="utf-8")
    output = directory(tmp_path, "result")
    plan = make_plan(discover(target, output, 15), tmp_path, count=1)
    run = execute(target, output, 15, "fast-feedback", plan=plan)
    assert run["exit_status"] == 1
    assert run["tests"]["test_demo.py::test_a_setup_error"]["outcome"] == "error"
    assert run["tests"]["test_demo.py::test_b_passes"]["outcome"] == "passed"


def test_retry_and_duplicate_report_ingestion():
    node = "test_fixture.py::test_retry"
    def event(kind, at, **fields):
        return {"event": kind, "at_seconds": at, "node_id": node, **fields}

    def report(phase, status, at):
        return event("report", at, phase=phase, outcome=status, xfail=False, seconds=0.1)

    events = [event("start", 0), report("setup", "passed", 1), report("call", "rerun", 2),
              report("setup", "passed", 3), report("call", "passed", 4), report("teardown", "passed", 5),
              event("finish", 6)]
    result, order, duration, first_failure = phase_results(events)
    status, attempts = result[node][0]
    assert status == "passed" and len(attempts) == 2
    assert order == [node] and duration == 6 and first_failure == 2
    events.insert(-1, events[-2])
    assert phase_results(events)[0][node][0][0] == "interrupted"


def test_invalid_paths_fingerprints_and_shell_metacharacters(tmp_path):
    target = checkout(tmp_path)
    with pytest.raises(ValueError, match="Git checkout"):
        Checkout(directory(tmp_path, "invalid"), "target", Path(sys.executable))
    with pytest.raises(ValueError, match="identity"):
        Checkout(target.root, "target; touch injected", Path(sys.executable))
    special = target.root / "test_demo.py"
    special.write_text('import pytest\n@pytest.mark.parametrize("name", [0], ids=["x; touch injected"])\n'
                       'def test_a(name): assert name == 0\n', encoding="utf-8")
    output = directory(tmp_path, "special")
    plan = make_plan(discover(target, output, 15), tmp_path, count=1)
    assert "x; touch injected" in plan["selected"][0]
    run = execute(target, output, 15, "prioritized-full", plan=plan)
    assert run["exit_status"] == 0 and not (target.root / "injected").exists()
    plan["selected"].clear()
    with pytest.raises(ValueError, match="fingerprint"):
        validate_plan(plan, target.repository, target.revision())
    corrupt = directory(tmp_path, "corrupt")
    assert execute(target, corrupt, 15, "fast-feedback", plan=plan)["exit_status"] == 0


def test_offline_demo_fixture_reproducibility(tmp_path):
    first = generate(tmp_path / "first", tracking=False)
    second = generate(tmp_path / "second", tracking=False)
    assert first["origin"] == second["origin"] == "generated-fixture"
    assert first["seed"] == second["seed"] == 42
    assert first["fixture_sha256"] == second["fixture_sha256"]
    assert generate(tmp_path / "first", tracking=False) == first
    for a, b in zip(first["runs"], second["runs"], strict=True):
        assert a["exit_status"] == b["exit_status"] == 1
        assert a["completed"] == b["completed"] == 5
        assert [(row["node_id"], row["partition"], row["outcome"]) for row in a["tests"]] == [
            (row["node_id"], row["partition"], row["outcome"]) for row in b["tests"]
        ]
        assert a["first_failure_seconds"] > 0
        assert a["actual_seconds"] > 0
