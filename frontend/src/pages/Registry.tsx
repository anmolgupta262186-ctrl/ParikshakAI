import { ExternalLink } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import AdaptiveVersions from './AdaptiveVersions'
import { useApi } from '../api'
import type { Config, Dataset, Experiment, ModelVersion, RunDetail, RunList } from '../contracts'
import { DataState, Notice, PageHeading, Panel, Table, decimal, humanize, integer, strategyName } from '../ui'

function RunMetrics({ id }: { id: string }) {
  const query = useApi<RunDetail>(`/tracking/runs/${encodeURIComponent(id)}`)
  return <Panel title="Run metrics and parameters" description={query.data ? `${query.data.name} · ${id}` : undefined}>
    <DataState query={query}>{(run) => <>
      <Table label="Core evaluation metrics" headers={['Metric', 'Validation selection', 'Holdout']}>
        {['average_precision', 'roc_auc', 'brier_score', 'precision', 'recall', 'f1', 'balanced_accuracy'].map((key) =>
          <tr key={key}><th scope="row">{humanize(key)}</th>
            <td>{decimal(run.metrics[`validation_selection.${key}`])}</td>
            <td>{decimal(run.metrics[`holdout.${key}`])}</td></tr>)}
      </Table>
      <details className="details"><summary>Parameters and fingerprints ({Object.keys(run.parameters).length})</summary>
        <Table label="Run parameters" headers={['Parameter', 'Recorded value']}>
          {Object.entries(run.parameters).sort(([a], [b]) => a.localeCompare(b)).map(([key, value]) =>
            <tr key={key}><th scope="row" className="mono">{key}</th><td className="mono wrap-token">{value}</td></tr>)}
        </Table>
      </details>
      <details className="details"><summary>All recorded metrics ({Object.keys(run.metrics).length})</summary>
        <Table label="All recorded metrics" headers={['Metric', 'Recorded value']}>
          {Object.entries(run.metrics).sort(([a], [b]) => a.localeCompare(b)).map(([key, value]) =>
            <tr key={key}><th scope="row" className="mono wrap-token">{key}</th><td>{value.toPrecision(6)}</td></tr>)}
        </Table>
      </details>
    </>}</DataState>
  </Panel>
}

function ExperimentRuns({ experiment, onRun }: { experiment: Experiment; onRun: (id: string) => void }) {
  const [tokens, setTokens] = useState<string[]>([])
  const token = tokens.at(-1)
  const query = useApi<RunList>(`/tracking/experiments/${experiment.id}/runs?limit=25`
    + (token ? `&token=${encodeURIComponent(token)}` : ''))
  return <Panel title={experiment.name} description="Imported historical strategy runs">
    <DataState query={query}>{(page) => page.items.length ? <>
      <Table label="Historical experiment runs" headers={['Strategy', 'Run ID', 'Status', 'Action']}>
        {page.items.map((run) => <tr key={run.id}><th scope="row">{strategyName(run.tags.strategy || run.name)}</th>
          <td className="mono wrap-token">{run.id}</td><td>{humanize(run.status.toLowerCase())}</td>
          <td><button className="button secondary" onClick={() => onRun(run.id)}>Inspect run</button></td></tr>)}
      </Table>
      {(tokens.length > 0 || page.next_token) && <div className="pager">
        <button className="button secondary" disabled={!tokens.length} onClick={() => setTokens(tokens.slice(0, -1))}>Previous</button>
        <button className="button secondary" disabled={!page.next_token}
          onClick={() => { if (page.next_token) setTokens([...tokens, page.next_token]) }}>Next</button>
      </div>}
    </> : <Notice>No historical runs in this experiment.</Notice>}</DataState>
  </Panel>
}

function Versions({ dataset, onRun }: { dataset: Dataset; onRun: (id: string) => void }) {
  const query = useApi<ModelVersion[]>(`/registry/${encodeURIComponent(dataset.key)}/versions`)
  return <Panel title={`${dataset.name} model versions`} description="Frozen aliases and original model lineage.">
    <DataState query={query}>{(versions) => versions.length ? <div className="version-grid">
      {[...versions].sort((a, b) => Number(a.version) - Number(b.version)).map((version) =>
        <article className="version-card" key={version.version}>
          <div className="flex items-start justify-between gap-3">
            <div><h3>{strategyName(version.tags.strategy || version.name)}</h3>
              <p className="mono muted">{version.name} · v{version.version}</p></div>
            <button className="button secondary" onClick={() => onRun(version.run_id)}>Inspect run</button>
          </div>
          <div className="actions">{version.aliases.map((alias) => <span className="tag" key={alias}>{alias}</span>)}</div>
          <dl className="key-values">
            <div><dt>Status</dt><dd>{humanize(version.status.toLowerCase())}</dd></div>
            <div><dt>Original M2 run</dt><dd className="mono">{version.tags.m2_run_id ?? '—'}</dd></div>
            <div><dt>Dataset SHA-256</dt><dd className="mono wrap-token">{version.tags.source_sha256 ?? '—'}</dd></div>
            <div><dt>Model bundle SHA-256</dt><dd className="mono wrap-token">{version.tags.bundle_sha256 ?? '—'}</dd></div>
          </dl>
        </article>)}
    </div> : <Notice>No model versions are registered for this dataset.</Notice>}</DataState>
  </Panel>
}

export default function Registry() {
  const datasets = useApi<Dataset[]>('/datasets')
  const config = useApi<Config>('/config')
  const experiments = useApi<Experiment[]>('/tracking/experiments')
  const [experimentId, setExperiment] = useState('')
  const [run, setRun] = useState('')
  const selected = experiments.data?.find((item) => item.id === experimentId)
  return <>
    <PageHeading title="Model Registry" description="Inspect recorded MLflow experiments, frozen versions, and their dataset and model fingerprints."
      action={config.data && <a href={config.data.mlflow_ui} className="button secondary" target="_blank" rel="noreferrer">
        Open local MLflow <ExternalLink size={15} />
      </a>} />
    <Panel title="Experiments" description="Historical runs grouped by MLflow experiment.">
      <DataState query={experiments}>{(items) => items.length
        ? <Table label="MLflow experiments" headers={['Experiment', 'ID', 'Historical runs', 'Action']}>
          {items.map((item) => <tr key={item.id}><th scope="row">{item.name}</th><td>{item.id}</td><td>{integer(item.historical_runs)}</td>
            <td><button className="button secondary" onClick={() => setExperiment(item.id)}>View runs</button></td></tr>)}
        </Table> : <Notice>No MLflow experiments are present.</Notice>}</DataState>
    </Panel>
    {selected && <ExperimentRuns key={selected.id} experiment={selected} onRun={setRun} />}
    {run && <RunMetrics key={run} id={run} />}
    <DataState query={datasets}>{(items) => items.length ? items.map((dataset) =>
      <div key={dataset.key}>
        <Versions dataset={dataset} onRun={setRun} />
        <Panel title={`${dataset.name} adaptive versions`}
          action={<Link className="button secondary" to={`/monitoring?dataset=${encodeURIComponent(dataset.key)}`}>View model lifecycle</Link>}>
          <AdaptiveVersions dataset={dataset.key} />
        </Panel>
      </div>) : <Notice>No datasets are configured.</Notice>}
    </DataState>
  </>
}
