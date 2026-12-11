# ParikshakAI

Adaptive Test Prioritization & Optimization Engine. The local dashboard explores frozen ABB model and scheduler benchmarks, replays observed holdout cycles, and schedules custom candidate lists. Setup assumes the repository's existing M0–M4 artifacts.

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

Playwright starts loopback-only FastAPI and Vite instances. It uses the existing frozen artifacts and a separate ignored schedule database at `data/m56-verification/playwright-schedules.db`. You can use installed Chrome or download Playwright's Chromium into your user cache.

```bash
PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/google-chrome npm --prefix frontend run test:e2e
# Or install the managed browser once, then run without the executable override
npm --prefix frontend exec -- playwright install chromium
npm --prefix frontend run test:e2e
```

Browser test ports default to 15173, 18000 and 18001. Override them with `PLAYWRIGHT_UI_PORT`, `PLAYWRIGHT_API_PORT` and `PLAYWRIGHT_MISSING_PORT`. To preview the production build on the same allowed frontend origin, stop Vite dev and use `npm --prefix frontend run preview -- --port 5173`.

[API and architecture](ARCHITECTURE.md#m5-local-api) · [Milestones](PLANS.md) · [Measurements and limitations](PROGRESS.md)
