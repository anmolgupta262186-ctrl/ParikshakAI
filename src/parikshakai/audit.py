"""Data quality and source chronology checks over canonical executions."""

import sqlite3
from collections import Counter
from itertools import pairwise


def _history_checks(db: sqlite3.Connection) -> dict:
    counts = Counter({
        name: 0 for name in (
            "consecutive_test_case_pairs", "same_cycle_pairs", "newest_first_exact",
            "oldest_first_exact", "last_run_reversals", "first_observed_empty_histories",
        )
    })
    previous = {}
    for name, cycle, last_run, hist, failed in db.execute("""
        SELECT test_case_id, cycle_id, last_run, source_history, failed
        FROM executions ORDER BY cycle_id, execution_id
    """):
        if name in previous:
            old_cycle, old_time, old_hist, old_failed = previous[name]
            counts["consecutive_test_case_pairs"] += 1
            counts["same_cycle_pairs"] += cycle == old_cycle
            counts["last_run_reversals"] += (
                last_run is not None and old_time is not None and last_run < old_time
            )
            if hist is not None and old_hist is not None:
                counts["newest_first_exact"] += hist == f"{old_failed}{old_hist}"
                counts["oldest_first_exact"] += hist == f"{old_hist}{old_failed}"
        else:
            counts["first_observed_empty_histories"] += hist == ""
        previous[name] = cycle, last_run, hist, failed
    return dict(counts)


def summarize(db: sqlite3.Connection) -> dict:
    accepted, failures, test_cases, empty, nonempty, failed_nonempty, longest, low, high = (
        db.execute("""
            SELECT count(*), coalesce(sum(failed), 0), count(DISTINCT test_case_id),
                   count(*) FILTER (WHERE source_history = ''),
                   count(*) FILTER (WHERE length(source_history) > 0),
                   coalesce(sum(failed) FILTER (WHERE length(source_history) > 0), 0),
                   max(length(source_history)), min(source_duration), max(source_duration)
            FROM executions
        """).fetchone()
    )
    cycle_dates = db.execute("""
        SELECT cycle_id, min(last_run), max(last_run)
        FROM executions GROUP BY cycle_id ORDER BY cycle_id
    """).fetchall()
    file_order_reversals = db.execute("""
        SELECT count(*) FROM (
            SELECT cycle_id, lag(cycle_id) OVER (ORDER BY source_line) AS preceding
            FROM executions
        ) WHERE cycle_id < preceding
    """).fetchone()[0]
    varying_durations = db.execute("""
        SELECT count(*) FROM (
            SELECT test_case_id FROM executions GROUP BY test_case_id
            HAVING min(source_duration) != max(source_duration)
        )
    """).fetchone()[0]
    return {
        "accepted_records": accepted,
        "failures": failures,
        "failure_rate": failures / accepted if accepted else None,
        "test_cases": test_cases,
        "observed_cycles": len(cycle_dates),
        "empty_histories": empty,
        "nonempty_history_records": nonempty,
        "nonempty_history_failures": failed_nonempty,
        "nonempty_history_failure_rate": failed_nonempty / nonempty if nonempty else None,
        "max_source_history_length": longest,
        "source_duration": {"min": low, "max": high, "unit": None,
                            "test_cases_with_variation": varying_durations},
        "chronology": {
            "file_order_cycle_reversals": file_order_reversals,
            "min_last_run": min((row[1] for row in cycle_dates if row[1]), default=None),
            "max_last_run": max((row[2] for row in cycle_dates if row[2]), default=None),
            "adjacent_observed_cycles_with_overlapping_or_reversed_last_run_ranges": sum(
                prev[2] is not None and curr[1] is not None and prev[2] >= curr[1]
                for prev, curr in pairwise(cycle_dates)
            ),
            "missing_cycle_ids_in_observed_range": sum(
                curr[0] - prev[0] - 1 for prev, curr in pairwise(cycle_dates)
            ),
        },
        "history_audit": _history_checks(db),
    }
