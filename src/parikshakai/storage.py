"""Canonical SQLite schema and cycle-safe feature projection."""

SCHEMA = """
PRAGMA user_version = 1;

CREATE TABLE executions (
    execution_id INTEGER PRIMARY KEY CHECK (execution_id > 0),
    test_case_id TEXT NOT NULL,
    cycle_id INTEGER NOT NULL CHECK (cycle_id > 0),
    source_duration REAL NOT NULL CHECK (source_duration > 0),
    last_run TEXT,
    source_history TEXT CHECK (source_history NOT GLOB '*[^01]*'),
    failed INTEGER NOT NULL CHECK (failed IN (0, 1)),
    source_line INTEGER NOT NULL UNIQUE
) STRICT;

CREATE TABLE quarantine (
    source_line INTEGER PRIMARY KEY,
    cycle_id INTEGER,
    reasons TEXT NOT NULL CHECK (json_valid(reasons))
) STRICT;

CREATE TABLE cycles (
    cycle_id INTEGER PRIMARY KEY,
    split TEXT CHECK (split IN ('train', 'validation', 'holdout'))
) STRICT;

CREATE TABLE quality (
    report TEXT NOT NULL CHECK (json_valid(report))
) STRICT;
"""

FEATURES = """
CREATE INDEX executions_cycle ON executions (cycle_id, execution_id);
CREATE INDEX executions_test_cycle ON executions (test_case_id, cycle_id);

CREATE VIEW model_features AS
WITH per_cycle AS (
    SELECT test_case_id, cycle_id, count(*) AS runs, sum(failed) AS failures
    FROM executions JOIN cycles USING (cycle_id)
    WHERE cycles.split IS NOT NULL
    GROUP BY test_case_id, cycle_id
),
prior AS (
    SELECT test_case_id, cycle_id,
           coalesce(sum(runs) OVER past, 0) AS prior_observed_runs,
           coalesce(sum(failures) OVER past, 0) AS prior_observed_failures
    FROM per_cycle
    WINDOW past AS (
        PARTITION BY test_case_id ORDER BY cycle_id
        ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING
    )
)
SELECT execution_id, cycle_id, prior_observed_runs, prior_observed_failures,
       1.0 * prior_observed_failures / nullif(prior_observed_runs, 0) AS prior_failure_rate
FROM prior JOIN executions USING (test_case_id, cycle_id);
"""
