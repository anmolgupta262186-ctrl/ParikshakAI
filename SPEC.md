# ParikshakAI specification

ParikshakAI ranks tests by predicted failure probability and builds execution plans under explicit count or estimated-cost budgets. M0 and M1 deliver the data foundation. M2 delivers offline failure-probability benchmarks and frozen prediction bundles. M3 delivers an independent scheduler and retrospective ABB replay.

## Functional requirements

| Milestone | Requirement | Acceptance |
| --- | --- | --- |
| M0 | Local, isolated Python 3.12, dependency lock, modular package, and versioned CLI configuration. | A clean checkout with Python 3.12 and uv can install the locked environment, run the CLI, and run the test suite. |
| M1 | Retrieve and verify the two pinned ABB files, normalize executions, and account for malformed and missing data. | For each file, raw rows equal accepted plus quarantined rows. Reports contain measured source counts, schema version, input fingerprints, failure rates, missing values, quarantine details, chronology, and split bounds. |
| M1 | Preserve identities, prevent leakage, and publish contiguous chronological partitions by whole observed cycle. | A fixture with repeated tests proves same-cycle outcomes cannot enter the model view. Source verdict, duration, and raw history are absent from that view. Each eligible cycle receives one split. Each dataset stays independent. |
| M2 | Compare constant, historical and smoothed-history baselines, logistic regression, random forest, default XGBoost and tuned XGBoost. Generate 13 strictly pre-cycle features, frozen bundles, JSON/CSV reports and prediction exports. Track input hashes, splits and configuration locally; DVC and MLflow are deferred. | Select by validation average precision, calibrate chronologically, freeze validation thresholds and evaluate holdout separately. Report discrimination, classification, reliability, resource measurements, split and cold-start statistics per dataset. Keep all seven strategies' holdout scores for M3. |
| M3 | Build and verify a standalone scheduler, with selection and ordering as separate operations. Replay the seven frozen M2 strategies and fixed random seeds on each ABB dataset. | Check identities, probabilities, verdict alignment and provenance against frozen M2 artifacts and pinned inputs. Record count budgets, recall, precision, detections, utilization, ranking metrics, repeated-case sensitivity and latency. Validate cost optimization on independent synthetic inputs, including exact Knapsack, a bounded fallback, mandatory conflicts and deferred candidates. |
| M4 | Serve and operate the model with a small API, UI, and lifecycle controls. | FastAPI and SQLite expose ranking and run state. React and Tailwind show candidate and selection details. Evidently reports drift, retraining produces a candidate that can be evaluated before promotion, and a demonstrated rollback restores a previous model version. Docker supports reproducible local serving. |

## Non-functional requirements

- Ubuntu and VS Code with isolated Python 3.12. CPU-only training, initially capped at four threads. The first MVP targets the available i5-1334U and 14 GiB RAM.
- M1 streams CSV rows into SQLite and avoids dataframe dependencies or storing the whole file in memory. Build one dataset snapshot at a time and publish it via atomic replacement.
- The CLI must surface missing or mismatched input files clearly. A failed snapshot build preserves the previous output for that dataset. Repeated runs with the same input and configuration must yield equivalent records and splits.
- Use measured results and traceable inputs. Industrial cost replay and cost-weighted metrics require verified point-in-time runtime estimates. M3 uses explicitly labeled synthetic cost units for optimizer validation and publishes scheduler computation latency.
- Use Python, Pandas, NumPy, scikit-learn, XGBoost, MLflow, DVC, Evidently, FastAPI, SQLite, React, Tailwind CSS, Pytest, Docker, and GitHub Actions where their milestones require them. AWS is optional and deferred.

## Limits of the ABB datasets

ABB exports provide executed tests and outcomes. Complete candidate manifests, repeat intent, production CI configuration, start times and measured per-run durations are unavailable. M3 evaluates retrospective observed-execution replay using full outcome feedback from earlier observed cycles. Failure counts are execution events. The sensitivity analysis groups by case and cycle. At the 10% count budget, smoothed history detected 41.81% of Paint Control failures and 18.84% of IOF/ROL failures in pooled replay. See the data contract in [ARCHITECTURE.md](ARCHITECTURE.md) and measured results, limitations and reproduction commands in [PROGRESS.md](PROGRESS.md). Live CI integration requires timestamped candidate plans, result telemetry and verified pre-execution costs.
