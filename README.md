# ParikshakAI

Adaptive Test Prioritization & Optimization Engine. The local dashboard explores frozen ABB model and scheduler benchmarks, replays observed holdout cycles, and schedules custom candidate lists. Start with generated data in the [offline demonstration](#offline-demonstration), or restore the local frozen artifacts for the industrial views.

For the release verdict, dependency advisories, and fresh-checkout verification, see the [final technical audit](docs/FINAL_AUDIT.md).

## Start locally

From the repository root with Python 3.12.16, uv, Node.js 24.22.3 and npm 11.19.1:

```bash
export UV_CACHE_DIR=.uv-cache
uv sync --locked
npm --prefix frontend ci
```

Start the FastAPI backend in one terminal and Vite in another:

```bash
UV_CACHE_DIR=.uv-cache MLFLOW_DISABLE_TELEMETRY=1 MLFLOW_DISABLE_AGENT_HINT=1 \
  uv run --locked uvicorn parikshakai.api.app:create_app --factory --host 127.0.0.1 --port 8000
```

```bash
npm --prefix frontend run dev -- --port 5173
```

Open the [dashboard](http://127.0.0.1:5173/), [interactive API documentation](http://127.0.0.1:8000/docs), or [readiness endpoint](http://127.0.0.1:8000/api/v1/health/ready).

Start the optional [local MLflow UI](http://127.0.0.1:5000/) in a third terminal from the repository root. The API's default TrackingStore configuration reads the same SQLite store directly.

```bash
export UV_CACHE_DIR=.uv-cache MLFLOW_DISABLE_TELEMETRY=1 MLFLOW_DISABLE_AGENT_HINT=1
store_uri="sqlite:///$PWD/data/mlflow/tracking.db"
uv run --locked mlflow server --host 127.0.0.1 --port 5000 --workers 1 \
  --backend-store-uri "$store_uri" --registry-store-uri "$store_uri" \
  --default-artifact-root "file://$PWD/data/mlflow/artifacts" --no-serve-artifacts
```

| Setting | Default or purpose |
| --- | --- |
| Backend `--port` / `VITE_API_URL` | `8000` / `http://127.0.0.1:8000/api/v1`. Set both together when changing the API port. Vite reads `VITE_API_URL` at dev server startup and build time. |
| Frontend `--port` / `PARIKSHAK_ORIGINS` | `5173` / `http://127.0.0.1:5173,http://localhost:5173`. Set the API's comma-separated loopback origin allowlist to match the frontend port. |
| `PARIKSHAK_CONFIG`, `PARIKSHAK_M2`, `PARIKSHAK_M3` | `config/abb.toml`, `data/m2`, `data/m3`. The TOML config resolves raw inputs and snapshots relative to its directory. |
| `PARIKSHAK_DATABASE` | `data/app/schedules.db`. Use a separate application database path. |
| `PARIKSHAK_TRACKING_URI`, `PARIKSHAK_MLFLOW_UI` | `sqlite:///data/mlflow/tracking.db` and `http://127.0.0.1:5000`. The service also honors `MLFLOW_TRACKING_URI`; supported targets are a local SQLite file or loopback MLflow URL. |
| `PARIKSHAK_PIPELINE`, `PARIKSHAK_REPRODUCTION` | Repository root for the DVC manifest and lock, and `data/m4-verification/comparison.json` for recorded reproduction checks. |

If frozen tables or replay are unavailable, restore the pinned raw CSVs, normalized SQLite snapshots, and **matching** `data/m2` and `data/m3` directories from the validated local artifacts or a trusted local backup. DVC can restore the raw CSVs from an existing cache with `uv run --locked dvc checkout data/raw/paintcontrol.csv.dvc data/raw/iofrol.csv.dvc`. The DVC reproduction outputs use separate paths. Custom scheduling works without the ABB artifacts. If the MLflow store is missing, restore the local store or run `uv run --locked parikshakai tracking import` against the restored frozen artifacts. [M4 setup and verification](PROGRESS.md#2026-12-11--m4-complete)

## Tests and build

```bash
UV_CACHE_DIR=.uv-cache MLFLOW_DISABLE_TELEMETRY=1 uv run --locked pytest
UV_CACHE_DIR=.uv-cache MLFLOW_DISABLE_TELEMETRY=1 uv run --locked python scripts/api-smoke.py
npm --prefix frontend run lint
npm --prefix frontend run typecheck
npm --prefix frontend run build
```

Playwright starts loopback-only FastAPI and Vite instances. The industrial suite uses the existing frozen artifacts and a separate ignored database set by `PLAYWRIGHT_APP_DATABASE`. Use a SQLite copy of an application database containing the M7 replay. The default is `data/m7-verification/playwright-app.db`. You can use installed Chrome or download Playwright's Chromium into your user cache.

```bash
PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/google-chrome npm --prefix frontend run test:e2e
# Or install the managed browser once, then run without the executable override
npm --prefix frontend exec -- playwright install chromium
npm --prefix frontend run test:e2e
```

The offline browser suite exercises generated data and the production bundle.

```bash
export UV_CACHE_DIR=.uv-cache
uv run --locked python -m parikshakai.demo --output data/ci-demo
VITE_API_URL=http://127.0.0.1:18000/api/v1 npm --prefix frontend run build
PLAYWRIGHT_DEMO_DIR=data/ci-demo npm --prefix frontend run test:e2e
```

Browser test ports default to 15173, 18000 and 18001. Override them with `PLAYWRIGHT_UI_PORT`, `PLAYWRIGHT_API_PORT` and `PLAYWRIGHT_MISSING_PORT`. A demo build must use the configured Playwright API port in `VITE_API_URL`. To preview the production build on the same allowed frontend origin, stop Vite dev and use `npm --prefix frontend run preview -- --port 5173`.

[API and architecture](ARCHITECTURE.md#m5-local-api) · [Milestones](PLANS.md) · [Measurements and limitations](PROGRESS.md)

## Offline demonstration

On Ubuntu, install Git, uv 0.13.14 and Node.js 24.22.3 with npm 11.19.1. The lockfiles require network access or a populated package cache for initial setup. Once installed, the demo uses local services and seed-42 generated data.

```bash
bash scripts/setup.sh
bash scripts/start.sh --demo
```

Open the dashboard at <http://127.0.0.1:5173/> and the API at <http://127.0.0.1:8000/docs>. The Test Scheduler can load the fixture's measured candidates. Benchmark Explorer compares the cold-start and history-informed pytest runs. Monitoring shows coverage and baseline changes. Model Registry displays two real MLflow experiment runs and versioned JSON estimates. The generated fixture deliberately fails one test and skips one. Both runs record all five candidate outcomes and pytest exit 1. The generator succeeds when those expected fixture results and the prioritization checks hold.

Evidence and the SQLite stores stay under `data/demo/` by default. Set `PARIKSHAK_DEMO_DIR` to a fresh directory for a second measurement. For just the generator, run `uv run --locked python -m parikshakai.demo --output data/demo-next`. Add `--no-tracking` to generate evidence without MLflow writes. To browse the recorded runs and registry in MLflow, start the optional UI separately.

```bash
export UV_CACHE_DIR=.uv-cache MLFLOW_DISABLE_TELEMETRY=1 MLFLOW_DISABLE_AGENT_HINT=1
store_uri="sqlite:///$PWD/data/demo/tracking.db"
uv run --locked mlflow server --host 127.0.0.1 --port 5000 --workers 1 \
  --backend-store-uri "$store_uri" --registry-store-uri "$store_uri" \
  --default-artifact-root "file://$PWD/data/demo/mlflow-artifacts" --no-serve-artifacts
```

## Standalone pytest integration

Use a trusted Git checkout with the project's own Python 3.12 pytest environment. The integration imports pytest in that interpreter and otherwise uses the Python standard library and ParikshakAI's scheduler. To use it without installing ParikshakAI's ML or dashboard dependencies, put a trusted checkout's `src/` on `PYTHONPATH` and use the target project's pytest interpreter. Pass `--python /path/to/target/.venv/bin/python` if that interpreter differs from the one running the CLI.

Run from this repository to collect a cold-start run followed by a history-informed run. Use fresh output subdirectories and reuse the history parent directory.

```bash
export UV_CACHE_DIR=.uv-cache
uv run --locked python -m parikshakai.pytest_ci --repo . --repository ParikshakAI run \
  --output data/pytest-ci/first --history data/pytest-ci --count 20 --mode prioritized-full
uv run --locked python -m parikshakai.pytest_ci --repo . --repository ParikshakAI run \
  --output data/pytest-ci/next --history data/pytest-ci --seconds 10 \
  --mandatory tests/test_abb_csv.py::test_three_cycles_get_three_partitions --mode fast-feedback
```

Use exact IDs from `manifest.json` for repeatable `--mandatory` arguments. An unknown mandatory ID or infeasible budget triggers comprehensive validation in `run`. For separate stages, replace `run` with `discover --output DIR`, then `plan --manifest DIR/manifest.json --output DIR --history HISTORY --count N`. Next use `execute --plan DIR/plan.json --output NEW_DIR --mode fast-feedback` with repository arguments. Add `--record-only` to save raw phase results and run `ingest --output NEW_DIR` to publish the corresponding execution JSON. To reproduce ingestion without changing a stored record, use `parikshakai.pytest_ci.runner.ingest(directory, publish=False)`.

- `prioritized-full` executes the ordered selections and deferrals in one pytest session. `fast-feedback` runs selected tests first and uses a separate pytest session for the remaining tests. Session fixtures can run twice. Pytest failures, collection errors, timeouts and unexpected statuses are visible in the final exit status. A valid comprehensive fallback can recover a planning or stale-manifest problem. A failed discovery or abnormal execution exit stays visible even when the comprehensive fallback passes.
- The manifest freezes repository identity, commit, source-tree fingerprint, UTC cutoff and exact node IDs. History comes from finished, earlier runs for the same repository. Risk uses `(failed runs + 1) / (observed runs + 2)`. The default is 0.5 with stable node-ID tie breaking. New and renamed IDs start cold. Removed IDs stay in historical evidence.
- Duration is the median of earlier observed pytest setup, call and teardown seconds per candidate, including retries when observed. Tests without applicable timing use a configurable one-second planning estimate. Skips and expected failures supply coverage evidence. Missing and interrupted tests supply no success label. Time budgets apply to estimates for the selected group and have microsecond granularity. The wall-clock timeout applies per invocation.
- Use dedicated pytest `testpaths`, collection hooks and environment configuration. M8 overrides pytest `addopts` and `PYTEST_ADDOPTS` so flags such as `--exitfirst`, selective `-k` or parallel execution cannot quietly truncate or reorder validation. The integration runs serially and uses ordinary repository pytest fixtures and plugins. Suites that require collection flags or global test ordering can use their normal full-suite job while validating compatibility.

`manifest.json`, `plan.json`, `plan.csv`, `run.json` and `execution.json` provide the prospective plan and observed result. Phase JSONL supplies exact order, outcomes, reasons for absent coverage, and measured timings. Raw pytest logs can include repository-specific test output. Keep these files in ignored or operator-controlled locations.

## CI and packaging

[Regression workflow](.github/workflows/ci.yml) runs locked Python and npm installs, Python tests, a pytest integration smoke, independent demo generation, lint, TypeScript, a production build, and Chromium tests. [Reusable workflow](.github/workflows/prioritized-pytest.yml) uses the caller's locked pytest environment. Set both pins below to the same published integration commit. With `persist-history: true`, trusted default-branch pushes store structured test history for subsequent runs. GitHub cache readers may see cached node IDs, timing and outcomes. Enable this setting only when those fields can be shared with the repository's CI audience.

```yaml
name: Project pytest
on: [push, pull_request]
permissions:
  contents: read
jobs:
  pytest:
    uses: OWNER/ParikshakAI/.github/workflows/prioritized-pytest.yml@FULL_COMMIT_SHA
    with:
      engine-repository: OWNER/ParikshakAI
      engine-ref: FULL_COMMIT_SHA
      mode: fast-feedback
      selected-count: 20
      persist-history: true
```

The workflows document the upstream release beside each full action SHA. Update both together after checking the upstream release and rerunning actionlint. Hosted CI execution requires a published checkout. [Checkout releases](https://github.com/actions/checkout/releases) · [Setup uv releases](https://github.com/astral-sh/setup-uv/releases) · [Setup Node releases](https://github.com/actions/setup-node/releases) · [Cache releases](https://github.com/actions/cache/releases)

Docker requires a supported Ubuntu release, Docker Engine with its CLI, the Buildx plugin, Docker Compose v2, and permission to access the daemon. Follow Docker's Ubuntu instructions for `docker-ce`, `docker-ce-cli`, `containerd.io`, `docker-buildx-plugin`, and `docker-compose-plugin`. Verify `docker version`, `docker buildx version` and `docker compose version` before building. Image and dependency downloads are required for the first build. [Docker Engine on Ubuntu](https://docs.docker.com/engine/install/ubuntu/) · [Compose plugin](https://docs.docker.com/compose/install/linux/)

```bash
docker compose config
docker compose up --build --wait
curl -fsS http://127.0.0.1:8000/api/v1/health/ready
curl -fsS http://127.0.0.1:5173/api/v1/demo
docker compose --profile tracking up --build --wait
curl -fsS http://127.0.0.1:5000/health
docker compose --profile tracking down
```

Compose serves the built dashboard and an HTTP proxy on port 5173, FastAPI on port 8000, and optional MLflow on port 5000. Published ports bind to localhost. The backend generates fixture evidence in a named volume shared with MLflow. The volume contains the local schedule and tracking databases and the generated JSON artifacts. The build context allowlist excludes datasets, model bundles, repository metadata, credentials and local environments.

## Reproduce the industrial benchmark

ABB Robotics Norway supplied the industrial inputs. `config/abb.toml` pins both upstream CSVs by revision, byte count and SHA-256. Restore verified local files from DVC if available, or run the pinned fetch. Keep industrial exports, derived records and model artifacts local while separate ABB data redistribution terms remain unconfirmed. The generated offline fixture is independent of those files. [Pinned upstream source](https://github.com/yourkevin/atcs-data/tree/85bae8b6dd58ef7d49c4c15690ba628a5187d4f7) · [Provenance and licensing review](PROGRESS.md#2026-12-11--m4-complete)

In a separate checkout prepared for industrial reproduction, run the original five-stage recipe. It fits the recorded configurations, then evaluates and schedules the frozen chronological cohorts. The output trees are under `data/m4-reproduction/`. The original M2/M3 paths and registry aliases can be verified separately using the matching frozen artifacts.

```bash
export UV_CACHE_DIR=.uv-cache DVC_NO_ANALYTICS=1
uv sync --locked
uv run --locked parikshakai fetch paintcontrol iofrol
uv run --locked dvc dag
uv run --locked dvc repro
uv run --locked dvc status
```

M8 observes full-feedback, repository-local cohorts. Phase timings depend on fixture lifetime, scheduling order and host load. The controlled failure shows that earlier history can change order. The all-passing real cohorts supply runtime and coverage evidence. Any evaluation of predictive effectiveness needs further prospective runs with natural failures, comparable baselines and a declared evaluation window.

If you also have the trusted frozen reference directory, compare regenerated predictions, metrics, and scheduling decisions with the preserved originals:

```bash
uv run --locked python scripts/compare-frozen.py /path/to/original/data data/m4-reproduction
```

Use operator-owned DVC checkouts, caches and model stores. The locked DVC stack includes Python dependencies with open security advisories. The release audit records the affected versions and scope.
