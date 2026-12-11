"""Verified CSV to a standalone SQLite snapshot, with a quality report."""

import csv
import json
import sqlite3
from collections import Counter
from contextlib import closing
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import BinaryIO

from .abb_csv import REQUIRED, csv_fields, parse_execution, positive_id
from .audit import summarize
from .sources import Config, Dataset, SplitPolicy, verify
from .storage import FEATURES, SCHEMA


def _quarantine(db: sqlite3.Connection, line: int, cycle: int | None, reasons: list[str]) -> None:
    db.execute("INSERT INTO quarantine VALUES (?, ?, ?)", (line, cycle, json.dumps(reasons)))


def _load_rows(db: sqlite3.Connection, stream: BinaryIO) -> tuple[int, dict[str, int]]:
    try:
        header = csv_fields(stream.readline(), "utf-8-sig")
    except (csv.Error, UnicodeError) as error:
        raise ValueError("unreadable CSV header") from error
    if len(header) != len(REQUIRED) or set(header) != set(REQUIRED):
        raise ValueError(f"unexpected CSV header: {header!r}")

    missing = dict.fromkeys(REQUIRED, 0)
    conflicts: set[int] = set()
    line_count = 1
    for line_count, raw in enumerate(stream, start=2):
        try:
            row = csv_fields(raw)
        except (csv.Error, UnicodeError):
            _quarantine(db, line_count, None, ["malformed_csv"])
            continue
        if len(row) != len(header):
            _quarantine(db, line_count, None, ["wrong_field_count"])
            continue

        fields = dict(zip(header, (value.strip() for value in row)))
        execution, blanks, reasons = parse_execution(fields)
        for name in blanks:
            missing[name] += 1
        if execution is None:
            try:
                cycle = positive_id(fields["Cycle"])
            except ValueError:
                cycle = None
            _quarantine(db, line_count, cycle, reasons)
            continue

        if execution.execution_id in conflicts:
            _quarantine(db, line_count, execution.cycle_id, ["conflicting_execution_id"])
            continue
        prior = db.execute(
            "SELECT * FROM executions WHERE execution_id = ?", (execution.execution_id,)
        ).fetchone()
        if prior is None:
            db.execute("INSERT INTO executions VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                       (*execution, line_count))
        elif prior[:-1] == execution:
            _quarantine(db, line_count, execution.cycle_id, ["duplicate_execution"])
        else:
            conflicts.add(execution.execution_id)
            db.execute("DELETE FROM executions WHERE execution_id = ?", (execution.execution_id,))
            _quarantine(db, prior[-1], prior[2], ["conflicting_execution_id"])
            _quarantine(db, line_count, execution.cycle_id, ["conflicting_execution_id"])

    return line_count - 1, missing


def _split_cycles(db: sqlite3.Connection, policy: SplitPolicy) -> dict:
    incomplete = [
        cycle for (cycle,) in db.execute(
            "SELECT DISTINCT cycle_id FROM quarantine ORDER BY cycle_id"
        )
    ]
    cycles = [
        cycle for (cycle,) in db.execute("""
            SELECT cycle_id FROM executions
            UNION SELECT cycle_id FROM quarantine WHERE cycle_id IS NOT NULL
            ORDER BY cycle_id
        """)
    ]
    excluded = set(incomplete)
    complete = [] if None in excluded else [cycle for cycle in cycles if cycle not in excluded]
    assignments = policy.assign(complete)
    db.executemany("INSERT INTO cycles VALUES (?, ?)",
                   ((cycle, assignments.get(cycle)) for cycle in cycles))
    partitions = {}
    for name, first, last, cycle_count, records, failures in db.execute("""
        SELECT split, min(cycle_id), max(cycle_id), count(DISTINCT cycle_id),
               count(*), sum(failed)
        FROM executions JOIN cycles USING (cycle_id)
        WHERE split IS NOT NULL GROUP BY split
    """):
        partitions[name] = {
            "first_cycle": first, "last_cycle": last, "cycles": cycle_count,
            "records": records, "failures": failures, "failure_rate": failures / records,
        }
    return {
        "policy": asdict(policy),
        "cycles_with_quarantine": [cycle for cycle in incomplete if cycle is not None],
        "unlocated_quarantine": None in incomplete,
        "status": "assigned" if assignments else (
            "unknown_cycle_quarantine" if None in incomplete else "fewer_than_three_complete_cycles"
        ),
        "partitions": partitions,
    }


def ingest(config: Config, source: Dataset) -> Path:
    target = config.output_dir / f"{source.key}.sqlite3"
    path = config.raw_dir / source.filename
    with path.open("rb") as stream:
        verify(stream, source)
        config.output_dir.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=config.output_dir) as staging:
            staged = Path(staging) / target.name
            with closing(sqlite3.connect(staged)) as db, db:
                db.executescript(SCHEMA)
                raw_count, missing = _load_rows(db, stream)
                splits = _split_cycles(db, config.split)
                # executescript commits pending writes, all confined to the staged database.
                db.executescript(FEATURES)
                quarantine = Counter()
                for (reasons,) in db.execute("SELECT reasons FROM quarantine"):
                    quarantine.update(json.loads(reasons))
                summary = summarize(db)
                report = {
                    "schema_version": 1, "source": asdict(source),
                    "raw_records": raw_count, "published_count_delta": raw_count - source.published_records,
                    "missing_values": missing,
                    "quarantined_records": raw_count - summary["accepted_records"],
                    "quarantine_reasons": dict(quarantine),
                    "split": splits,
                    **summary,
                }
                db.execute("INSERT INTO quality VALUES (?)", (json.dumps(report, sort_keys=True),))
            staged.replace(target)
    return target


def read_report(path: Path) -> dict:
    with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as db:
        report = json.loads(db.execute("SELECT report FROM quality").fetchone()[0])
        report["quarantine"] = [
            {"source_line": line, "cycle_id": cycle, "reasons": json.loads(reasons)}
            for line, cycle, reasons in db.execute("SELECT * FROM quarantine ORDER BY source_line")
        ]
    return report
