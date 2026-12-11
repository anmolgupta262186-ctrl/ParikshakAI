"""Trusted local pytest subprocesses, phase orchestration and result ingestion."""

import hashlib
import json
import os
import re
import signal
import stat
import subprocess
from collections import defaultdict
from pathlib import Path
from time import perf_counter

from .planning import (VERSION, make_manifest, read_json, seal, utc_now, valid_seconds, validate_manifest,
                       validate_plan, verify, write_json)

MODULE_ROOT = Path(__file__).resolve().parents[2]
PLUGIN = "parikshakai.pytest_ci.plugin"
MODES = ("prioritized-full", "fast-feedback")
PLAN_ERRORS = (OSError, ValueError, TypeError, KeyError, OverflowError)


def git(root, *args):
    try:
        return subprocess.check_output(["git", "-C", str(root), *args], stderr=subprocess.PIPE, timeout=30)
    except (subprocess.SubprocessError, OSError) as error:
        raise ValueError("could not inspect the local Git checkout") from error


class Checkout:
    def __init__(self, root, repository, python):
        self.root = root.resolve(strict=True)
        if not self.root.is_dir() or Path(os.fsdecode(git(self.root, "rev-parse", "--show-toplevel")).rstrip("\n")) != self.root:
            raise ValueError("repository path must be the root of a Git checkout")
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*(/[a-zA-Z0-9][a-zA-Z0-9_.-]*)?", repository):
            raise ValueError("repository identity must be a name or owner/name")
        self.repository = repository
        # Preserve the venv launcher instead of resolving its interpreter symlink.
        self.python = python.absolute()
        if not self.python.is_file() or not os.access(self.python, os.X_OK):
            raise ValueError("Python interpreter must be an executable file")

    def revision(self):
        commit = git(self.root, "rev-parse", "--verify", "HEAD").decode().strip()
        names = git(self.root, "ls-files", "-z", "--cached", "--others", "--exclude-standard").split(b"\0")
        contents = hashlib.sha256()
        for name in sorted(set(names) - {b""}):
            path = self.root / os.fsdecode(name)
            contents.update(name + b"\0")
            mode = 0
            try:
                mode = path.lstat().st_mode
                if stat.S_ISLNK(mode):
                    digest = b"link:" + os.fsencode(os.readlink(path))
                elif stat.S_ISREG(mode):
                    with path.open("rb") as stream:
                        digest = hashlib.file_digest(stream, "sha256").digest()
                else:
                    digest = b"non-file"
            except FileNotFoundError:
                digest = b"missing"
            contents.update(str(mode & 0o111).encode())
            contents.update(hashlib.sha256(digest).digest())
        return {"commit_sha": commit, "working_tree_sha256": contents.hexdigest()}


def read_events(path):
    if not path.is_file():
        return []
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.endswith("\n")]


def phase(checkout, directory, name, timeout, *, collect=False, eligible=None, order=None, run_start=None):
    events = directory / f"{name}.events.jsonl"
    request = directory / f"{name}.request.json"
    start = perf_counter()
    write_json(request, {"events": str(events.absolute()), "eligible": eligible, "order": order,
                         "clock_origin": start})
    environment = os.environ.copy()
    for key in ("PYTEST_ADDOPTS", "PYTEST_PLUGINS"):
        environment.pop(key, None)
    pythonpath = [str(MODULE_ROOT), str(checkout.root)]
    if environment.get("PYTHONPATH"):
        pythonpath.append(environment["PYTHONPATH"])
    environment.update(PYTHONPATH=os.pathsep.join(pythonpath), PARIKSHAK_PYTEST_REQUEST=str(request.absolute()))
    command = [str(checkout.python), "-m", "pytest", "-p", PLUGIN, "-o", "addopts=",
               "--rootdir", str(checkout.root), "--maxfail=0", "-q"]
    if collect:
        command.append("--collect-only")
    interrupted = False
    with (directory / f"{name}.log").open("xb") as log:
        try:
            with subprocess.Popen(command, cwd=checkout.root, env=environment, stdout=log,
                                  stderr=subprocess.STDOUT, start_new_session=True) as process:
                try:
                    status = process.wait(timeout=timeout)
                except (subprocess.TimeoutExpired, KeyboardInterrupt) as error:
                    interrupted = isinstance(error, KeyboardInterrupt)
                    status = 2 if interrupted else 124
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    process.wait()
        except OSError as error:
            log.write(f"Could not launch pytest: {type(error).__name__}\n".encode())
            status = 125
    return {"name": name, "exit_status": status, "wall_seconds": perf_counter() - start,
            "run_offset_seconds": start - run_start if run_start is not None else 0.0,
            "ended_at": utc_now(), "operator_interrupted": interrupted}


def discover(checkout, directory, timeout):
    before = checkout.revision()
    process = phase(checkout, directory, "discovery", timeout, collect=True)
    write_json(directory / "discovery.json", process)
    events = read_events(directory / "discovery.events.jsonl")
    collection = next((item for item in events if item["event"] == "collection"), {})
    if process["operator_interrupted"]:
        raise KeyboardInterrupt
    if process["exit_status"] or collection.get("errors") != 0 or not collection.get("root_matches"):
        raise ValueError(f"pytest collection unavailable (exit {process['exit_status']})")
    if before != checkout.revision():
        raise ValueError("checkout changed during pytest discovery")
    manifest = make_manifest(checkout.repository, before, collection["node_ids"], utc_now())
    validate_manifest(manifest)
    write_json(directory / "manifest.json", manifest)
    return manifest


def outcome(reports):
    if not reports or any(not valid_seconds(item["seconds"]) for item in reports):
        return "interrupted"
    if any(item["outcome"] not in {"passed", "failed", "skipped"} for item in reports):
        return "interrupted"
    if len({item["phase"] for item in reports}) != len(reports):
        return "interrupted"
    phases = {item["phase"]: item for item in reports}
    if not {"setup", "teardown"} <= phases.keys():
        return "interrupted"
    if any(phases[name]["outcome"] == "failed" for name in ("setup", "teardown")):
        return "error"
    case = phases.get("call", phases["setup"])
    if case["outcome"] == "failed":
        return "failed"
    if case["outcome"] == "skipped":
        return "xfailed" if case["xfail"] else "skipped"
    if "call" not in phases:
        return "interrupted"
    return "xpassed" if case["xfail"] else "passed"


def phase_results(events):
    results = defaultdict(list)
    active = {}
    order = []
    protocols = []
    first_failure = None
    for item in events:
        event = item["event"]
        node = item.get("node_id")
        when = item["at_seconds"]
        if event == "start":
            if node in active:
                _, attempts = active[node]
                results[node].append(("interrupted", attempts))
            active[node] = (when, [[]])
            order.append(node)
        elif event == "report":
            if node not in active:
                active[node] = (when, [[]])
                order.append(node)
            _, attempts = active[node]
            current = attempts[-1]
            if item["phase"] == "setup" and any(report["outcome"] == "rerun" for report in current):
                current = []
                attempts.append(current)
            current.append(item)
            if first_failure is None and item["outcome"] in {"failed", "rerun"}:
                first_failure = when
        elif event == "finish" and node in active:
            started, attempts = active.pop(node)
            results[node].append((outcome(attempts[-1]), attempts))
            protocols.append(when - started)
    for node, (_, attempts) in active.items():
        results[node].append(("interrupted", attempts))
    return results, order, sum(protocols), first_failure


def analyze_phase(directory, process):
    events = read_events(directory / f"{process['name']}.events.jsonl")
    results, order, protocol_seconds, first_failure = phase_results(events)
    collection = next((item for item in events if item["event"] == "collection"), {})
    finish = next((item for item in events if item["event"] == "session_finish"), {})
    return results, {**process, "collected": collection.get("node_ids", []),
                     "collection_errors": [item["node_id"] for item in events if item["event"] == "collection_error"],
                     "collection_complete": collection.get("errors") == 0 and collection.get("root_matches", False),
                     "stale": any(item["event"] == "stale" for item in events),
                     "execution_order": order, "protocol_seconds": protocol_seconds,
                     "outside_finished_protocol_seconds": max(0.0, process["wall_seconds"] - protocol_seconds),
                     "reporting_seconds": finish.get("reporting_seconds"),
                     "first_failure_seconds": first_failure}


def final_status(phase_statuses, coverage_complete, failures):
    for status in phase_statuses:
        if status not in (0, 1):
            return status if status in (2, 3, 4, 5, 124, 125) else 125
    return int(not coverage_complete or failures or 1 in phase_statuses)


def ingest(directory, *, publish=True):
    request = read_json(directory / "run.json")
    verify(request, "run")
    summary = read_json(directory / "phases.json")
    records = defaultdict(list)
    phases = []
    required = set()
    manifest = set(request["eligible"])
    comprehensive_completed = set()
    for process in summary["phases"]:
        results, analyzed = analyze_phase(directory, process)
        phases.append(analyzed)
        if analyzed["collection_complete"] and not analyzed["stale"]:
            required.update(analyzed["collected"])
        if process["name"] == "comprehensive":
            comprehensive_completed = {node for node, runs in results.items()
                                       if any(status != "interrupted" for status, _ in runs)}
        for node, runs in results.items():
            records[node].extend(runs)
    tests = {}
    for node in sorted(required | manifest | records.keys()):
        runs = records.get(node, [])
        reports = [report for _, attempts in runs for attempt in attempts for report in attempt]
        durations = [report["seconds"] for report in reports if valid_seconds(report["seconds"])]
        completed = [status for status, _ in runs if status != "interrupted"]
        tests[node] = {"outcome": completed[-1] if completed else ("interrupted" if runs else "missing"),
                       "failure_observed": any(report["outcome"] in {"failed", "rerun"} for report in reports),
                       "actual_seconds": sum(durations) if durations else None,
                       "attempts": [{"outcome": ("rerun" if any(r["outcome"] == "rerun" for r in attempt)
                                                 else outcome(attempt)), "reports": attempt}
                                    for _, attempts in runs for attempt in attempts]}
    completed = {node for node, result in tests.items() if result["outcome"] not in {"missing", "interrupted"}}
    fallback = next((item for item in phases if item["name"] == "comprehensive"), None)
    if fallback is not None:
        # Comprehensive fallback re-establishes the actual required cohort.
        required = set(fallback["collected"]) if fallback["collection_complete"] else set()
        completed_required = comprehensive_completed
    else:
        completed_required = completed
    coverage_complete = bool(required) and required <= completed_required
    statuses = [item["exit_status"] for item in phases if not (item["stale"] and item["exit_status"] == 6)]
    discovery = directory / "discovery.json"
    if discovery.is_file():
        statuses.insert(0, read_json(discovery)["exit_status"])
    exit_status = final_status(statuses, coverage_complete, any(
        result["outcome"] in {"error", "failed"} for result in tests.values()))
    actual_estimated_cohort = completed & request["estimated_seconds"].keys()
    elapsed = 0.0
    first_failure = None
    for item in phases:
        if first_failure is None and item["first_failure_seconds"] is not None:
            first_failure = item.get("run_offset_seconds", elapsed) + item["first_failure_seconds"]
        elapsed += item["wall_seconds"]
    record = seal({"schema_version": VERSION, "kind": "execution", "repository": request["repository"],
                   "commit_sha": request["commit_sha"], "working_tree_sha256": request["working_tree_sha256"],
                   "run_fingerprint": request["fingerprint"], "schedule_fingerprint": request["schedule_fingerprint"],
                   "started_at": request["started_at"], "finished_at": summary["finished_at"], "mode": request["mode"],
                   "fallback_reason": summary["fallback_reason"], "phases": phases, "exit_status": exit_status,
                   "eligible_count": len(manifest), "selected_count": request["selected_count"],
                   "deferred_count": request["deferred_count"], "started_count": len(records),
                   "manifest_completed_count": len(manifest & completed), "required_count": len(required),
                   "required_completed_count": len(required & completed_required),
                   "manifest_coverage": len(manifest & completed) / len(manifest) if manifest else None,
                   "missing": sorted(node for node in manifest | required if tests[node]["outcome"] == "missing"),
                   "interrupted": sorted(node for node, runs in records.items()
                                         if any(status == "interrupted" for status, _ in runs)),
                   "execution_order": [node for item in phases for node in item["execution_order"]],
                   "wall_seconds": summary.get("wall_seconds", elapsed), "pytest_wall_seconds": elapsed,
                   "first_failure_seconds": first_failure,
                   "matched_estimated_seconds": sum(request["estimated_seconds"][node] for node in actual_estimated_cohort),
                   "matched_actual_seconds": sum(tests[node]["actual_seconds"] for node in actual_estimated_cohort),
                   "tests": tests})
    if publish:
        write_json(directory / "execution.json", record)
    return record


def execute(checkout, directory, timeout, mode, *, plan=None, manifest=None, fallback_reason=None, publish=True):
    if mode not in MODES:
        raise ValueError("invalid execution mode")
    revision = checkout.revision()
    if plan is not None:
        try:
            verify(plan, "plan")
            validate_manifest(plan["manifest"])
            if plan["manifest"]["repository"] == checkout.repository:
                manifest = plan["manifest"]
            validate_plan(plan, checkout.repository, revision)
        except PLAN_ERRORS:
            fallback_reason = "invalid or stale plan"
            plan = None
        else:
            manifest = plan["manifest"]
    if manifest is not None:
        validate_manifest(manifest)
    request = seal({"schema_version": VERSION, "kind": "run", "repository": checkout.repository,
                    **revision, "started_at": utc_now(), "mode": mode,
                    "eligible": manifest["eligible"] if manifest else [],
                    "manifest_fingerprint": manifest["fingerprint"] if manifest else None,
                    "schedule_fingerprint": plan["fingerprint"] if plan else None,
                    "planning_fallback_reason": fallback_reason,
                    "selected_count": len(plan["selected"]) if plan else None,
                    "deferred_count": len(plan["deferred"]) if plan else None,
                    "estimated_seconds": {node: row["estimated_seconds"] for node, row in plan["estimates"].items()}
                    if plan else {}})
    write_json(directory / "run.json", request)
    run_start = perf_counter()
    phases = []
    if plan:
        selected, deferred = plan["selected"], plan["deferred"]
        batches = [("prioritized", selected + deferred)]
        if mode == "fast-feedback":
            batches = [(name, nodes) for name, nodes in (("selected", selected), ("deferred", deferred)) if nodes]
        for name, nodes in batches:
            if checkout.revision() != revision:
                fallback_reason = "checkout changed before execution phase"
                break
            process = phase(checkout, directory, name, timeout, eligible=manifest["eligible"],
                            order=nodes, run_start=run_start)
            phases.append(process)
            if process["operator_interrupted"]:
                break
            results, analyzed = analyze_phase(directory, process)
            if analyzed["stale"]:
                fallback_reason = "candidate collection changed"
                break
            if (process["exit_status"] not in (0, 1) or set(results) != set(nodes)
                    or any(runs[-1][0] == "interrupted" for runs in results.values())):
                fallback_reason = "planned execution did not complete"
                break
    if plan is None or fallback_reason:
        fallback_reason = fallback_reason or "plan unavailable"
        write_json(directory / "fallback.json", seal({"schema_version": VERSION, "kind": "fallback",
                   "created_at": utc_now(), "reason": fallback_reason, "run_fingerprint": request["fingerprint"],
                   "strategy": "execute-all-collected-candidates"}))
        phases.append(phase(checkout, directory, "comprehensive", timeout, run_start=run_start))
    write_json(directory / "phases.json", {"phases": phases, "fallback_reason": fallback_reason,
                                          "wall_seconds": perf_counter() - run_start,
                                          "finished_at": utc_now()})
    return ingest(directory, publish=publish)
