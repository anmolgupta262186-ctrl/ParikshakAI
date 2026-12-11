import { expect, test, type Page } from '@playwright/test'
import { readFile } from 'node:fs/promises'
import type { Dataset, Experiment, Models, ScheduleResult } from '../src/contracts'

const primary = `http://127.0.0.1:${process.env.PLAYWRIGHT_API_PORT ?? 18000}/api/v1`
const missing = `http://127.0.0.1:${process.env.PLAYWRIGHT_MISSING_PORT ?? 18001}/api/v1`

async function historical(page: Page) {
  await page.goto('/scheduler')
  const cycle = page.getByRole('combobox', { name: 'CI cycle', exact: true })
  await expect(cycle.locator('option').nth(1)).toBeAttached()
  await cycle.selectOption({ index: 1 })
}

async function custom(page: Page) {
  await page.goto('/scheduler')
  await page.getByRole('button', { name: 'Custom candidates' }).click()
  await page.getByLabel('Candidate rows').fill('101,risky,0.9,5\n102,medium,0.6,3\n103,smoke,0.5,2')
}

test('overview renders backend totals and recorded readiness', async ({ page, request }) => {
  const datasets = await (await request.get(`${primary}/datasets`)).json() as Dataset[]
  const experiments = await (await request.get(`${primary}/tracking/experiments`)).json() as Experiment[]
  const executionTotal = datasets.reduce((sum, row) => sum + (row.executions ?? 0), 0)
  const runTotal = experiments.reduce((sum, row) => sum + row.historical_runs, 0)
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'Overview' })).toBeVisible()
  await expect(page.getByText(executionTotal.toLocaleString('en-US'), { exact: true })).toBeVisible()
  await expect(page.getByText(runTotal.toLocaleString('en-US'), { exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: 'System ready' })).toBeVisible()
  await expect(page.getByRole('table', { name: 'Retrospective benchmark highlights' })).toContainText(datasets[0].name)
  await expect(page.getByRole('heading', { name: 'Pipeline stages' })).toBeVisible()
})

test('historical replay sends the chosen dataset, cycle and budget through FastAPI', async ({ page }) => {
  await historical(page)
  await page.getByRole('combobox', { name: 'Dataset', exact: true }).selectOption('iofrol')
  await expect(page.getByRole('combobox', { name: 'CI cycle', exact: true }).locator('option').nth(1)).toBeAttached()
  await page.getByRole('combobox', { name: 'CI cycle', exact: true }).selectOption({ index: 1 })
  await page.getByLabel('Prediction strategy').selectOption('logistic')
  await page.getByLabel('Budget limit').fill('2')
  const responsePromise = page.waitForResponse((res) => res.url() === `${primary}/schedules` && res.request().method() === 'POST')
  await page.getByRole('button', { name: 'Generate schedule' }).click()
  const response = await responsePromise
  expect(response.ok()).toBeTruthy()
  const result = await response.json() as ScheduleResult
  expect(result.dataset).toBe('iofrol')
  expect(result.strategy).toBe('logistic')
  expect(result.selected.length).toBe(2)
  await expect(page.getByRole('table', { name: 'Selected execution order' }).locator('tbody tr')).toHaveCount(2)
  await expect(page.getByRole('heading', { name: 'Retrospective evaluation' })).toBeVisible()
  const pending = page.waitForEvent('download')
  await page.getByRole('button', { name: 'Export JSON' }).click()
  const downloaded = await pending
  expect(JSON.parse(await readFile(await downloaded.path(), 'utf8'))).toEqual(result)
  await page.getByLabel('Budget limit').fill('4')
  await page.getByRole('button', { name: 'Generate schedule' }).click()
  await expect(page.getByRole('table', { name: 'Selected execution order' }).locator('tbody tr')).toHaveCount(4)
  await page.getByRole('button', { name: 'Deferred', exact: true }).click()
  await expect(page.getByRole('table', { name: 'Deferred executions' })).toBeVisible()
})

test('custom cost optimization, saved results, and both downloads', async ({ page }) => {
  await custom(page)
  await page.getByLabel('Budget type').selectOption('cost')
  await page.getByLabel('Budget limit').fill('5')
  await page.getByLabel('Selection method').selectOption('knapsack')
  await page.getByLabel('Ordering method').selectOption('shortest')
  await page.getByLabel('Save locally').check()
  await page.getByRole('button', { name: 'Generate schedule' }).click()
  const selected = page.getByRole('table', { name: 'Selected execution order' })
  await expect(selected.locator('tbody tr').first()).toContainText('103')
  await expect(selected.locator('tbody tr').nth(1)).toContainText('102')
  await expect(page.getByRole('heading', { name: 'Retrospective evaluation' })).toHaveCount(0)
  for (const format of ['CSV', 'JSON']) {
    const pending = page.waitForEvent('download')
    await page.getByRole('button', { name: `Export ${format}` }).click()
    const file = await pending
    expect(file.suggestedFilename()).toBe(`schedule.${format.toLowerCase()}`)
    expect(await file.failure()).toBeNull()
  }
  const history = page.getByRole('table', { name: 'Saved schedules' })
  await expect(history).toBeVisible()
  await history.getByRole('button', { name: 'View', exact: true }).first().click()
  await expect(page.getByRole('heading', { name: 'Schedule result' })).toHaveCount(2)
  await history.getByRole('button', { name: 'Delete saved schedule' }).first().click()
  await expect(page.getByRole('heading', { name: 'Schedule result' })).toHaveCount(1)
})

test('mandatory candidates produce a conflict for insufficient budget and are kept when feasible', async ({ page }) => {
  await custom(page)
  await page.getByLabel('Mandatory execution IDs').fill('102,103')
  await page.getByLabel('Budget limit').fill('1')
  await page.getByRole('button', { name: 'Generate schedule' }).click()
  await expect(page.getByRole('alert')).toContainText('mandatory requirements exceed count budget')
  await page.getByLabel('Budget limit').fill('2')
  await page.getByRole('button', { name: 'Generate schedule' }).click()
  const selected = page.getByRole('table', { name: 'Selected execution order' })
  await expect(selected.getByText('102', { exact: true })).toBeVisible()
  await expect(selected.getByText('103', { exact: true })).toBeVisible()
  await expect(selected.getByText('101', { exact: true })).toHaveCount(0)
  await page.getByLabel('Mandatory execution IDs').fill('bad')
  await page.getByRole('button', { name: 'Generate schedule' }).click()
  await expect(page.getByRole('alert')).toContainText('Mandatory ID must be a nonnegative integer')
})

test('benchmark comparison, dataset switching and case-cycle sensitivity', async ({ page, request }) => {
  await page.goto('/benchmarks')
  const table = page.getByRole('table', { name: 'Model comparison' })
  await expect(table.getByText('Smoothed history')).toBeVisible()
  await expect(table.getByText('XGBoost tuned')).toBeVisible()
  await expect(page.getByRole('img', { name: /Line chart of pooled failure recall/ })).toBeVisible()
  await page.getByRole('combobox', { name: 'Dataset', exact: true }).selectOption('iofrol')
  const models = await (await request.get(`${primary}/datasets/iofrol/models`)).json() as Models
  const baseline = models.strategies.find((item) => item.strategy === 'smoothed')
  await expect(table.getByRole('row').filter({ hasText: 'Smoothed history' }))
    .toContainText(baseline!.holdout.average_precision!.toFixed(3))
  await page.getByRole('button', { name: 'Case-cycle sensitivity' }).click()
  await expect(page.getByText('Case-cycle sensitivity groups', { exact: false })).toBeVisible()
  await expect(page.getByRole('table', { name: 'Synthetic scheduler scalability' })).toBeVisible()
  await expect(page.getByRole('table', { name: 'Random baseline variability' })).toBeVisible()
  await page.getByRole('combobox', { name: 'Random baseline metric' }).selectOption('macro_apfd_style')
  await expect(page.getByRole('table', { name: 'Random baseline variability' })).toContainText('Full order')
  await page.getByLabel('Strategy filter').selectOption('smoothed')
  await expect(page.getByRole('table', { name: 'Per-cycle replay' }).locator('tbody tr').first()).toContainText('Smoothed history')
  await page.getByRole('button', { name: 'Next page', exact: true }).click()
  await expect(page.getByText(/^21–40 of /)).toBeVisible()
})

test('registry navigation surfaces stored aliases, runs and fingerprints', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('link', { name: 'Model Registry', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Model Registry', exact: true })).toBeVisible()
  await expect(page.getByText('validation-selected', { exact: true })).toHaveCount(2)
  await expect(page.getByText('historical-reference', { exact: true })).toHaveCount(2)
  await expect(page.getByRole('link', { name: 'Open local MLflow' })).toHaveAttribute('href', /^http:\/\/(127\.0\.0\.1|localhost):/)
  await page.getByRole('button', { name: 'View runs' }).first().click()
  await expect(page.getByRole('table', { name: 'Historical experiment runs' })).toBeVisible()
  await page.getByRole('button', { name: 'Inspect run' }).first().click()
  await expect(page.getByRole('table', { name: 'Core evaluation metrics' })).toBeVisible()
  await page.getByText(/Parameters and fingerprints \(/).click()
  await expect(page.getByRole('table', { name: 'Run parameters' }).getByText('source_sha256')).toBeVisible()
})

test('data lineage shows split boundaries, the feature contract and DVC reproduction', async ({ page }) => {
  await page.goto('/lineage')
  await expect(page.getByRole('table', { name: 'Chronological partitions' }).getByText('Holdout')).toBeVisible()
  await expect(page.getByRole('table', { name: 'Ordered feature contract' }).getByText('historical_failure_rate')).toBeVisible()
  await expect(page.getByRole('table', { name: 'Pipeline dependencies' }).locator('tbody tr')).toHaveCount(5)
  await expect(page.getByRole('table', { name: 'Recorded reproduction results' }).locator('tbody tr')).toHaveCount(2)
  await page.getByRole('combobox', { name: 'Dataset', exact: true }).selectOption('iofrol')
  await expect(page.getByRole('link', { name: 'iofrol.csv' })).toBeVisible()
})

test('missing artifacts and MLflow failures surface real degraded API responses', async ({ page }) => {
  await page.route(`${primary}/**`, async (route) => {
    const response = await route.fetch({ url: route.request().url().replace(primary, missing) })
    await route.fulfill({ response })
  })
  await page.goto('/benchmarks')
  await expect(page.getByRole('button', { name: 'Artifacts unavailable' })).toBeVisible()
  await expect(page.getByRole('alert').filter({ hasText: 'A required local artifact is missing or inconsistent' }).first()).toBeVisible()
  await page.getByRole('link', { name: 'Model Registry', exact: true }).click()
  await expect(page.getByRole('alert').filter({ hasText: 'Local MLflow metadata is unavailable' }).first()).toBeVisible()
  await page.getByRole('link', { name: 'Data Lineage', exact: true }).click()
  await expect(page.getByRole('table', { name: 'Pipeline dependencies' })).toBeVisible()
})

test('connection error can be retried and responsive navigation stays usable', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  const abort = (route: import('@playwright/test').Route) => route.abort()
  await page.route(`${primary}/datasets`, abort)
  await page.goto('/')
  await expect(page.getByRole('alert').filter({ hasText: 'Cannot reach the local API' }).first()).toBeVisible()
  await page.unroute(`${primary}/datasets`, abort)
  await page.getByRole('alert').filter({ hasText: 'Cannot reach the local API' }).first().getByRole('button', { name: 'Retry' }).click()
  await expect(page.getByRole('table', { name: 'Retrospective benchmark highlights' })).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBeTruthy()
  await expect(page.getByRole('navigation', { name: 'Primary navigation' })).toBeHidden()
  await page.getByRole('button', { name: 'Open menu' }).click()
  await page.keyboard.press('Escape')
  await expect(page.getByRole('button', { name: 'Open menu' })).toBeFocused()
  await page.getByRole('button', { name: 'Open menu' }).click()
  await page.getByRole('link', { name: 'Monitoring', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Monitoring', exact: true })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Monitoring status' })).toBeVisible()
  await expect(page.getByRole('navigation', { name: 'Primary navigation' })).toBeHidden()
})


test('monitoring shows replay evidence and navigates through the adaptive registry', async ({ page, request }) => {
  await page.goto('/monitoring')
  await expect(page.getByRole('table', { name: 'Latest monitoring windows' })).toBeVisible()
  await expect(page.getByText('Exploratory retrospective replay').first()).toBeVisible()
  const drift = page.getByRole('table', { name: 'Feature drift', exact: true })
  await expect(drift.getByRole('rowheader', { name: 'Prediction distribution' })).toBeVisible()
  await drift.getByText(/bins$/).first().click()
  await expect(drift.locator('details[open] table')).toBeVisible()
  await expect(page.getByRole('table', { name: 'Performance by window' })).toBeVisible()
  await expect(page.getByRole('table', { name: 'Retraining timeline' })).toBeVisible()
  await expect(page.getByRole('table', { name: 'Candidate comparison' })).toBeVisible()
  await expect(page.getByRole('table', { name: 'Model lifecycle events' })).toContainText('Initialize')
  const dataset = await page.getByRole('combobox', { name: 'Dataset', exact: true }).inputValue()
  const response = await request.get(`${primary}/datasets/${dataset}/monitoring/comparison?limit=1`)
  const benchmark = (await response.json()).items[0].payload
  const benchmarkTable = page.getByRole('table', { name: 'Adaptive benchmark' })
  await expect(benchmarkTable.getByRole('row', { name: /Frozen smoothed history/ }))
    .toContainText(`${(benchmark.results.frozen_smoothed.recall['20'] * 100).toFixed(1)}%`)
  await page.getByRole('combobox', { name: 'Dataset', exact: true }).selectOption('iofrol')
  const versions = page.getByRole('table', { name: 'Active adaptive versions' })
  await expect(versions).toContainText('parikshakai-iofrol-m7-')
  await expect(versions.getByText('Resolved', { exact: true })).toHaveCount(2)
  await page.getByRole('link', { name: 'Model Registry', exact: true }).last().click()
  await expect(page.getByText('validation-selected', { exact: true })).toHaveCount(2)
  await expect(page.getByRole('table', { name: 'Active adaptive versions' }).first()).toContainText('adaptive-champion')
  await page.getByRole('link', { name: 'View model lifecycle' }).first().click()
  await expect(page.getByRole('heading', { name: 'Model lifecycle events' })).toBeVisible()
})

test('monitoring handles missing local records independently of navigation', async ({ page }) => {
  await page.route(`${primary}/**`, async (route) => {
    const response = await route.fetch({ url: route.request().url().replace(primary, missing) })
    await route.fulfill({ response })
  })
  await page.goto('/monitoring')
  await expect(page.getByText('No completed monitoring replay is available for this dataset.')).toBeVisible()
  await expect(page.getByText('No active adaptive model is recorded for this dataset.')).toBeVisible()
  await expect(page.getByText('No completed adaptive replay is available.')).toBeVisible()
})
