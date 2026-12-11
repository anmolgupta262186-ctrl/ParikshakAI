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
    Features --> M2[Frozen M2 holdout scores]
    M2 --> Adapter[M3 input validation]
    DB --> Adapter
    Adapter --> Scheduler[Label-free scheduling]
    Adapter --> Replay[Replay evaluation]
    Scheduler --> Replay
    M2 --> Tracking[MLflow historical import and registry]
    Replay --> Tracking
```

| Module | Responsibility |
| --- | --- |
| `cli.py` | User entry point for data preparation, training, scheduling, replay, and local experiment tracking. |
| `sources.py` | TOML configuration, cycle split policy, and input verification or download. Relative paths resolve against the config file. |
| `abb_csv.py` | ABB dialect, field normalization, and validation. |
| `ingest.py` | Per-dataset SQLite snapshot build, quarantine, partition assignment, and report publication. |
| `storage.py` | Versioned canonical tables, indexes, and feature projection. |
| `audit.py` | Data quality counters, chronology, and source history checks. |
| `features.py` | Expanded cycle-frozen M2 feature schema, M1 cross-check and fingerprints. |
| `ml_runtime.py`, `models.py` | Resource configuration, estimator pipelines and prediction bundles. |
| `experiments.py`, `metrics.py` | Sequential training, calibration, frozen evaluation and reports. |
| `scheduling/` | Framework-independent candidate validation, budgeted selection, ordering and CSV/JSON interchange. |
| `m3_inputs.py`, `replay.py` | Verify frozen M2 inputs and evaluate observed execution and case-cycle replay with separate outcome mappings. |
| `synthetic_scheduling.py` | Independent synthetic cost fixture and scheduler scalability timings. |
| `tracking.py` | Local MLflow configuration, verified imports, live metric and artifact recording, and backend-independent queries. |
| `registry.py` | Model version metadata, alias lookup, and verified pyfunc loading for frozen probability bundles. |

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
- The M1 view uses executions from earlier eligible cycles for the same test case. It groups all executions within a cycle before computing state as of the previous cycle. A repeated test within a cycle sees the same history for every execution. Its three feature columns are `prior_observed_runs`, `prior_observed_failures`, and `prior_failure_rate`; M2 expands this contract as documented below. The execution and cycle IDs are join keys.
- Earlier validation or holdout outcomes can update historical features for later cycles during a full-observation walk-forward replay. They cannot update the fitted model or tuning during holdout. In a selective CI run, only completed tests supply feedback, so a future selective replay must rebuild state from its own selected executions. The view's retrospective features assume the earlier observed dataset outcomes were available in cycle order.
- Source history is retained for inspection. It includes prior executions from the current cycle, and Paint Control also has results from before the first visible execution of each case. The feature view excludes that imported history, source duration, previous timestamps, and current labels. Case identity is used internally to accumulate past state.

## Downstream boundaries

M2 experiment code builds features from eligible executions, cross-checks the M1 view and keeps labels separate from estimator inputs. M3 consumes candidate IDs, scores, caller-supplied pre-execution cost estimates and an explicit budget. Future CI integration will collect observed results and export decisions. The local API exposes scheduling decisions and recorded lifecycle metadata. Tracking, drift detection, candidate evaluation, model promotion and rollback belong to the model lifecycle layer. [SPEC.md](SPEC.md) defines acceptance for each stage.

## M2 history feature schema (`m2-history-v1`)

`features.py` queries only executions assigned to complete, eligible cycles. It sorts by `(cycle_id, execution_id)`, emits all features for a cycle, then applies all outcomes from that cycle. The M1 view remains unchanged; its counts and rates are cross-checked for every generated row. Within a completed earlier cycle, ascending execution ID supplies observation order. The exact newest-first source-history chains support that order for these exports, including same-cycle repeats. No imported source histories initialize state.

| Ordered feature | Calculation at the start of target cycle C | Missing-history behavior |
| --- | --- | --- |
| `historical_execution_count` | Number n of eligible earlier executions for the same Name | 0 |
| `historical_failure_count` | Sum f of their binary failure outcomes | 0 |
| `historical_failure_rate` | f/n | NULL when n=0 |
| `smoothed_failure_rate` | (f+1)/(n+2), fixed Beta(1,1) prior | 0.5 |
| `rolling_failure_rate_3` | Mean of the last min(3,n) eligible observations | NULL when n=0 |
| `rolling_failure_rate_5` | Mean of the last min(5,n) eligible observations | NULL when n=0 |
| `rolling_failure_rate_10` | Mean of the last min(10,n) eligible observations | NULL when n=0 |
| `previous_outcome` | Most recent eligible outcome | NULL when n=0 |
| `consecutive_passes` | Trailing number of passing eligible observations | 0 |
| `consecutive_failures` | Trailing number of failing eligible observations | 0 |
| `cycles_since_last_failure` | C minus cycle ID of latest eligible failure | NULL if never observed failing |
| `cycles_since_last_execution` | C minus cycle ID of latest eligible execution | NULL when n=0 |
| `cold_start` | 1 if n=0, else 0 | Explicit indicator |

Cycle distances use numeric CI cycle differences, including gaps, rather than counts of available observations. Streaks and rolling windows count executions, including repeats in earlier cycles. A cold-start count counts records: several executions of one new case in its first cycle are all cold starts. Missing rates and distances are CSV blanks / Python None and become a fixed -1 sentinel in learned models. A never-failed established case is distinguishable from a cold start through counts and the indicator. The sentinel imputer preserves all 13 columns, including columns entirely missing in a training fixture. Logistic regression adds a standard scaler fitted only on train. No other learned feature transformation is applied.

Only these 13 ordered columns reach estimators. IDs, cycle, split and actual verdict are separate join/label columns. Duration, LastRun, raw history and other source columns never enter a predictive vector. Durations remain deferred. M1 history projection is still a supported data interface; the expanded M2 feature schema is a separately versioned interface.

## M2 experiment and evaluation protocol

`ml_runtime.py` sets OMP, OPENBLAS, MKL and NUMEXPR thread environment variables to 4 before any numerical imports. `models.py` uses seed 42 and CPU-only XGBoost. Estimators set `n_jobs=4`; the sequential driver avoids model/trial concurrency. Native BLAS pools are limited to one during fit and predict. Random forest uses up to four outer joblib workers with native pools restricted to one; XGBoost uses at most four OpenMP workers with one-thread BLAS. Logistic regression's lbfgs solver uses the native one-thread limit (its n_jobs parameter does not parallelize that solver). `threadpoolctl` reports effective pools inside each fit and loaded-library defaults separately. Per-fit sampled process RSS (10 ms interval), process lifetime RSS high-water marks, wall times and bundle bytes are recorded. RSS includes the interpreter, data and already resident models; it is not incremental estimator allocation. Fast operations can be undersampled.

The existing 70/15/15 whole-cycle splits remain intact. Within validation, the first floor(N/2) cycles fit a sigmoid calibration candidate; the remaining validation cycles select hyperparameters, calibration, thresholds and the winning model. Base models fit all training records and never refit during validation or holdout. Calibration fits a regularized logistic model of clipped probability logits, using only the earlier validation segment. The candidate is accepted only if its slope is positive and its Brier score on the later segment improves by at least 0.001. Fixed history baselines retain their defined probabilities. Full validation is not reported as an independent score because its early part fits calibration. Reports label the independent later segment `validation_selection` and separately disclose both validation cohorts.

Benchmarks are constant training prevalence, unsmoothed historical rate (training prevalence at cold start), Beta(1,1) smoothed historical rate, balanced logistic regression, a 200-tree balanced-subsample random forest (minimum leaf size 5), default XGBoost with CPU/resource/reproducibility settings, and XGBoost selected from five fixed compact configurations. XGBoost uses unweighted log loss: failure prevalence is moderately imbalanced and weighted probability training would alter calibration. Logistic/forest class weighting provides minority sensitivity; its effect on calibration is explicitly measured. Each XGBoost configuration is fit once, sequentially, without early stopping or extra searches. Tuned model fit time and total search time are separate.

Model selection maximizes later-validation average precision (AP, sklearn's noninterpolated precision-recall summary, not trapezoidal PR area). Declared strategy order breaks ties. Every benchmark gets its own maximum-F1 threshold from that same segment; the highest threshold breaks an F1 tie. Holdout never fits calibration or chooses models/thresholds. The saved `selection.json` and hashed bundles freeze decisions before the separate `evaluate` command can score holdout. Full-observation walk-forward history updates are permitted, including from earlier validation and holdout cycles, but estimator parameters and preprocessing remain frozen.

Holdout reports include AP, ROC-AUC, precision, recall, F1, balanced accuracy, Brier, confusion matrix `[[TN, FP], [FN, TP]]`, and 10-bin equal-width reliability summaries with weighted absolute calibration error (ECE). Empty cohorts are explicit; ROC-AUC and balanced accuracy are NULL for a single-class cohort, and AP is NULL with no positives. Very small cold-start cohorts are descriptive, not evidence of robust generalization. Warm batch inference measures the median of five sequential calls including preprocessing and calibration, excluding feature generation, loading and disk I/O.

## M2 CLI and artifacts

- `parikshakai features [datasets...] --output data/m2` verifies pinned raw bytes and exports expanded features, a schema, source/snapshot/feature fingerprints, split statistics and identity audit.
- `parikshakai train [datasets...] --output data/m2 --max-trials 5` regenerates features and trains all seven strategies. An existing frozen selection is protected: use a new output directory for a new run.
- `parikshakai evaluate [datasets...] --output data/m2` checks dataset and bundle fingerprints and scores all frozen strategies on holdout. It can be repeated without refitting.
- `parikshakai predict --bundle PATH --features CSV --output CSV` scores a feature CSV with IDs and the exact ordered schema; labels are optional and ignored. Only load trusted local joblib files. The caller must honor the pre-cycle feature-generation contract; this is a batch prediction interface, not a live state service.

Outputs live under `<output>/<dataset>/`. `features.csv` and `feature_manifest.json` describe inputs. `selection.json` contains run ID, configuration, dependency versions, five tuning trials, calibration decisions, train descriptive metrics and validation metrics. `validation_metrics.csv`, `holdout_report.json`, `holdout_metrics.csv` and combined `holdout_predictions.csv` are machine-readable reports. Each strategy directory contains `bundle.joblib` (estimator, preprocessing, calibration, feature schema, threshold and metadata), `metadata.json`, `holdout_metrics.json` and `holdout_predictions.csv`. Together these files form a model bundle with evaluation sidecars; evaluation does not mutate its serialized model. Prediction exports contain dataset, strategy, execution ID, test-case ID, cycle ID, actual verdict and failure probability for every holdout execution. Run IDs, parameters, scalar metrics and artifact paths can later map to MLflow without adding that dependency now. Generated data, models and reports stay Git-ignored; measured summaries and exact commands remain in PROGRESS.md.

## M3 scheduling contract

A `Candidate` carries a numeric execution ID, a recurring test-case ID, a finite failure probability in [0, 1], and an optional positive integer cost estimate. A batch represents one candidate cohort. Execution IDs must be unique in the batch. Multiple candidates can share a recurring case ID. The caller supplies an estimated cost in its chosen integer unit and uses the same unit for the budget. A missing prediction is an input error. The M2 historical strategy supplies training prevalence for a cold start and the smoothed strategy supplies 0.5.

`select` reserves mandatory execution IDs before allocating the remainder. An unknown mandatory ID is invalid. Insufficient budget raises a conflict with required and available amounts. Selection returns both the selected and deferred candidates and the budget used. `order` sequences any supplied membership independently. It supports probability sort, deterministic random shuffle, a probability heap, shortest estimated duration, and probability-to-cost ratio. Probability, shortest and ratio ties use ascending numeric execution ID. Random uses a seeded shuffle of ascending execution IDs. The default count selector chooses the highest probabilities among optional candidates. Linearity of expectation makes this optimal for expected failing executions, including correlated verdicts.

The cost selector defaults to exact 0/1 Knapsack over optional candidates after mandatory costs are reserved. It drops individually unaffordable items, handles the all-fit case directly, and divides remaining costs by their greatest common divisor with a floored capacity. It uses one descending-capacity value row and a bit per item/capacity for reconstruction. The memory bound is one value row plus packed choices. Its time bound is proportional to the number of optional candidates times the reduced capacity. The default cap is 1,000,000 item/capacity states. Above the cap, a recorded greedy fallback visits candidates by decreasing probability-to-cost ratio and takes each affordable item. The exact solver compares sums at the precision of the supplied binary probabilities, processes ascending execution IDs, and retains the previous solution on equal objective value. Greedy and exact selection both enforce the supplied budget.

## M3 evaluation and interchange

The input adapter verifies local raw bytes, normalized SQLite and feature fingerprints, frozen selection and run metadata, and all seven bundle hashes without loading serialized models. Combined and per-strategy prediction files must agree and cover the same complete holdout executions. The adapter checks cycle, case, cold-start flag and actual verdict against SQLite and checks the three baseline probabilities against frozen prior-cycle history. The evaluator holds verdicts separately. The scheduler receives only the prepared candidate objects.

The benchmark floors each percentage of each cycle's observed count and computes failure recall at 10%, 20%, 30%, 50% and 100%. It reports pooled and cycle-macro recall, precision and utilization, plus detected and selected counts. Recall, APFD-style and first-failure rank are undefined in zero-failure cycles. Precision and utilization are undefined when their denominators are zero. The APFD-style score is `1 - sum(failing ranks)/(candidate count × failure count) + 1/(2 × candidate count)` using one-based ranks and failing executions as events. APFD-style and first-failure rank are averaged over cycles containing failures. Random results cover fixed seeds 0–9 with seed-level statistics.

The case-cycle replay uses the smallest execution ID and its score to represent each recurring case within a cycle, and the evaluation marks a case-cycle as failing when any observed execution failed. It had 3,539 Paint Control and 2,873 IOF/ROL case-cycle candidates. The strict earlier-cycle runtime audit found constant per-case export values across both datasets. The units and point-in-time provenance remain unresolved, so the benchmark produces industrial count results and synthetic cost results.

`parikshakai schedule` accepts CSV with `execution_id,test_case_id,probability` and optional `estimated_cost`. Use `--count-budget` or `--cost-budget`, repeat `--mandatory` for required IDs, and set `--selection` and `--order` independently. It writes JSON to stdout or `--output`. `parikshakai benchmark paintcontrol iofrol --m2 data/m2 --output data/m3` validates and replays the frozen exports, then publishes both datasets and a separate synthetic directory together. Use a fresh output directory for another run. The report inventory, measured results and reproduction commands are in [PROGRESS.md](PROGRESS.md).

## M4 experiment tracking and registry

The default store is `data/mlflow/tracking.db` with local artifacts under `data/mlflow/artifacts/`. `--tracking-uri` and `MLFLOW_TRACKING_URI` accept a SQLite file or a loopback MLflow server. Tracking and registry share a SQLite backend. The documented server exposes the MLflow UI on `127.0.0.1` and advertises local file artifact URIs. A client using HTTP reads those artifacts on the same machine.

`tracking import` verifies the two pinned input files, snapshots, feature manifests, frozen bundles, and matching replay provenance. It creates one run for each of the seven strategies in each ABB experiment. Runs carry the `historical-import` origin and original M2 run ID. Import timestamps describe the import. The recorded training and inference measurements come from the frozen reports. A stable key identifies each historical dataset, M2 run and strategy. Matching artifact digests reuse its run, and a different digest raises a conflict. Run artifacts include the ordered feature contract, split boundaries, source and artifact digests, original bundles, evaluation reports, and scheduling summaries. Scalar metrics distinguish later validation selection, descriptive training scores, full and cohort holdout, and scheduling replay.

`train --track` logs completed fits to the dataset experiment with the `live-training` origin. `evaluate --track` attaches holdout metrics and reports to those runs using the frozen training report hash. Passing `--tracking-uri` enables tracking for that command. The model selection criterion and fit sequence remain those defined in M2. Live training records do not alter registry aliases.

The registry uses one model name per dataset. The `validation-selected` alias points to tuned XGBoost and `historical-reference` points to smoothed history. Versions include the source fingerprint, bundle hash, role, model threshold, original run and feature schema. The MLflow `pyfunc` signature accepts the 13 named double features and delegates probability calculation to the existing bundle. `TrackingStore.load_selected_model` verifies the local artifact relationship and saved hashes before deserializing a trusted bundle. Use the locked ParikshakAI environment to load the adapter. Probabilities are checked against the full frozen holdout for each alias at an absolute tolerance of `1e-12`.

The `TrackingStore` interface provides `list_experiments()`, `experiment_metrics(run_id)`, `list_model_versions(dataset)`, `resolve_alias(dataset, alias)`, `load_selected_model(dataset, alias)` and `dataset_lineage(run_id)`. These interfaces are usable directly from Python in M5.

## M4 DVC lineage and reproduction

```mermaid
flowchart LR
    Raw[Pinned ABB CSVs] --> Ingest[Ingest]
    Ingest --> Features[Generate features]
    Features --> Train[Refit with frozen settings]
    Recipe[Recorded M2 parameters] --> Train
    Train --> Evaluate[Evaluate holdout]
    Evaluate --> Benchmark[Replay scheduling]
    Features --> Evaluate
    Features --> Benchmark
    Train --> Benchmark
```

Raw CSV pointers live in `data/raw/`. `config/abb.toml` supplies the upstream revision, SHA-256 pins, sizes, and split policy. `dvc.lock` records DVC hashes for the inputs, source, parameters, dependency lock and artifacts for each stage. Ingestion verifies the SHA-256 pins. The feature manifest adds snapshot and feature digests. Frozen training and evaluation reports bind each model and holdout to that manifest, and the scheduling fingerprints identify the predictions consumed. There is no configured DVC remote.

Each stage owns a separate output directory under `data/m4-reproduction/`. DVC runs the existing CLI with separate snapshot, feature, trained-bundle and evaluation paths. The training stage fits each of the seven strategies with seed 42, using only the winning configuration recorded per dataset for tuned XGBoost. It verifies that validation reproduces the frozen strategy. Timing and measurement metadata are specific to the run. Commands, tolerances and verification results are in [PROGRESS.md](PROGRESS.md).


## M5 local API

`parikshakai.api.app:create_app` wires the versioned FastAPI routes with operator settings, artifact readers, a read-only registry projection of TrackingStore, scheduling and export adapters, and a separate application SQLite store. The ASGI app is served on loopback. OpenAPI and interactive documentation are available at `/openapi.json` and `/docs`.

| API group under `/api/v1` | Routes |
| --- | --- |
| System | `GET /health/live`, `/health/ready`, `/config` |
| Datasets | `GET /datasets`, `/datasets/{dataset}/quality`, `/partitions`, `/provenance` under the dataset, and `/features` |
| Benchmark reports | `GET /benchmarks`, `/benchmarks/scalability`, and `/datasets/{dataset}/models`, `/benchmarks`, `/benchmarks/{report}` under the dataset |
| Replay inputs | `GET /datasets/{dataset}/cycles` and `/datasets/{dataset}/cycles/{cycle}/candidates?strategy=…` |
| Schedule operations | `POST /schedules`, `POST /schedules/export?format=json\|csv`, `GET /schedules`, `GET /schedules/{id}`, `GET /schedules/{id}/export`, and `DELETE /schedules/{id}` |
| MLflow | `GET /tracking/experiments`, `/tracking/experiments/{id}/runs`, `/tracking/runs/{id}`, `/registry/{dataset}/versions`, and `/registry/{dataset}/aliases/{alias}` |
| DVC | `GET /lineage/pipeline` |

Historical scheduling covers the observed executions of a selected frozen holdout cycle. The service reuses the M3 validator and checks the resulting fingerprints against the recorded M3 manifest. Cached reads invalidate when input file metadata changes. The scheduler receives scores and identities. Historical verdicts are attached after scheduling in the response’s retrospective evaluation. Count budgets count executions. Custom costs use the caller's integer units. Existing selection and ordering methods, mandatory constraints and the bounded Knapsack fallback are available through typed requests.

Dataset, strategy, report, alias and record identifiers map to configured resources. Scheduling accepts JSON up to 1 MiB, up to 2,000 custom candidates and up to 2,000 mandatory IDs. Offset pages have a 200-record maximum. Errors use an `error` object with `code`, `message` and optional `details`. Infeasible mandatory budgets return HTTP 409. Liveness tracks the process. Readiness checks configured frozen dataset cohorts and is independent of MLflow. The DVC endpoint reads the existing manifests and comparison report and labels the results as the recorded M4 reproduction.

The default application store is `data/app/schedules.db`. The `schedules` table holds the record ID, UTC creation time, mode, optional dataset and strategy, request JSON, and result JSON including input fingerprints, evaluation and execution order. An index supports newest-first history. SQLite operations use bound parameters and explicit transactions. Unsaved scheduling and export work without the application store.


## M6 dashboard

The Vite application in `frontend/` uses React Router for Overview, Test Scheduler, Benchmark Explorer, Model Registry, Data Lineage and Monitoring. A typed API client and shared response shapes connect those pages to the versioned API. The client cancels obsolete reads when the dataset or view changes. Recharts comparison views load on the benchmark route. Tables provide readable comparison values alongside the chart descriptions, axes and legends.

The scheduler submits historical or custom requests to M5. It shows selected and deferred candidates in pages and keeps retrospective outcomes in a separate evaluation panel. Saved results are served by the application store. JSON exports preserve the displayed result. The CSV exporter emits plan membership, order, estimates and mandatory flags. Data lineage reads the pinned source and recorded pipeline evidence. Registry pages show aliases and metadata from TrackingStore. Benchmark reads continue during a registry outage. Monitoring is a placeholder for M7.

[Local setup and commands](README.md) · [Measured verification](PROGRESS.md)
