import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useApi } from '../api'
import type { Config } from '../contracts'
import { DataState, Notice, PageHeading, Panel, Table, decimal, humanize } from '../ui'
import Scheduler from './Scheduler'

type FixtureTest = {
  node_id: string
  partition: string
  failure_probability: number
  estimated_seconds: number
  duration_source: string
  outcome: string
  actual_seconds: number | null
}

type Run = {
  name: string
  mode: string
  schedule_fingerprint: string
  execution_fingerprint: string
  cutoff: string
  eligible: number
  selected: number
  deferred: number
  completed: number
  exit_status: number
  first_failure_seconds: number
  discovery_seconds: number
  planning_seconds: number
  suite_seconds: number
  estimated_seconds: number
  actual_seconds: number
  tests: FixtureTest[]
  tracking: { run_id: string; model: string; version: string; alias: string; event: string } | null
}

type Evidence = { seed: number; fixture_sha256: string; runs: Run[] }
type View = 'overview' | 'scheduler' | 'benchmarks' | 'registry' | 'lineage' | 'monitoring'
const title: Record<View, string> = {
  overview: 'Overview', scheduler: 'Test Scheduler', benchmarks: 'Benchmark Explorer',
  registry: 'Model Registry', lineage: 'Data Lineage', monitoring: 'Monitoring',
}
const label = (run: Run) => run.name === 'cold' ? 'Cold start' : 'History informed'

function Benchmarks({ runs }: { runs: Run[] }) {
  const [choice, setChoice] = useState('informed')
  const active = runs.find((run) => run.name === choice) ?? runs[0]
  return <>
    <Panel title="Measured fixture runs" description="Each run completed the generated candidate manifest. The fixture contains a deliberate failure.">
      <Table label="Measured fixture runs" headers={[
        'Run', 'Selected', 'Deferred', 'Completed', 'Estimate (s)', 'Test phases (s)', 'Discovery (s)',
        'Planning (ms)', 'Suite wall (s)', 'First failure (s)', 'Exit',
      ]}>
        {runs.map((run) => <tr key={run.name}>
          <th scope="row">{label(run)}</th><td>{run.selected}</td><td>{run.deferred}</td><td>{run.completed} / {run.eligible}</td>
          <td>{decimal(run.estimated_seconds, 4)}</td><td>{decimal(run.actual_seconds, 4)}</td>
          <td>{decimal(run.discovery_seconds, 4)}</td><td>{decimal(run.planning_seconds * 1000, 3)}</td>
          <td>{decimal(run.suite_seconds, 4)}</td><td>{decimal(run.first_failure_seconds, 4)}</td><td>{run.exit_status}</td>
        </tr>)}
      </Table>
    </Panel>
    <Panel title="Fixture candidate outcomes">
      <label className="field compact"><span>Execution run</span>
        <select value={choice} onChange={(event) => setChoice(event.target.value)}>
          {runs.map((run) => <option key={run.name} value={run.name}>{label(run)}</option>)}
        </select>
      </label>
      <Table label="Fixture candidate outcomes" headers={['Node ID', 'Plan', 'Risk', 'Estimate (s)', 'Source', 'Outcome', 'Actual (s)']}>
        {active.tests.map((row) => <tr key={row.node_id}>
          <th scope="row">{row.node_id}</th><td>{humanize(row.partition)}</td><td>{decimal(row.failure_probability, 3)}</td>
          <td>{decimal(row.estimated_seconds, 4)}</td><td>{humanize(row.duration_source.replaceAll('-', ' '))}</td>
          <td>{humanize(row.outcome)}</td><td>{decimal(row.actual_seconds, 4)}</td>
        </tr>)}
      </Table>
    </Panel>
  </>
}

function Tracking({ runs }: { runs: Run[] }) {
  const config = useApi<Config>('/config')
  return <Panel title="Fixture experiment and baseline versions" description="MLflow records the measured runs and versions their JSON risk estimates."
    action={config.data && <a className="button secondary" href={config.data.mlflow_ui} target="_blank" rel="noreferrer">Open local MLflow</a>}>
    {runs.some((run) => run.tracking) ? <Table label="Fixture model versions"
      headers={['Run', 'Model', 'Version', 'Run ID', 'Alias update']}>
      {runs.map(({ tracking, ...run }) => tracking && <tr key={tracking.run_id}>
        <th scope="row">{run.name === 'cold' ? 'Cold start' : 'History informed'}</th><td>{tracking.model}</td>
        <td>{tracking.version}</td><td className="mono wrap-token">{tracking.run_id}</td><td>{tracking.alias}</td>
      </tr>)}
    </Table> : <Notice>MLflow tracking was disabled when the fixture ran.</Notice>}
  </Panel>
}

function DemoContent({ view, evidence }: { view: View; evidence: Evidence }) {
  const { runs } = evidence
  const informed = runs[1]
  if (view === 'scheduler') {
    const rows = informed.tests.map((row, index) =>
      [index + 1, row.node_id, row.failure_probability, Math.ceil(row.estimated_seconds * 1000)].join(','))
    return <Scheduler fixtureRows={rows.join('\n')} />
  }
  return <>
    <PageHeading title={title[view]} description="Generated pytest fixture with measured local outcomes." />
    {view === 'overview' && <Panel title="Offline demonstration" description={`Seed ${evidence.seed} generated ${informed.eligible} pytest candidates. Both runs completed every candidate, including the deliberate failure and a skip.`}>
      <div className="demo-overview">
        <dl className="result-stats">
          <div><dt>Runs recorded</dt><dd>{runs.length}</dd></div>
          <div><dt>Candidates per run</dt><dd>{informed.eligible}</dd></div>
          <div><dt>Completed in history-informed run</dt><dd>{informed.completed} / {informed.eligible}</dd></div>
        </dl>
        <div className="actions">
          <Link className="button primary" to="/scheduler">Open scheduler</Link>
          <Link className="button secondary" to="/benchmarks">Explore measured results</Link>
        </div>
      </div>
    </Panel>}
    {view === 'benchmarks' && <Benchmarks runs={runs} />}
    {view === 'registry' && <Tracking runs={runs} />}
    {view === 'monitoring' && <Panel title="Fixture lifecycle history" description="Coverage, outcomes and baseline version changes observed during the generated fixture runs.">
      <Table label="Fixture lifecycle history" headers={['Run', 'Cutoff (UTC)', 'Completed', 'Observed failures', 'Lifecycle event']}>
        {runs.map((run) => <tr key={run.name}><th scope="row">{label(run)}</th><td>{run.cutoff}</td>
          <td>{run.completed} / {run.eligible}</td><td>{run.tests.filter(({ outcome }) => ['failed', 'error'].includes(outcome)).length}</td>
          <td>{run.tracking ? `${run.tracking.event} · v${run.tracking.version}` : 'Recorded pytest execution'}</td>
        </tr>)}
      </Table>
    </Panel>}
    {view === 'lineage' && <Panel title="Fixture and execution fingerprints">
      <p className="mono wrap-token fingerprint">Fixture SHA-256 {evidence.fixture_sha256}</p>
      <Table label="Fixture execution fingerprints" headers={['Run', 'Pre-execution schedule', 'Execution record']}>
        {runs.map((run) => <tr key={run.name}><th scope="row">{label(run)}</th>
          <td className="mono wrap-token">{run.schedule_fingerprint}</td><td className="mono wrap-token">{run.execution_fingerprint}</td>
        </tr>)}
      </Table>
    </Panel>}
  </>
}

export default function Demo({ view }: { view: View }) {
  const evidence = useApi<Evidence>('/demo')
  return <DataState query={evidence} loading="Loading generated fixture evidence…">
    {(data) => <DemoContent view={view} evidence={data} />}
  </DataState>
}
