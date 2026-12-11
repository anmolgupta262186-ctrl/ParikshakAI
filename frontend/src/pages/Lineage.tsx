import { ArrowRight, Check, ExternalLink } from 'lucide-react'
import { useState } from 'react'
import { datasetPath, useApi } from '../api'
import type { Dataset, FeatureContract, Models, Pipeline, Quality } from '../contracts'
import { DataState, DatasetView, Notice, Panel, Table, humanize, integer } from '../ui'

function DatasetLineage({ dataset }: { dataset: string }) {
  const quality = useApi<Quality>(`${datasetPath(dataset)}/quality`)
  const models = useApi<Models>(`${datasetPath(dataset)}/models`)
  return <>
    <Panel title="Source and data quality" description="Pinned ABB Robotics Norway export and observed ingestion counts.">
      <DataState query={quality}>{(data) => <>
        <dl className="result-stats">
          <div><dt>Published records</dt><dd>{integer(data.source.published_records)}</dd></div>
          <div><dt>Observed raw records</dt><dd>{integer(data.raw_records)}</dd></div>
          <div><dt>Accepted executions</dt><dd>{integer(data.accepted_records)}</dd></div>
          <div><dt>Quarantined records</dt><dd>{integer(data.quarantined_records)}</dd></div>
          <div><dt>Published count delta</dt><dd>{integer(data.published_count_delta)}</dd></div>
        </dl>
        <dl className="key-values">
          <div><dt>Upstream file</dt><dd><a href={data.source.url} target="_blank" rel="noreferrer" className="text-link">
            {data.source.filename} <ExternalLink size={14} /></a></dd></div>
          <div><dt>Source revision</dt><dd className="mono wrap-token">{data.source.revision}</dd></div>
          <div><dt>Source SHA-256</dt><dd className="mono wrap-token">{data.source.sha256}</dd></div>
          <div><dt>Input size (bytes)</dt><dd>{integer(data.source.size_bytes)}</dd></div>
        </dl>
        <details className="details"><summary>Missing values by source field</summary>
          <Table label="Missing source values" headers={['Field', 'Missing records']}>
            {Object.entries(data.missing_values).map(([key, count]) => <tr key={key}><th scope="row">{key}</th><td>{integer(count)}</td></tr>)}
          </Table>
        </details>
      </>}</DataState>
    </Panel>
    <Panel title="Chronological partitions" description="Whole eligible cycles are assigned in order. The later validation cohort selects models and thresholds independently of holdout.">
      <DataState query={quality}>{(data) => {
        const sections = ['train', 'validation', 'holdout'].filter((key) => key in data.split.partitions)
        return sections.length ? <Table label="Chronological partitions" headers={['Partition', 'First cycle', 'Last cycle', 'Cycles', 'Executions', 'Failures']}>
          {sections.map((key) => {
            const part = data.split.partitions[key]
            return <tr key={key}><th scope="row">{humanize(key)}</th>
              <td>{integer(part.first_cycle)}</td><td>{integer(part.last_cycle)}</td><td>{integer(part.cycles)}</td>
              <td>{integer(part.records)}</td><td>{integer(part.failures)}</td></tr>
          })}
        </Table> : <Notice>No chronological partitions were assigned.</Notice>
      }}</DataState>
      <DataState query={models}>{(data) => <dl className="key-values">
        <div><dt>Normalized snapshot SHA-256</dt><dd className="mono wrap-token">{data.fingerprints.snapshot_sha256}</dd></div>
        <div><dt>Ordered feature export SHA-256</dt><dd className="mono wrap-token">{data.fingerprints.features_sha256}</dd></div>
      </dl>}</DataState>
    </Panel>
  </>
}

function Features() {
  const features = useApi<FeatureContract>('/features')
  return <Panel title="Feature availability and leakage safeguards"
    description="All model features use earlier eligible cycles for the same recurring test case.">
    <DataState query={features}>{(data) => <>
      <dl className="key-values">
        <div><dt>Contract</dt><dd className="mono">{data.version}</dd></div>
        <div><dt>Information cutoff</dt><dd>{data.cutoff}</dd></div>
        <div><dt>Excluded inputs</dt><dd>{data.excluded.join(', ')}</dd></div>
      </dl>
      <Table label="Ordered feature contract" headers={['Feature', 'Available history']}>
        {data.features.map((item) => <tr key={item.name}>
          <th scope="row" className="mono wrap-token">{item.name}</th><td>{item.description}</td>
        </tr>)}
      </Table>
    </>}</DataState>
  </Panel>
}

function PipelineLineage() {
  const query = useApi<Pipeline>('/lineage/pipeline')
  return <>
    <Panel title="DVC dependency graph" description="Stages and their data dependencies from the pipeline manifest.">
      <DataState query={query}>{(data) => data.stages.length ? <>
        <div className="stage-graph" role="list" aria-label="DVC stages in dependency order">
          {data.stages.map((stage, index) => <div className="graph-stage" key={stage.name} role="listitem">
            {index > 0 && <ArrowRight size={16} aria-hidden="true" />}
            <div>
              <strong>{humanize(stage.name)}</strong>
              <small>{stage.requires.length ? `Inputs: ${stage.requires.join(', ')}` : 'Inputs: pinned sources'}</small>
            </div>
          </div>)}
        </div>
        <Table label="Pipeline dependencies" headers={['Stage', 'Recorded', 'Stage inputs', 'Outputs']}>
          {data.stages.map((stage) => <tr key={stage.name}><th scope="row">{humanize(stage.name)}</th>
            <td>{stage.recorded ? <span className="inline-flex items-center gap-1 accent"><Check size={15} /> Recorded</span> : 'Unrecorded'}</td>
            <td><details><summary>{stage.dependencies.length} dependencies</summary>
              <ul className="file-list">{stage.dependencies.map((path) => <li className="mono" key={path}>{path}</li>)}</ul>
            </details></td>
            <td>{stage.outputs.map((path) => <div className="mono wrap-token" key={path}>{path}</div>)}</td>
          </tr>)}
        </Table>
      </> : <Notice>No pipeline stages are present.</Notice>}</DataState>
    </Panel>
    <Panel title="Recorded reproduction results" description="Historical M4 verification recorded against the original frozen artifacts.">
      <DataState query={query}>{(data) => data.reproduction ? <>
        <Table label="Recorded reproduction results" headers={['Dataset', 'Reproduction run ID', 'Holdout rows per strategy', 'Matching scheduling rows', 'Maximum probability difference', 'Absolute tolerance']}>
          {Object.entries(data.reproduction).map(([key, item]) => <tr key={key}><th scope="row">{key}</th>
            <td className="mono">{item.reproduction_run_id}</td><td>{integer(item.holdout_rows_per_strategy)}</td>
            <td>{integer(item.scheduling_cycle_rows)}</td><td>{item.predictions.max_absolute_error.toExponential(3)}</td><td>{item.probability_tolerance.toExponential()}</td></tr>)}
        </Table>
        <p className="muted">These measurements describe the recorded reproduction. Pipeline files and verification reports are read locally.</p>
      </> : <Notice>The local M4 comparison report is unavailable. Restore the recorded verification artifact to see results.</Notice>}</DataState>
    </Panel>
  </>
}

export default function Lineage() {
  const datasets = useApi<Dataset[]>('/datasets')
  const [dataset, setDataset] = useState('')
  return <>
    <DatasetView datasets={datasets} dataset={dataset} onChange={setDataset} title="Data Lineage"
      description="Trace pinned ABB data through chronological partitions, feature generation, and DVC reproduction.">
      {(key) => <DatasetLineage key={key} dataset={key} />}
    </DatasetView>
    <Features />
    <PipelineLineage />
  </>
}
