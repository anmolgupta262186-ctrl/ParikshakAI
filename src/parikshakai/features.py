"""Versioned, strictly pre-cycle features; numerical libraries are unnecessary here."""

import csv
import hashlib
import json
import sqlite3
from collections import deque
from contextlib import closing
from dataclasses import dataclass, field
from itertools import groupby
from pathlib import Path

VERSION = "m2-history-v1"
FEATURES = (
    "historical_execution_count", "historical_failure_count", "historical_failure_rate",
    "smoothed_failure_rate", "rolling_failure_rate_3", "rolling_failure_rate_5",
    "rolling_failure_rate_10", "previous_outcome", "consecutive_passes",
    "consecutive_failures", "cycles_since_last_failure", "cycles_since_last_execution",
    "cold_start",
)
KEYS = ("execution_id", "test_case_id", "cycle_id")


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write_json(path: Path, value: dict) -> None:
    path.write_text(json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n")


def write_csv(path: Path, rows: list[dict], fields=None) -> None:
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields or list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


@dataclass
class History:
    runs: int = 0
    failures: int = 0
    outcomes: deque = field(default_factory=lambda: deque(maxlen=10))
    passes: int = 0
    fails: int = 0
    failure_cycle: int | None = None
    execution_cycle: int | None = None

    def features(self, cycle: int) -> dict:
        recent = list(self.outcomes)
        values = [self.runs, self.failures, self.failures / self.runs if self.runs else None,
                  (self.failures + 1) / (self.runs + 2)]
        values += [sum(recent[-k:]) / len(recent[-k:]) if recent else None for k in (3, 5, 10)]
        values += [recent[-1] if recent else None, self.passes, self.fails,
                   cycle - self.failure_cycle if self.failure_cycle is not None else None,
                   cycle - self.execution_cycle if self.execution_cycle is not None else None,
                   int(not self.runs)]
        return dict(zip(FEATURES, values))

    def update(self, row: dict) -> None:
        failed = row["failed"]
        self.runs += 1
        self.failures += failed
        self.outcomes.append(failed)
        self.passes = 0 if failed else self.passes + 1
        self.fails = self.fails + 1 if failed else 0
        self.execution_cycle = row["cycle_id"]
        if failed:
            self.failure_cycle = row["cycle_id"]


class CycleHistory:
    """Shared feature state for batch extraction and pre-execution scoring."""

    def __init__(self):
        self.state: dict[str, History] = {}

    def project(self, candidates):
        return [{**{key: row[key] for key in KEYS},
                 **self.state.get(row["test_case_id"], History()).features(row["cycle_id"])}
                for row in candidates]

    def complete(self, executions):
        for row in executions:
            case = row["test_case_id"]
            if case not in self.state:
                self.state[case] = History()
            self.state[case].update(row)


def build_features(executions: list[dict]) -> list[dict]:
    """Eligible rows only. Within earlier cycles, execution ID breaks ties."""
    history = CycleHistory()
    result = []
    for _, grouped in groupby(sorted(executions, key=lambda r: (r["cycle_id"], r["execution_id"])),
                              key=lambda r: r["cycle_id"]):
        batch = list(grouped)
        result.extend({**{key: row[key] for key in (*KEYS, "split", "failed")}, **features}
                      for features, row in zip(history.project(batch), batch, strict=True))
        history.complete(batch)
    return result


def split_statistics(rows: list[dict]) -> dict:
    result = {}
    previous_end = -1
    for split in ("train", "validation", "holdout"):
        part = [row for row in rows if row["split"] == split]
        if not part:
            raise ValueError(f"empty {split} split")
        cycles = sorted({r["cycle_id"] for r in part})
        if cycles[0] <= previous_end:
            raise ValueError("splits must be disjoint and chronological")
        previous_end = cycles[-1]
        result[split] = {
            "records": len(part), "cycles": len(cycles), "first_cycle": cycles[0],
            "last_cycle": cycles[-1], "failures": sum(r["failed"] for r in part),
            "failure_prevalence": sum(r["failed"] for r in part) / len(part),
            "cold_start_records": sum(r["cold_start"] for r in part),
        }
    return result


def load_snapshot(path: Path, expected_source=None) -> tuple[list[dict], dict]:
    with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("snapshot integrity check failed")
        quality = json.loads(db.execute("SELECT report FROM quality").fetchone()[0])
        if expected_source and (quality["source"]["sha256"] != expected_source.sha256
                                or quality["source"]["key"] != expected_source.key):
            raise ValueError("snapshot source does not match manifest")
        executions = [dict(r) for r in db.execute("""
            SELECT execution_id, test_case_id, cycle_id, failed, split
            FROM executions JOIN cycles USING (cycle_id)
            WHERE split IS NOT NULL ORDER BY cycle_id, execution_id
        """)]
        rows = build_features(executions)
        # Keep the original M1 projection as an independent count/rate cross-check.
        prior = {r["execution_id"]: r for r in db.execute("SELECT * FROM model_features")}
        for row in rows:
            old = prior[row["execution_id"]]
            if (row[FEATURES[0]], row[FEATURES[1]], row[FEATURES[2]]) != (
                old["prior_observed_runs"], old["prior_observed_failures"], old["prior_failure_rate"]
            ):
                raise ValueError("M1/M2 feature count mismatch")
    manifest = {"feature_version": VERSION, "ordered_features": list(FEATURES),
                "dataset": quality["source"]["key"], "source": quality["source"],
                "snapshot_sha256": digest(path), "splits": split_statistics(rows),
                "identity_audit": quality["history_audit"],
                "duration_audit": quality["source_duration"]}
    return rows, manifest


def export_features(path: Path, output: Path, expected_source=None) -> tuple[list[dict], dict]:
    rows, manifest = load_snapshot(path, expected_source)
    output.mkdir(parents=True, exist_ok=True)
    write_csv(output / "features.csv", rows)
    manifest["features_sha256"] = digest(output / "features.csv")
    write_json(output / "feature_manifest.json", manifest)
    return rows, manifest


def read_feature_export(path: Path, directory: Path, expected_source=None) -> tuple[list[dict], dict]:
    rows, manifest = load_snapshot(path, expected_source)
    manifest["features_sha256"] = digest(directory / "features.csv")
    if manifest != json.loads((directory / "feature_manifest.json").read_text()):
        raise ValueError("feature export does not match the snapshot or recorded fingerprint")
    return rows, manifest
