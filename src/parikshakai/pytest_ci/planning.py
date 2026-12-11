"""Immutable candidate snapshots, historical estimates and budgeted plans."""

import csv
import hashlib
import json
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR
from math import isfinite
from pathlib import Path
from statistics import median
from tempfile import NamedTemporaryFile

from ..scheduling import Candidate, CostBudget, CountBudget, order, select

VERSION = 1
STRATEGY = "beta-1-1-per-node"
DURATION_UNIT = 1_000_000
OBSERVED = {"passed", "failed", "error", "skipped", "xfailed", "xpassed"}
RISK_OUTCOMES = {"passed", "failed", "error", "xpassed"}


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def utc_time(value):
    timestamp = datetime.fromisoformat(value)
    if timestamp.utcoffset() != timezone.utc.utcoffset(None):
        raise ValueError("expected a UTC timestamp")
    return timestamp


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=True,
                                     allow_nan=False, separators=(",", ":")).encode()).hexdigest()


def seal(value):
    return {**value, "fingerprint": fingerprint(value)}


def verify(value, kind):
    if not isinstance(value, dict) or value.get("schema_version") != VERSION or value.get("kind") != kind:
        raise ValueError(f"invalid {kind} schema")
    if value.get("fingerprint") != fingerprint({key: item for key, item in value.items() if key != "fingerprint"}):
        raise ValueError(f"invalid {kind} fingerprint")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, value):
    """Publish a complete JSON document exactly once, including on concurrent writes."""
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write((json.dumps(value, indent=2, ensure_ascii=True, allow_nan=False) + "\n").encode())
            stream.flush()
            path.hardlink_to(temp)
        finally:
            temp.unlink()


def make_manifest(repository, revision, node_ids, cutoff):
    return seal({"schema_version": VERSION, "kind": "manifest", "repository": repository, **revision,
                 "created_at": cutoff, "historical_outcome_cutoff": cutoff, "eligible": sorted(node_ids)})


def validate_manifest(manifest):
    verify(manifest, "manifest")
    utc_time(manifest["historical_outcome_cutoff"])
    if manifest["created_at"] != manifest["historical_outcome_cutoff"]:
        raise ValueError("manifest cutoff must equal its creation time")
    nodes = manifest["eligible"]
    if (not isinstance(nodes, list) or not nodes or any(not isinstance(node, str) or not node for node in nodes)
            or nodes != sorted(set(nodes))):
        raise ValueError("manifest must contain distinct, sorted pytest node IDs")


def valid_seconds(value, *, positive=False):
    return type(value) in (int, float) and isfinite(value) and (value > 0 if positive else value >= 0)


def historical_samples(directory, manifest):
    """Use finished earlier records only, deduplicated by execution content."""
    observations = defaultdict(list)
    cutoff = utc_time(manifest["historical_outcome_cutoff"])
    seen = set()
    eligible = set(manifest["eligible"])
    files = list(directory.glob("*/execution.json"))
    if (directory / "execution.json").is_file():
        files.append(directory / "execution.json")
    for path in sorted(files):
        record = read_json(path)
        verify(record, "execution")
        key = record["fingerprint"]
        if key in seen or record["repository"] != manifest["repository"]:
            continue
        finished = utc_time(record["finished_at"])
        if finished >= cutoff or finished < utc_time(record["started_at"]):
            continue
        seen.add(key)
        for node, result in record["tests"].items():
            if node in eligible and result["outcome"] in OBSERVED and valid_seconds(result["actual_seconds"]):
                observations[node].append(result)
    return observations


def _microseconds(value, rounding):
    return int((Decimal(str(value)) * DURATION_UNIT).to_integral_value(rounding=rounding))


def make_plan(manifest, history, *, count=None, seconds=None, mandatory=(), default_seconds=1.0):
    validate_manifest(manifest)
    if (count is None) == (seconds is None):
        raise ValueError("supply exactly one budget")
    if not valid_seconds(default_seconds, positive=True) or (seconds is not None and not valid_seconds(seconds)):
        raise ValueError("duration budget and estimate must be finite seconds")
    mandatory = sorted(set(mandatory))
    ids = {node: index for index, node in enumerate(manifest["eligible"])}
    if set(mandatory) - ids.keys():
        raise ValueError("mandatory node ID is absent from the candidate manifest")
    samples = historical_samples(history, manifest)
    estimates = {}
    candidates = []
    for node, index in ids.items():
        rows = samples[node]
        known = [row for row in rows if row["outcome"] in RISK_OUTCOMES]
        failures = sum(row["failure_observed"] for row in known)
        durations = [row["actual_seconds"] for row in known if row["actual_seconds"] > 0]
        estimate = median(durations) if durations else default_seconds
        risk = (failures + 1) / (len(known) + 2)
        cost = _microseconds(estimate, ROUND_CEILING)
        estimates[node] = {"failure_probability": risk, "historical_observations": len(known),
                           "historical_failures": failures, "estimated_seconds": cost / DURATION_UNIT,
                           "duration_source": "pytest-phase-median" if durations else "configured-default",
                           "duration_samples": len(durations)}
        candidates.append(Candidate(index, node, risk, cost))
    budget = CountBudget(count) if count is not None else CostBudget(_microseconds(seconds, ROUND_FLOOR))
    chosen = select(candidates, budget, mandatory_ids=[ids[node] for node in mandatory],
                    method="probability" if count is not None else "greedy")
    return seal({"schema_version": VERSION, "kind": "plan", "created_at": utc_now(), "manifest": manifest,
                 "probability_strategy": STRATEGY, "selection_method": chosen.method,
                 "budget": {"count": count, "estimated_seconds": seconds}, "mandatory": mandatory,
                 "default_seconds": default_seconds, "estimates": estimates,
                 "selected": [item.test_case_id for item in order(chosen.selected)],
                 "deferred": [item.test_case_id for item in order(chosen.unselected)]})


def validate_plan(plan, repository, revision):
    verify(plan, "plan")
    manifest = plan["manifest"]
    validate_manifest(manifest)
    if manifest["repository"] != repository or any(manifest[key] != value for key, value in revision.items()):
        raise ValueError("stale manifest or repository mismatch")
    selected, deferred = plan["selected"], plan["deferred"]
    if (not isinstance(selected, list) or not isinstance(deferred, list)
            or sorted(selected + deferred) != manifest["eligible"] or not set(plan["mandatory"]) <= set(selected)):
        raise ValueError("plan must partition the manifest and include every mandatory test")
    estimates = plan["estimates"]
    if set(estimates) != set(manifest["eligible"]):
        raise ValueError("plan estimates must cover the manifest")
    costs = [estimates[node]["estimated_seconds"] for node in manifest["eligible"]]
    if any(not valid_seconds(cost, positive=True) for cost in costs):
        raise ValueError("plan contains an invalid estimate")
    budget = plan["budget"]
    count, seconds = budget["count"], budget["estimated_seconds"]
    if (count is None) == (seconds is None):
        raise ValueError("plan must contain exactly one budget")
    if count is not None and (type(count) is not int or len(selected) > count):
        raise ValueError("plan exceeds its count budget")
    if seconds is not None and (not valid_seconds(seconds) or
            sum(_microseconds(estimates[node]["estimated_seconds"], ROUND_CEILING) for node in selected)
            > _microseconds(seconds, ROUND_FLOOR)):
        raise ValueError("plan exceeds its duration budget")


def export_csv(path, plan):
    with path.open("x", encoding="utf-8", newline="") as stream:
        fields = ["schedule_fingerprint", "node_id", "partition", "position", "mandatory",
                  "failure_probability", "historical_observations", "historical_failures",
                  "estimated_seconds", "duration_source", "duration_samples"]
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for partition in ("selected", "deferred"):
            for position, node in enumerate(plan[partition], 1):
                writer.writerow({"schedule_fingerprint": plan["fingerprint"], "node_id": node,
                                 "partition": partition, "position": position, "mandatory": node in plan["mandatory"],
                                 **plan["estimates"][node]})
