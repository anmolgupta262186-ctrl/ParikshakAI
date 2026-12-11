import { defineConfig, devices } from '@playwright/test'
import { fileURLToPath } from 'node:url'

const repo = fileURLToPath(new URL('../', import.meta.url))
const apiPort = Number(process.env.PLAYWRIGHT_API_PORT ?? 18000)
const missingPort = Number(process.env.PLAYWRIGHT_MISSING_PORT ?? 18001)
const uiPort = Number(process.env.PLAYWRIGHT_UI_PORT ?? 15173)
const ui = `http://127.0.0.1:${uiPort}`
const api = `http://127.0.0.1:${apiPort}/api/v1`
const missing = `http://127.0.0.1:${missingPort}/api/v1`
const executablePath = process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH
const commonEnv = {
  UV_CACHE_DIR: process.env.UV_CACHE_DIR ?? '.uv-cache',
  PARIKSHAK_ORIGINS: ui,
  PARIKSHAK_DATABASE: 'data/m56-verification/playwright-schedules.db',
  MLFLOW_DISABLE_AGENT_HINT: '1',
  MLFLOW_DISABLE_TELEMETRY: '1',
}

export default defineConfig({
  testDir: './tests',
  fullyParallel: false,
  workers: 1,
  reporter: 'list',
  use: {
    ...devices['Desktop Chrome'],
    baseURL: ui,
    launchOptions: executablePath ? { executablePath } : undefined,
    trace: 'retain-on-failure',
  },
  webServer: [
    {
      command: `uv run --locked uvicorn parikshakai.api.app:create_app --factory --host 127.0.0.1 --port ${apiPort}`,
      cwd: repo, env: commonEnv, url: `${api}/health/live`, timeout: 60_000,
    },
    {
      command: `uv run --locked uvicorn parikshakai.api.app:create_app --factory --host 127.0.0.1 --port ${missingPort}`,
      cwd: repo,
      env: {
        ...commonEnv,
        PARIKSHAK_M2: 'data/m56-verification/missing-m2',
        PARIKSHAK_M3: 'data/m56-verification/missing-m3',
        PARIKSHAK_TRACKING_URI: 'sqlite:///data/m56-verification/missing-tracking.db',
      },
      url: `${missing}/health/live`, timeout: 60_000,
    },
    {
      command: `npm run dev -- --port ${uiPort}`,
      env: { VITE_API_URL: api }, url: ui, timeout: 60_000,
    },
  ],
})
