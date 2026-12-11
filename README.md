# ParikshakAI

[![CI](https://github.com/anmolgupta262186-ctrl/ParikshakAI/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/anmolgupta262186-ctrl/ParikshakAI/actions/workflows/ci.yml)

ParikshakAI ranks tests by failure risk and builds execution plans under count or estimated-cost budgets. It combines a standalone pytest integration, an offline industrial benchmark, a local model lifecycle, and a React dashboard.

Large CI suites can leave developers waiting for failures buried late in the run. ParikshakAI uses evidence available before execution to decide which tests should run first. Its pytest workflow also executes deferred tests, preserving required test coverage and failure exit status.

![ParikshakAI overview showing the generated offline pytest fixture](docs/screenshots/01-overview.png)

*The dashboard shows local evidence from a generated pytest fixture with one deliberate failure and one skip.*

## Quick start

On Ubuntu, use Git, Python 3.12, uv, and Node.js 24 with npm 11. From the repository root, install dependencies and launch the offline demo.

```bash
bash scripts/setup.sh
bash scripts/start.sh --demo
```

Open **Test Scheduler**, load the generated pytest candidates, and generate a schedule. Switch to **Deferred** to inspect the remaining tests. **Benchmark Explorer** compares the measured cold-start and history-informed runs. Installation uses package registries or populated caches. After setup the demo runs locally, with no industrial datasets, cloud account, or paid services. [Dashboard](http://127.0.0.1:5173/) · [API docs](http://127.0.0.1:8000/docs) · [Local operations](docs/OPERATIONS.md)

## Verified results

Smoothed historical ranking outperformed validation-selected tuned XGBoost on both industrial holdouts by average precision (AP) and pooled failure recall at a 10% execution-count budget. The XGBoost bundles retain their frozen registry roles. [Final audit](docs/FINAL_AUDIT.md#ml-and-optimization-evidence)

| Industrial retrospective replay | Executions / cycles | Holdout AP, smoothed / XGBoost | 10% failure recall, smoothed / XGBoost |
| --- | ---: | ---: | ---: |
| ABB Paint Control | 25,594 / 352 | 0.4075 / 0.3704 | 41.81% / 32.11% |
| ABB IOF/ROL | 32,260 / 320 | 0.6928 / 0.6511 | 18.84% / 18.09% |

| Evidence | Measured result |
| --- | --- |
| Industrial DVC reproduction | 57,854 executions across 672 cycles. Reproduced 51,947 holdout scores within 1e-12 and 17,170 scheduling rows excluding timing. |
| Industrial adaptive replay | 25 versions in the complete replay: four initial champions and 21 registered candidates. The triggered Paint Control policy promoted a challenger after cutoff 315. An isolated audit verified rollback to v1. |
| Synthetic optimizer benchmark | Exact Knapsack matched exhaustive search in 120 seeded comparisons. Count scheduling took 7.99 ms median with 10,000 synthetic candidates on the measured host. |
| Generated pytest fixture | Both modes recorded 5/5 candidates. The deliberate failure moved from fifth to first with history, and the comprehensive result retained exit 1. |
| Actual repository integration | Both modes completed 157/157 ParikshakAI nodes and 129/129 ContextForge nodes (120 passed, 9 skipped). Neither repository yielded a natural failure. |
| M9A regression | 159 Python and 13 Playwright tests passed. |

Industrial replay ranks observed executions and assumes full feedback from earlier cycles. Source durations lack verified pre-execution provenance, so the industrial evaluation uses count budgets. The synthetic benchmark measures scheduler computation. The real repository runs establish integration and coverage. The evidence provides no estimate of prospective ML effectiveness or real CI runtime savings. [Measured results](PROGRESS.md) · [Evaluation limits](SPEC.md)

## Architecture and methodology

```mermaid
flowchart LR
    ABB["Pinned ABB CSVs"] --> DVC["DVC ingestion and prior-cycle features"]
    DVC --> ML["Chronological training, calibration and selection"]
    ML --> Replay["Frozen holdout scores and replay"]
    ML --> Registry["Local MLflow tracking and registry"]
    Replay --> Monitor["Monitoring and challenger evaluation"]
    Monitor --> Registry
    Pytest["pytest discovery and earlier outcomes"] --> Plan["Pre-execution plan"]
    Replay --> Scheduler["Budgeted scheduler"]
    Plan --> Scheduler
    Scheduler --> Execution["Selected and deferred pytest execution"]
    Execution --> Pytest
    Scheduler --> API["FastAPI and SQLite"]
    Replay --> API
    DVC --> API
    Registry --> API
    Monitor --> API
    API --> Dashboard["React dashboard"]
```

- **Prediction.** Thirteen historical features use strictly earlier eligible cycles. Seven strategies per dataset cover constant risk, raw and smoothed history, logistic regression, random forest, and default and tuned CPU XGBoost. Whole cycles separate training, early-validation calibration, late-validation selection, and frozen holdout evaluation.
- **Scheduling.** The label-free engine separates selection from execution order. It reserves mandatory tests, ranks candidates under count budgets, and maximizes summed failure probability with bounded exact 0/1 Knapsack under integer cost budgets. Oversized problems use deterministic probability-per-cost greedy selection.
- **MLOps.** DVC records the inputs and five-stage reproducibility graph. MLflow records experiments, versions models, and resolves aliases. Monitoring measures drift, missingness, calibration, and ranking. Periodic or drift-triggered rounds fit challengers on completed cycles and compare them with the champion and smoothed history. Guarded promotion takes effect on later cycles. The local CLI handles promotion, reconciliation, and rollback, and the dashboard displays recorded evidence.
- **Standalone pytest.** Discover exact node IDs, freeze a timestamped plan, execute, and ingest outcomes and phase timings. Prioritized-full uses one session. Fast-feedback runs the selected partition first and completes deferrals in a second session, which can repeat collection and fixtures. The integration can use a target repository's pytest interpreter independently of the ML stack. [Architecture](ARCHITECTURE.md) · [Integration commands](docs/OPERATIONS.md#standalone-pytest-integration)

## Dashboard screenshots

Seven captures use generated fixture evidence and real local API responses. The historical scheduler shows an empty industrial workspace because ABB data is excluded from the source release.

| View | Capture |
| --- | --- |
| Overview | [Generated fixture summary](docs/screenshots/01-overview.png) |
| Historical scheduler | [Replay controls with no industrial artifacts installed](docs/screenshots/02-historical-scheduler.png) |
| Generated schedule | [Deferred executions from a count-budget plan](docs/screenshots/03-generated-schedule.png) |
| Custom cost scheduler | [Bounded Knapsack using generated candidates](docs/screenshots/04-custom-knapsack.png) |
| Benchmark Explorer | [Measured fixture runs and outcomes](docs/screenshots/05-benchmark-explorer.png) |
| Model Registry | [MLflow fixture baseline versions](docs/screenshots/06-model-registry.png) |
| Data Lineage | [Fixture, schedule, and execution fingerprints](docs/screenshots/07-data-lineage.png) |
| Monitoring | [Fixture lifecycle and baseline activation](docs/screenshots/08-monitoring-lifecycle.png) |

## Reproduction and verification

Use the [five-stage industrial DVC recipe](docs/OPERATIONS.md#reproduce-the-industrial-benchmark) in a separate checkout. The fetch command verifies the pinned revision, byte counts, and SHA-256. DVC writes regenerated artifacts separately. Compare against trusted frozen references when available.

```bash
export UV_CACHE_DIR="$PWD/.uv-cache"
uv sync --locked
uv run --locked pytest
npm --prefix frontend run lint
npm --prefix frontend run build
```

The operations guide covers both Playwright suites, the reusable GitHub Actions workflow, and Compose commands. Workflow syntax and Compose schema validation passed. Hosted GitHub Actions and Docker runtime verification remain pending. [Tests and build](docs/OPERATIONS.md#tests-and-build) · [CI and packaging](docs/OPERATIONS.md#ci-and-packaging)

## Stack and repository

Python 3.12, uv, NumPy, scikit-learn, CPU XGBoost, MLflow, DVC, FastAPI, SQLite, React, TypeScript, Vite, Tailwind CSS, pytest, Playwright, Docker Compose, and GitHub Actions.

| Path | Contents |
| --- | --- |
| src/parikshakai/ | Data and ML pipelines, scheduler, monitoring, API, and pytest integration |
| frontend/ | React dashboard and Playwright tests |
| config/, dvc.yaml, dvc.lock | Source pins and reproducible pipeline |
| scripts/, tests/ | Setup, demo, comparison, and Python regressions |
| deploy/, .github/workflows/ | Local packaging and CI |
| docs/ | Operations, audit, screenshots, and publication materials |

## Security and licensing

Use trusted inputs and operator-owned local stores. The locked DVC dependency chain has unresolved orjson and DiskCache advisories. Treat cache writes and serialized model loading as code-execution trust boundaries. Keep services on loopback. Public production deployment remains deferred. [Security policy](SECURITY.md)

Original project source is prepared for Apache 2.0 publication. ABB Robotics Norway supplied the industrial inputs. Separate ABB data redistribution terms remain unconfirmed. The source release excludes raw and normalized industrial records and derived model artifacts. [Source license](LICENSE) · [Data attribution and third-party terms](docs/THIRD_PARTY.md)
