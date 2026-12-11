# ParikshakAI specification

ParikshakAI will rank tests by predicted failure probability and select an execution plan under a time budget. The product is a CI tool with a reproducible evaluation and model lifecycle. M0 and M1 deliver the data foundation.

## Functional requirements

| Milestone | Requirement | Acceptance |
| --- | --- | --- |
| M0 | Local, isolated Python 3.12, dependency lock, modular package, and versioned CLI configuration. | A clean checkout with Python 3.12 and uv can install the locked environment, run the CLI, and run the test suite. |
| M1 | Retrieve and verify the two pinned ABB files, normalize executions, and account for malformed and missing data. | For each file, raw rows equal accepted plus quarantined rows. Reports contain measured source counts, schema version, input fingerprints, failure rates, missing values, quarantine details, chronology, and split bounds. |
| M1 | Preserve identities, prevent leakage, and publish contiguous chronological partitions by whole observed cycle. | A fixture with repeated tests proves same-cycle outcomes cannot enter the model view. Source verdict, duration, and raw history are absent from that view. Each eligible cycle receives one split. Each dataset stays independent. |
| M2 | Compare simple history baselines to scikit-learn and XGBoost failure-probability models. Version inputs, splits, and experiment configuration using DVC and MLflow. | Report PR-AUC, Brier score or calibration, and failure capture by cycle. Use training to fit, validation to choose, and holdout for final evaluation. Report per-dataset results and variance or uncertainty where practical. |
| M3 | Build a budget-aware selector and CI integration. | Deterministic decisions under a supplied cost budget, with a recorded fallback and test selection artifact. Compare failure recall at budget and time-to-first-failure on replay where costs permit. Prove a GitHub Actions workflow against real test telemetry. |
| M4 | Serve and operate the model with a small API, UI, and lifecycle controls. | FastAPI and SQLite expose ranking and run state. React and Tailwind show candidate and selection details. Evidently reports drift, retraining produces a candidate that can be evaluated before promotion, and a demonstrated rollback restores a previous model version. Docker supports reproducible local serving. |

## Non-functional requirements

- Ubuntu and VS Code with isolated Python 3.12. CPU-only training, initially capped at four threads. The first MVP targets the available i5-1334U and 14 GiB RAM.
- M1 streams CSV rows into SQLite and avoids dataframe dependencies or storing the whole file in memory. Build one dataset snapshot at a time and publish it via atomic replacement.
- The CLI must surface missing or mismatched input files clearly. A failed snapshot build preserves the previous output for that dataset. Repeated runs with the same input and configuration must yield equivalent records and splits.
- Use measured results and traceable inputs. Relative scheduling simulations with source duration weights must be labeled as simulations. A seconds-based runtime claim requires verified units and point-in-time costs.
- Use Python, Pandas, NumPy, scikit-learn, XGBoost, MLflow, DVC, Evidently, FastAPI, SQLite, React, Tailwind CSS, Pytest, Docker, and GitHub Actions where their milestones require them. AWS is optional and deferred.

## Limits of the ABB datasets

ABB exports provide executed tests and outcomes. Candidate availability, retries or repeat intent, production CI configuration, start times, and measured per-run durations are absent. Consequently the first experiments describe a retrospective cohort of observed executions. Capture live, timestamped test plans and results before claiming improvements to real CI wall-clock time or test selection coverage. See the data contract and audit in [ARCHITECTURE.md](ARCHITECTURE.md) and [PROGRESS.md](PROGRESS.md).
