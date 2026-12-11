import { ArrowRight, Check, Circle, Database, FlaskConical, GitFork, Layers, ListChecks, ShieldCheck } from 'lucide-react'
import { Link } from 'react-router-dom'
import { datasetPath, useApi, useApiGroup } from '../api'
import type { Dataset, Experiment, ModelVersion, Pipeline, Readiness, ReplaySummary } from '../contracts'
import { DataState, Notice, PageHeading, Panel, Table, humanize, integer, percent, strategyName } from '../ui'

function Highlights({ datasets }: { datasets: Dataset[] }) {
  const available = datasets.filter((dataset) => dataset.available)
  const reports = useApiGroup<ReplaySummary>(available.map(({ key }) => `${datasetPath(key)}/benchmarks`), available.length > 0)

  return <DataState query={reports} empty="Frozen benchmark reports are unavailable.">{(items) =>
    <Table label="Retrospective benchmark highlights" headers={['Dataset', 'Highest pooled recall', 'Count budget', 'Pooled recall', 'Failures detected']}>
      {items.map((summary, index) => {
        const partial = summary.budget_metrics.filter((row) => row.budget_percent < 100)
        const budget = Math.min(...partial.map((row) => row.budget_percent))
        const best = partial.filter((row) => row.budget_percent === budget)
          .sort((a, b) => (b.pooled_recall ?? -1) - (a.pooled_recall ?? -1))[0]
        return <tr key={available[index].key}>
          <th scope="row">{available[index].name}</th><td>{best ? strategyName(best.strategy) : '—'}</td>
          <td>{best ? `${best.budget_percent}%` : '—'}</td><td className="accent">{percent(best?.pooled_recall)}</td>
          <td>{best ? `${integer(best.detected)} / ${integer(best.failures)}` : '—'}</td>
        </tr>
      })}
    </Table>
  }</DataState>
}

function Stat({ label, value, icon: Icon }: {
  label: string; value: number | null | undefined; icon: typeof Database
}) {
  return <div className="stat-card">
    <span className="stat-icon"><Icon size={15} aria-hidden="true" /></span>
    <span>{label}</span><strong>{integer(value)}</strong>
  </div>
}

export default function Overview({ readiness }: {
  readiness: { data?: Readiness; error?: string; loading: boolean; retry: () => void }
}) {
  const datasets = useApi<Dataset[]>('/datasets')
  const experiments = useApi<Experiment[]>('/tracking/experiments')
  const pipeline = useApi<Pipeline>('/lineage/pipeline')
  const versions = useApiGroup<ModelVersion[]>(
    (datasets.data ?? []).map(({ key }) => `/registry/${encodeURIComponent(key)}/versions`),
    datasets.data !== undefined && datasets.data.length > 0,
  )
  const executionCount = datasets.data?.every((row) => row.executions !== null)
    ? datasets.data.reduce((sum, row) => sum + (row.executions ?? 0), 0) : null
  const cycleCount = datasets.data?.every((row) => row.cycles !== null)
    ? datasets.data.reduce((sum, row) => sum + (row.cycles ?? 0), 0) : null
  const registryError = experiments.error || versions.error
  const historicalRuns = experiments.data?.reduce((sum, item) => sum + item.historical_runs, 0)
  return <>
    <PageHeading title="Overview" description="Dataset coverage, frozen benchmark results, and local pipeline readiness."
      action={<Link className="button primary" to="/scheduler">Open scheduler <ArrowRight size={17} /></Link>} />
    {datasets.error && <Notice kind="error" retry={datasets.retry}>{datasets.error}</Notice>}
    <div className="stats-grid" aria-label="Workspace totals">
      <Stat label="Configured datasets" icon={Database} value={datasets.data?.length} />
      <Stat label="Execution records" icon={Layers} value={executionCount} />
      <Stat label="CI cycles" icon={GitFork} value={cycleCount} />
      <Stat label="MLflow experiments" icon={FlaskConical} value={experiments.data?.length} />
      <Stat label="Historical runs" icon={ListChecks} value={historicalRuns} />
      <Stat label="Registered versions" icon={ShieldCheck}
        value={versions.data?.reduce((sum, models) => sum + models.length, 0)} />
    </div>
    {registryError && <Notice kind="error" retry={() => { experiments.retry(); versions.retry() }}>{registryError}</Notice>}
    <Panel title="Benchmark highlights" description="Retrospective holdout replay at the smallest recorded partial execution-count budget."
      action={<Link className="text-link" to="/benchmarks">Explore benchmarks <ArrowRight size={14} /></Link>}>
      <DataState query={datasets}>{(items) => <Highlights datasets={items} />}</DataState>
    </Panel>
    <div className="split-grid">
      <Panel title="Pipeline stages" description="Recorded DVC reproduction"
        action={<Link className="text-link" to="/lineage">View lineage <ArrowRight size={14} /></Link>}>
        <DataState query={pipeline}>{(data) => data.stages.length
          ? <ol className="stage-strip">{data.stages.map(({ name, recorded }) =>
            <li key={name}><span className={recorded ? 'stage-ok' : ''}>
              {recorded ? <Check size={15} /> : <Circle size={14} />}
            </span><div><strong>{humanize(name)}</strong><small>{recorded ? 'Recorded' : 'Unrecorded'}</small></div></li>)}</ol>
          : <Notice>No stages are recorded.</Notice>}
        </DataState>
      </Panel>
      <Panel title="Dataset readiness" description="Frozen inputs and holdout fingerprints">
        <DataState query={readiness} loading="Validating frozen artifacts…">{(data) =>
          <ul className="readiness-list">{Object.entries(data.datasets).map(([key, state]) =>
            <li key={key}><span>{datasets.data?.find((item) => item.key === key)?.name ?? key}</span>
              <span className={`status-chip ${state === 'ready' ? 'success' : 'warning'}`}>
                <i aria-hidden="true" />{humanize(state)}
              </span></li>)}
          </ul>
        }</DataState>
      </Panel>
    </div>
  </>
}
