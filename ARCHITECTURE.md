# Architecture and data contract

## Implemented flow

```mermaid
flowchart LR
    Source[Pinned ABB CSVs] --> Fetch[Fetch and verify]
    Fetch --> Parser[Validate and normalize]
    Parser --> DB[(One SQLite snapshot per dataset)]
    DB --> Audit[JSON quality and quarantine report]
    DB --> Features[Prior-cycle feature view]
    DB --> Splits[Chronological cycle assignments]
```

| Module | Responsibility |
| --- | --- |
| `cli.py` | User entry point for `fetch`, `ingest`, and `audit`. |
| `sources.py` | TOML configuration, cycle split policy, and input verification or download. Relative paths resolve against the config file. |
| `abb_csv.py` | ABB dialect, field normalization, and validation. |
| `ingest.py` | Per-dataset SQLite snapshot build, quarantine, partition assignment, and report publication. |
| `storage.py` | Versioned canonical tables, indexes, and feature projection. |
| `audit.py` | Data quality counters, chronology, and source history checks. |

The inputs are ASCII-compatible UTF-8 and semicolon-delimited, with a header and one execution per physical line. UTF-8 BOM on the header is accepted. The parser validates the observed columns `Id;Name;Duration;LastRun;LastResults;Verdict;Cycle` and accepts column reordering. Blank, `NA`, `N/A`, and `null` values are counted per field on width-valid rows. Missing timestamps and histories become SQL NULL, distinct from a valid empty result history. Binary verdicts accept 0, 1, and case-insensitive boolean spellings. History uses JSON arrays of binary integers or JSON booleans and preserves their source order.

Invalid rows are recorded by physical source line with the cycle when recoverable, plus structured reasons. Nonpositive or nonfinite durations are invalid. A semantically identical duplicate of a valid execution keeps the first row and quarantines repeats. For conflicting valid rows sharing an execution ID, all versions are removed from canonical execution data. Repeated test-case IDs within a cycle are preserved when execution IDs differ. CSV structural failures have unknown cycle attribution because column positions cannot be trusted.

## SQLite schema v1

Each database contains one dataset, identified by the key in its provenance metadata. Across datasets, qualify all identities by dataset key.

| Object or field | Type and meaning |
| --- | --- |
| `executions.execution_id` | Integer primary key, source `Id`. Identifies one execution. |
| `executions.test_case_id` | Text, source `Name`. Preserves the original numeric identifier spelling and identifies the recurring test case. |
| `executions.cycle_id` | Positive integer, source `Cycle`. Orders CI cohorts within the dataset. |
| `executions.source_duration` | Positive real in original source units. Approximate per-test cost, with units and calculation cutoff unverified. |
| `executions.last_run` | Nullable ISO 8601 text, normalized from source `LastRun`. Timezone is unspecified. The timestamp is documented as the previous run. |
| `executions.source_history` | Nullable compact binary-outcome text in original order. An empty string represents `[]`. |
| `executions.failed` | Integer target, 1 for failure and 0 for pass. |
| `executions.source_line` | Integer physical CSV line for traceability. |
| `cycles` | One record per observed or identified quarantined cycle, with a nullable split assignment. |
| `quarantine` | Source line, nullable cycle, and JSON reason array. |
| `quality` | One JSON report with dataset identity, source fingerprint, counts, and split summaries. The CLI adds line-level quarantine details. |
| `model_features` | Execution and cycle join keys, prior observed run count, prior observed failure count, and prior failure rate. The rate is NULL before the first eligible observed run. |

## Time and leakage contract

- Split each dataset independently by ascending numeric `Cycle`. Use the first 70% of eligible cycles for train, the next 15% for validation, and the remainder for holdout. Compute boundaries by flooring cumulative percentages. For three or more eligible cycles, keep each split nonempty. A cycle appearing in quarantine is ineligible. An unknown quarantine cycle suppresses split assignment because completeness cannot be localized.
- The view uses executions from earlier eligible cycles for the same test case. It groups all executions within a cycle before computing state as of the previous cycle. A repeated test within a cycle sees the same history for every execution. Project only `prior_observed_runs`, `prior_observed_failures`, and `prior_failure_rate` into the estimator. The execution and cycle IDs are join keys.
- Earlier validation or holdout outcomes can update historical features for later cycles during a full-observation walk-forward replay. They cannot update the fitted model or tuning during holdout. In a selective CI run, only completed tests supply feedback, so a future selective replay must rebuild state from its own selected executions. The view's retrospective features assume the earlier observed dataset outcomes were available in cycle order.
- Source history is retained for inspection. It includes prior executions from the current cycle, and Paint Control also has results from before the first visible execution of each case. The feature view excludes that imported history, source duration, previous timestamps, and current labels. Case identity is used internally to accumulate past state.

## Downstream boundaries

Future experiment code reads the feature view and joins labels explicitly for fitting and evaluation. The scheduler consumes candidate IDs, scores, pre-execution cost estimates, and a budget. CI collects observed results and exports decisions. The service and UI expose decisions and lifecycle status. Tracking, drift detection, candidate evaluation, model promotion, and rollback belong to the model lifecycle layer. [SPEC.md](SPEC.md) defines acceptance for each stage.
