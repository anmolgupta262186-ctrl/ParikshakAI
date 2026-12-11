import { useState, type ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { datasetPath, useApi } from '../api'
import type { Dataset } from '../contracts'
import AdaptiveVersions from './AdaptiveVersions'
import { DataState, DatasetView, Notice, Pager, Panel, Table, decimal, humanize, integer, percent, strategyName } from '../ui'

interface Page<T> { items: T[]; total: number; offset: number; limit: number; status: string }
interface RecordOf<T> {
  id: number; strategy: string | null; namespace: string; origin: string; cutoff: number | null
  recorded_at: string; payload: T
}
interface Bounds { first_cycle: number; last_cycle: number; cycles: number; records: number }
interface Window {
  current: Bounds; reference: Bounds; model_version: string | null; alerts: string[]
  eligible: boolean; shifted_features: number
}
interface Metrics {
  cycles: number; records: number; failures: number; prevalence: number | null
  recall20: number | null; recall: Record<string, number | null>; average_precision: number | null
  brier_score: number | null; expected_calibration_error: number | null; roc_auc: number | null; apfd: number | null
}
interface DriftColumn {
  column: string; feature_type: string; status: string; score: number | null; threshold: number
  drift: boolean | null; reference_missing: number | null; current_missing: number | null
  reference_nonmissing: number; current_nonmissing: number; reference_invalid: number; current_invalid: number
  distribution: { bin: string; reference: number; current: number }[]; missingness_alert: boolean
}
interface Drift { current: Bounds; reference: Bounds; columns: DriftColumn[] }
interface Retraining { trigger: boolean; reasons: string[]; blockers: string[]; candidate_count: number; alerts: string[] }
interface Candidate {
  strategy: string; version: string | null; decision: string; reasons: string[]
  metrics?: Record<'candidate' | 'champion' | 'baseline', Metrics>
}
interface Lifecycle { action: string; source_version: string | null; target_version: string; status: string; reason: string }
interface Comparison {
  cohort: Bounds; results: Record<string, Metrics>
  policies: Record<string, { windows: number; triggers: number; rounds: number; estimator_fits: number; rejections: number;
    promotions: number; fit_seconds: number; alerts: Record<string, number>; changes: { from: string; to: string; cutoff: number; effective_cycle: number }[] }>
}

const labels: Record<string, string> = {
  frozen_validation_selected: 'Frozen validation-selected', frozen_smoothed: 'Frozen smoothed history',
  periodic: 'Periodic', triggered: 'Drift and performance triggered', local: 'Local',
  'exploratory-retrospective-replay': 'Exploratory retrospective replay',
  'synthetic-demonstration': 'Synthetic demonstration', 'local-lifecycle': 'Local lifecycle operation',
}
const label = (value: string | null) => value ? labels[value] ?? humanize(value) : '—'
const cycles = (bounds: Bounds) => `${bounds.first_cycle}–${bounds.last_cycle}`
const modelVersion = (version: string | null) => version === null ? '—' : `v${version}`
const list = (items: string[]) => items.length ? items.map(humanize).join(', ') : '—'
const path = (dataset: string, resource: string) => `${datasetPath(dataset)}/monitoring/${resource}`

function Distribution({ column }: { column: DriftColumn }) {
  return <details className="details">
    <summary>{column.distribution.length} bins</summary>
    <Table label={`${column.column} distribution`} headers={['Bin', 'Reference', 'Current']}>
      {column.distribution.map((bin) => <tr key={bin.bin}>
        <th scope="row">{bin.bin}</th>
        <td>{integer(bin.reference)} ({percent(bin.reference / column.reference_nonmissing)})</td>
        <td>{integer(bin.current)} ({percent(bin.current / column.current_nonmissing)})</td>
      </tr>)}
    </Table>
  </details>
}

function DriftDetails({ dataset }: { dataset: string }) {
  const query = useApi<Page<RecordOf<Drift>>>(path(dataset, 'drift?limit=40'))
  const [windowId, setWindow] = useState(0)
  return <Panel title="Feature and prediction drift" description="Jensen–Shannon distance on shared reference bins.">
    <DataState query={query}>{(page) => {
      const item = page.items.find((row) => row.id === windowId) ?? page.items[0]
      if (!item) return <Notice>No drift windows are available.</Notice>
      return <>
        <label className="field dataset-picker"><span>Drift window</span>
          <select value={item.id} onChange={(event) => setWindow(Number(event.target.value))}>
            {page.items.map((row) => <option value={row.id} key={row.id}>
              {label(row.strategy)} · cycles {cycles(row.payload.current)}
            </option>)}
          </select>
        </label>
        <p>Reference cycles {cycles(item.payload.reference)} ({integer(item.payload.reference.records)} executions).
          Current cycles {cycles(item.payload.current)} ({integer(item.payload.current.records)} executions).</p>
        <Table label="Feature drift" headers={['Feature', 'Type', 'Distance / threshold', 'Result', 'Missing ref. / current', 'Distribution']}>
          {item.payload.columns.map((column) => <tr key={column.column}>
            <th scope="row">{column.column === 'prediction' ? 'Prediction distribution' : humanize(column.column)}</th>
            <td>{humanize(column.feature_type)}</td><td>{decimal(column.score)} / {decimal(column.threshold)}</td>
            <td>{column.drift === null ? label(column.status) : column.drift ? 'Drift' : 'Within threshold'}
              {column.missingness_alert && <><br />Missingness alert</>}
              {Boolean(column.reference_invalid + column.current_invalid) && <><br />Invalid values present</>}</td>
            <td>{percent(column.reference_missing)} / {percent(column.current_missing)}</td>
            <td>{column.distribution.length ? <Distribution column={column} /> : '—'}</td>
          </tr>)}
        </Table>
      </>
    }}</DataState>
  </Panel>
}

function Performance({ dataset }: { dataset: string }) {
  const query = useApi<Page<RecordOf<Metrics>>>(path(dataset, 'performance?limit=40'))
  const [strategy, setStrategy] = useState('triggered')
  return <Panel title="Performance history" description="Post-cycle outcomes, ordered by completed cycle.">
    <DataState query={query}>{(page) => {
      const rows = page.items.filter((row) => row.strategy === strategy).reverse()
      if (!rows.length) return <Notice>No labeled monitoring windows are available.</Notice>
      return <>
        <label className="field dataset-picker"><span>Performance policy</span>
          <select value={strategy} onChange={(event) => setStrategy(event.target.value)}>
            <option value="triggered">Drift and performance triggered</option><option value="periodic">Periodic</option>
          </select>
        </label>
        <div className="monitoring-chart" aria-label="Recall, average precision and Brier score by completed cycle">
          <ResponsiveContainer width="100%" height={245} minWidth={240}>
            <LineChart data={rows.map((row) => ({ cycle: row.cutoff, ...row.payload }))}>
              <CartesianGrid stroke="var(--border)" strokeDasharray="3 3" />
              <XAxis dataKey="cycle" stroke="var(--muted)" /><YAxis domain={[0, 1]} stroke="var(--muted)" />
              <Tooltip contentStyle={{ background: 'var(--surface)', borderColor: 'var(--border)' }}
                formatter={(value) => typeof value === 'number' ? decimal(value) : value}
                labelFormatter={(cycle) => `Completed cycle ${cycle}`} />
              <Legend />
              <Line type="linear" dataKey="recall20" name="Recall at 20%" strokeWidth={2} stroke="var(--chart-sage)" isAnimationActive={false} />
              <Line type="linear" dataKey="average_precision" name="Average precision" strokeWidth={2} strokeDasharray="8 3" stroke="var(--chart-blue)" isAnimationActive={false} />
              <Line type="linear" dataKey="brier_score" name="Brier score" strokeWidth={2} strokeDasharray="2 3" stroke="var(--chart-terracotta)" isAnimationActive={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>
        <Table label="Performance by window" headers={['Cutoff', 'Executions', 'Failures', 'Prevalence', 'Recall at 20%', 'AP', 'ROC-AUC', 'Brier', 'ECE', 'APFD-style']}>
          {rows.map(({ id, cutoff, payload: m }) => <tr key={id}>
            <th scope="row">{cutoff}</th><td>{integer(m.records)}</td><td>{integer(m.failures)}</td><td>{percent(m.prevalence)}</td>
            <td>{percent(m.recall20)}</td><td>{decimal(m.average_precision)}</td><td>{decimal(m.roc_auc)}</td>
            <td>{decimal(m.brier_score)}</td><td>{decimal(m.expected_calibration_error)}</td><td>{decimal(m.apfd)}</td>
          </tr>)}
        </Table>
      </>
    }}</DataState>
  </Panel>
}

function History<T>({ dataset, title, description, resource, headers, row }: {
  dataset: string; title: string; description?: string; resource: string; headers: string[]; row: (entry: RecordOf<T>) => ReactNode
}) {
  const [offset, setOffset] = useState(0)
  const query = useApi<Page<RecordOf<T>>>(path(dataset, `${resource}?offset=${offset}&limit=10`))
  return <Panel title={title} description={description}><DataState query={query}>{(page) => page.items.length ? <>
    <Table label={title} headers={headers}>{page.items.map(row)}</Table>
    <Pager {...page} onChange={setOffset} />
  </> : <Notice>No records are available.</Notice>}</DataState></Panel>
}

function Benchmark({ dataset }: { dataset: string }) {
  const query = useApi<Page<RecordOf<Comparison>>>(path(dataset, 'comparison?limit=1'))
  return <Panel title="Adaptive versus frozen replay" description="Observed execution candidates with full feedback from earlier completed cycles.">
    <DataState query={query}>{(page) => {
      const item = page.items[0]
      if (!item) return <Notice>No completed adaptive replay is available.</Notice>
      return <>
        <p>{label(item.origin)} · cycles {cycles(item.payload.cohort)} · {item.namespace}</p>
        <Table label="Adaptive benchmark" headers={['Strategy', 'Recall 10%', 'Recall 20%', 'Recall 30%', 'Recall 50%', 'AP', 'Brier', 'APFD-style']}>
          {['frozen_validation_selected', 'frozen_smoothed', 'periodic', 'triggered'].map((key) => {
            const m = item.payload.results[key]
            return <tr key={key}><th scope="row">{label(key)}</th>
              {['10', '20', '30', '50'].map((budget) => <td key={budget}>{percent(m.recall[budget])}</td>)}
              <td>{decimal(m.average_precision)}</td><td>{decimal(m.brier_score)}</td><td>{decimal(m.apfd)}</td>
            </tr>
          })}
        </Table>
        <Table label="Adaptive policy activity" headers={['Policy', 'Windows', 'Alerts and counts', 'Triggers', 'Rounds', 'Estimator fits', 'Rejections', 'Promotions', 'Fit seconds']}>
          {Object.entries(item.payload.policies).map(([key, p]) => <tr key={key}>
            <th scope="row">{label(key)}</th><td>{p.windows}</td>
            <td>{Object.entries(p.alerts).map(([type, count]) => `${humanize(type)} (${count})`).join(', ') || '—'}</td>
            <td>{p.triggers}</td><td>{p.rounds}</td><td>{p.estimator_fits}</td><td>{p.rejections}</td>
            <td>{p.promotions}{p.changes.map((change) => <div key={change.cutoff}>
              {modelVersion(change.from)} → {modelVersion(change.to)} from cycle {change.effective_cycle}</div>)}</td>
            <td>{decimal(p.fit_seconds, 2)}</td>
          </tr>)}
        </Table>
      </>
    }}</DataState>
  </Panel>
}

function Dashboard({ dataset }: { dataset: string }) {
  const overview = useApi<Page<RecordOf<Window>>>(path(dataset, 'summary?limit=2'))
  return <>
    <Panel title="Monitoring status" action={<Link to="/registry" className="button secondary">Model Registry</Link>}>
      <DataState query={overview}>{(page) => page.items.length ? <>
        <p>{label(page.items[0].origin)} · {page.items[0].namespace}</p>
        <Table label="Latest monitoring windows" headers={['Policy', 'Observed cycles', 'Executions', 'Champion', 'Alert signals']}>
          {page.items.map(({ id, strategy, payload: w }) => <tr key={id}>
            <th scope="row">{label(strategy)}</th><td>{cycles(w.current)}</td><td>{integer(w.current.records)}</td>
            <td>{modelVersion(w.model_version)}</td><td>{w.eligible ? list(w.alerts) : 'Insufficient window'}</td>
          </tr>)}
        </Table>
      </> : <Notice>No completed monitoring replay is available for this dataset.</Notice>}</DataState>
    </Panel>
    <Panel title="Active adaptive model versions"><AdaptiveVersions dataset={dataset} /></Panel>
    <DriftDetails dataset={dataset} />
    <Performance dataset={dataset} />
    <History<Retraining> dataset={dataset} title="Retraining timeline" resource="retraining"
      headers={['Cutoff', 'Policy', 'Decision', 'Reasons', 'Candidates']}
      row={({ id, cutoff, strategy, payload: r }) => <tr key={id}>
        <th scope="row">{cutoff}</th><td>{label(strategy)}</td><td>{r.trigger ? 'Triggered' : 'Skipped'}</td>
        <td>{list([...r.reasons, ...r.blockers])}</td><td>{r.candidate_count}</td>
      </tr>} />
    <History<Candidate> dataset={dataset} title="Candidate comparison" resource="candidates"
      description="¹ Results are shown in candidate, champion, and smoothed baseline order."
      headers={['Cutoff', 'Challenger', 'Version', '20% recall¹', 'AP¹', 'Brier¹', 'Decision and reasons']}
      row={({ id, cutoff, strategy, payload: c }) => <tr key={id}>
        <th scope="row">{cutoff}<br />{label(strategy)}</th><td>{strategyName(c.strategy)}</td><td>{modelVersion(c.version)}</td>
        <td>{[c.metrics?.candidate, c.metrics?.champion, c.metrics?.baseline].map((m) => percent(m?.recall20)).join(' / ')}</td>
        <td>{[c.metrics?.candidate, c.metrics?.champion, c.metrics?.baseline].map((m) => decimal(m?.average_precision)).join(' / ')}</td>
        <td>{[c.metrics?.candidate, c.metrics?.champion, c.metrics?.baseline].map((m) => decimal(m?.brier_score)).join(' / ')}</td>
        <td>{label(c.decision)}{c.reasons.length > 0 && <><br />{list(c.reasons)}</>}</td>
      </tr>} />
    <History<Lifecycle> dataset={dataset} title="Model lifecycle events" resource="lifecycle"
      headers={['Action', 'Scope', 'Cutoff', 'Source → target', 'Status', 'Reason', 'Recorded at']}
      row={({ id, origin, namespace, cutoff, recorded_at, payload: e }) => <tr key={id}>
        <th scope="row">{label(e.action)}</th><td>{label(origin)}<br />{namespace}</td><td>{cutoff ?? '—'}</td>
        <td>{modelVersion(e.source_version)} → {modelVersion(e.target_version)}</td><td>{label(e.status)}</td>
        <td>{e.reason}</td><td>{new Date(recorded_at).toLocaleString()}</td>
      </tr>} />
    <Benchmark dataset={dataset} />
  </>
}

export default function Monitoring() {
  const datasets = useApi<Dataset[]>('/datasets')
  const [params, setParams] = useSearchParams()
  const selected = params.get('dataset') ?? ''
  const dataset = datasets.data?.some((item) => item.key === selected) ? selected : ''
  return <DatasetView datasets={datasets} dataset={dataset} onChange={(key) => setParams({ dataset: key })}
    title="Monitoring" description="Chronological drift, model performance, retraining and lifecycle evidence.">
    {(key) => <Dashboard key={key} dataset={key} />}
  </DatasetView>
}
