import { useState } from 'react'
import {
  Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'
import { datasetPath, useApi } from '../api'
import type {
  CycleResult, Dataset, Models, Page, RandomVariation, ReplayBudget, ReplaySummary, Scaling,
} from '../contracts'
import {
  DataState, DatasetView, Notice, Pager, Panel, Table, decimal, humanize, integer, percent, strategyName,
} from '../ui'

const colors = [
  'var(--chart-grey)', 'var(--chart-sage)', 'var(--chart-beige)', 'var(--chart-terracotta)',
  'var(--chart-blue)', 'var(--chart-plum)', 'var(--chart-olive)', 'var(--chart-slate)',
]
const linePatterns = [undefined, '9 3', '2 3', '8 3 2 3', '5 3', '12 4', '3 2 1 2', '5 4']
const chartGrid = 'var(--border)'
const axis = { fill: 'var(--muted)', fontSize: 11 }
const tooltip = {
  contentStyle: { background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: '8px' },
  labelStyle: { color: 'var(--text)' },
}

function ModelMetrics({ models }: { models: Models }) {
  const series = models.strategies.map((item) => ({
    name: strategyName(item.strategy),
    validation: item.validation.average_precision,
    holdout: item.holdout.average_precision,
  }))
  return <>
    <Panel title="Average precision by evaluation cohort"
      description="Average precision summarizes the precision–recall curve. Model selection used the later validation cohort.">
      <div role="img" aria-label="Horizontal bar chart comparing validation selection and holdout average precision for every strategy"
        className="chart-scroll" tabIndex={0}><div className="chart chart-ap">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={series} layout="vertical" margin={{ right: 24, bottom: 25 }} accessibilityLayer>
            <CartesianGrid stroke={chartGrid} strokeDasharray="4 4" horizontal={false} />
            <XAxis type="number" domain={[0, 1]} tick={axis} tickFormatter={(value) => percent(Number(value))}
              label={{ value: 'Average precision (%)', position: 'insideBottom', offset: -11, fill: axis.fill }} />
            <YAxis type="category" dataKey="name" width={137} tick={axis} />
            <Tooltip {...tooltip} cursor={{ fill: 'var(--surface-raised)' }} formatter={(value) => percent(Number(value))} />
            <Legend verticalAlign="top" />
            <Bar name="Validation selection AP" dataKey="validation" fill="var(--chart-blue)" radius={[0, 3, 3, 0]} />
            <Bar name="Holdout AP" dataKey="holdout" fill="var(--chart-sage)" radius={[0, 3, 3, 0]} />
          </BarChart>
        </ResponsiveContainer>
      </div></div>
    </Panel>
    <Panel title="Model comparison" description="ROC-AUC measures ranking discrimination. Lower Brier scores indicate better squared probability accuracy. Classification metrics use the frozen thresholds.">
      <Table label="Model comparison" headers={[
        'Strategy', 'Validation AP', 'Holdout AP', 'ROC-AUC', 'Brier', 'Precision', 'Recall', 'F1', 'Balanced accuracy', 'Threshold',
      ]}>
        {models.strategies.map(({ strategy, validation, holdout }) => <tr key={strategy}>
          <th scope="row">{strategyName(strategy)}{strategy === models.selected_strategy
            && <small className="block muted">Validation-selected</small>}</th>
          <td>{decimal(validation.average_precision)}</td><td>{decimal(holdout.average_precision)}</td>
          <td>{decimal(holdout.roc_auc)}</td><td>{decimal(holdout.brier_score)}</td><td>{decimal(holdout.precision)}</td>
          <td>{decimal(holdout.recall)}</td><td>{decimal(holdout.f1)}</td>
          <td>{decimal(holdout.balanced_accuracy)}</td><td>{decimal(holdout.threshold)}</td>
        </tr>)}
      </Table>
    </Panel>
  </>
}

function RecallCurve({ rows }: { rows: ReplayBudget[] }) {
  const strategies = [...new Set(rows.map((row) => row.strategy))]
  const budgets = [...new Set(rows.map((row) => row.budget_percent))].sort((a, b) => a - b)
  const series = budgets.map((budget) => ({
    budget, ...Object.fromEntries(rows.filter((row) => row.budget_percent === budget)
      .map((row) => [row.strategy, row.pooled_recall])),
  }))
  const [budgetChoice, setBudgetChoice] = useState<number>()
  const budget = budgetChoice ?? budgets[0]
  const visible = rows.filter((row) => row.budget_percent === budget)
  return <Panel title="Budget versus failure recall"
    description="Pooled recall is the share of observed failures detected across the holdout. Budgets allocate a percentage of each cycle’s execution count.">
    {rows.length ? <>
      <div role="img" aria-label="Line chart of pooled failure recall versus execution-count budget for all benchmark strategies"
        className="chart-scroll" tabIndex={0}><div className="chart">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={series} margin={{ top: 12, right: 24, bottom: 20, left: 16 }} accessibilityLayer>
            <CartesianGrid stroke={chartGrid} strokeDasharray="4 4" />
            <XAxis dataKey="budget" type="number" domain={[0, 100]} ticks={budgets} tick={axis}
              tickFormatter={(value) => `${value}%`} label={{ value: 'Execution-count budget (%)', position: 'insideBottom', offset: -10, fill: axis.fill }} />
            <YAxis domain={[0, 1]} tick={axis} tickFormatter={(value) => percent(Number(value))}
              label={{ value: 'Pooled failure recall (%)', angle: -90, position: 'insideLeft', offset: -8, fill: axis.fill }} />
            <Tooltip {...tooltip} labelFormatter={(label) => `${label}% execution-count budget`}
              formatter={(value) => percent(Number(value))} />
            <Legend verticalAlign="top" />
            {strategies.map((strategy, index) => <Line key={strategy} name={strategyName(strategy)} dataKey={strategy}
              stroke={colors[index % colors.length]} strokeWidth={2} dot={{ r: 3 }} activeDot={{ r: 5 }}
              strokeDasharray={linePatterns[index % linePatterns.length]} isAnimationActive={false} />)}
          </LineChart>
        </ResponsiveContainer>
      </div></div>
      <label className="field compact"><span>Table budget</span>
        <select value={budget} onChange={(event) => setBudgetChoice(Number(event.target.value))}>
          {budgets.map((item) => <option value={item} key={item}>{item}%</option>)}
        </select>
      </label>
      <Table label="Budget and recall comparisons" headers={['Strategy', 'Executions selected', 'Failures detected', 'Pooled recall', 'Pooled precision']}>
        {visible.map((row) => <tr key={row.strategy}>
          <th scope="row">{strategyName(row.strategy)}</th><td>{integer(row.selected)}</td>
          <td>{integer(row.detected)} / {integer(row.failures)}</td>
          <td>{percent(row.pooled_recall)}</td><td>{percent(row.pooled_precision)}</td>
        </tr>)}
      </Table>
    </> : <Notice>No budget measurements are available.</Notice>}
  </Panel>
}

function ReplayResults({ summary }: { summary: ReplaySummary }) {
  const [unit, setUnit] = useState<'execution' | 'case'>('execution')
  const ranking = unit === 'execution' ? summary.ranking_metrics : summary.case_sensitivity_ranking_metrics
  const budget = unit === 'execution' ? summary.budget_metrics : summary.case_sensitivity_budget_metrics
  return <>
    <Panel title="Observed execution replay" description="Retrospective ABB holdout. Each repeat can count as a separate observed execution."
      action={<div className="segmented" role="group" aria-label="Replay comparison unit">
        <button aria-pressed={unit === 'execution'} onClick={() => setUnit('execution')}>Executions</button>
        <button aria-pressed={unit === 'case'} onClick={() => setUnit('case')}>Case-cycle sensitivity</button>
      </div>}>
      {unit === 'case' && <p className="muted">Case-cycle sensitivity groups repeated executions by test case and cycle. A group counts as failing if any execution failed.</p>}
      <div className="mini-stats">
        <span>Cycles with repeats <strong>{integer(summary.repeat_counts.cycles_with_repeats)}</strong></span>
        <span>Repeated case-cycle groups <strong>{integer(summary.repeat_counts.repeated_case_cycle_groups)}</strong></span>
        <span>Groups with mixed verdicts <strong>{integer(summary.repeat_counts.mixed_verdict_groups)}</strong></span>
      </div>
    </Panel>
    <RecallCurve key={unit} rows={budget} />
    <Panel title="APFD-style and first-failure comparisons"
      description="Higher APFD-style scores indicate earlier detection across a complete ordering. First-failure rank is one-based. Both are averaged over cycles with failures.">
      <Table label="Ranking comparisons" headers={['Strategy', 'Failure cycles', 'Mean APFD-style', 'Mean first-failure rank']}>
        {ranking.map((item) => <tr key={item.strategy}><th scope="row">{strategyName(item.strategy)}</th>
          <td>{integer(item.failure_cycles)}</td><td>{decimal(item.macro_apfd_style)}</td>
          <td>{decimal(item.mean_first_failure_rank, 2)}</td></tr>)}
      </Table>
    </Panel>
  </>
}

function RandomVariability({ dataset }: { dataset: string }) {
  const [metric, setMetric] = useState('pooled_recall')
  const query = useApi<Page<RandomVariation>>(`${datasetPath(dataset)}/benchmarks/random-variability?limit=200`)
  const fraction = metric.endsWith('recall') || metric.endsWith('precision')
  const format = fraction ? (value: number | null) => percent(value) : (value: number | null) => decimal(value)
  const deviation = (value: number | null) => decimal(value == null || !fraction ? value : value * 100, 3)
  return <Panel title="Random baseline variability" description="Mean, sample standard deviation, and observed range across the fixed random ordering seeds.">
    <DataState query={query}>{(page) => {
      const metrics = [...new Set(page.items.map((row) => row.metric))]
      const rows = page.items.filter((row) => row.metric === metric)
      if (!metrics.length) return <Notice>No random variability is available.</Notice>
      return <>
        <label className="field compact"><span>Random baseline metric</span>
          <select value={metric} onChange={(event) => setMetric(event.target.value)}>
            {metrics.map((item) => <option key={item} value={item}>{humanize(item)}</option>)}
          </select>
        </label>
        <Table label="Random baseline variability" headers={[
          'Replay unit', 'Budget', 'Seeds', 'Mean', fraction ? 'Sample SD (pp)' : 'Sample SD', 'Min', 'Max',
        ]}>
          {rows.map((row) => <tr key={`${row.unit}:${row.budget_percent}`}><th scope="row">{humanize(row.unit)}</th>
            <td>{row.budget_percent == null ? 'Full order' : `${row.budget_percent}%`}</td><td>{row.seeds}</td>
            <td>{format(row.mean)}</td><td>{deviation(row.sample_sd)}</td>
            <td>{format(row.min)}</td><td>{format(row.max)}</td></tr>)}
        </Table>
      </>
    }}</DataState>
  </Panel>
}

function CycleResults({ dataset, strategies }: { dataset: string; strategies: string[] }) {
  const [strategy, setStrategy] = useState('')
  const [cycle, setCycle] = useState('')
  const [offset, setOffset] = useState(0)
  const search = new URLSearchParams({ offset: String(offset), limit: '20' })
  if (strategy) search.set('strategy', strategy)
  if (/^\d+$/.test(cycle) && Number(cycle) > 0) search.set('cycle', cycle)
  const query = useApi<Page<CycleResult>>(`${datasetPath(dataset)}/benchmarks/cycles?${search.toString()}`)
  return <Panel title="Per-cycle replay" description="Observed comparison rows for strategies, seeds, count budgets, and replay units.">
    <div className="filters">
      <label className="field"><span>Strategy filter</span><select value={strategy} onChange={(event) => {
        setStrategy(event.target.value); setOffset(0)
      }}><option value="">All strategies</option>
        {[...strategies, 'random'].map((item) => <option key={item} value={item}>{strategyName(item)}</option>)}
      </select></label>
      <label className="field"><span>Cycle filter</span><input type="number" min="1" placeholder="All cycles" value={cycle}
        onChange={(event) => { setCycle(event.target.value); setOffset(0) }} /></label>
    </div>
    <DataState query={query}>{(page) => page.items.length ? <>
      <Table label="Per-cycle replay" headers={['Cycle', 'Strategy', 'Unit', 'Seed', 'Budget', 'Selected', 'Detected', 'Recall', 'APFD-style', 'First-failure rank']}>
        {page.items.map((row, index) => <tr key={page.offset + index}>
          <th scope="row">{row.cycle_id}</th><td>{strategyName(row.strategy)}</td><td>{humanize(row.unit)}</td>
          <td>{integer(row.seed)}</td><td>{row.budget_percent}%</td><td>{integer(row.selected)}</td>
          <td>{row.detected} / {row.failures}</td><td>{percent(row.recall)}</td><td>{decimal(row.apfd_style)}</td>
          <td>{integer(row.first_failure_rank)}</td>
        </tr>)}
      </Table>
      <Pager limit={page.limit} total={page.total} offset={page.offset} onChange={setOffset} />
    </> : <Notice>No cycle results match these filters.</Notice>}</DataState>
  </Panel>
}

function Scalability() {
  const query = useApi<{ scope: string; items: Scaling[] }>('/benchmarks/scalability')
  return <Panel title="Synthetic scheduler scalability"
    description="Measured scheduler computation on generated candidates, in milliseconds.">
    <DataState query={query}>{(data) => data.items.length
      ? <Table label="Synthetic scheduler scalability" headers={['Candidates', 'Operation', 'Method used', 'Samples', 'Median (ms)', 'p95 (ms)']}>
        {data.items.map((item) => <tr key={`${item.candidate_count}:${item.operation}`}>
          <td>{integer(item.candidate_count)}</td><th scope="row">{humanize(item.operation)}</th>
          <td>{item.method_used || '—'}</td><td>{item.samples}</td><td>{decimal(item.median_ms)}</td><td>{decimal(item.p95_ms)}</td>
        </tr>)}
      </Table> : <Notice>No synthetic measurements are available.</Notice>}</DataState>
  </Panel>
}

function DatasetBenchmarks({ dataset }: { dataset: string }) {
  const models = useApi<Models>(`${datasetPath(dataset)}/models`)
  const summary = useApi<ReplaySummary>(`${datasetPath(dataset)}/benchmarks`)
  const catalog = useApi<{ strategies: string[] }>('/benchmarks')
  return <div className="stack">
    <DataState query={models} loading="Loading model comparisons…">{(data) => <ModelMetrics models={data} />}</DataState>
    <DataState query={summary} loading="Loading scheduling benchmarks…">{(data) => <ReplayResults summary={data} />}</DataState>
    <RandomVariability dataset={dataset} />
    <CycleResults dataset={dataset} strategies={catalog.data?.strategies ?? []} />
  </div>
}

export default function Benchmarks() {
  const datasets = useApi<Dataset[]>('/datasets')
  const [dataset, setDataset] = useState('')
  return <>
    <DatasetView datasets={datasets} dataset={dataset} onChange={setDataset} title="Benchmark Explorer"
      description="Compare frozen probability models and retrospective scheduling strategies.">
      {(key) => <DatasetBenchmarks key={key} dataset={key} />}
    </DatasetView>
    <Scalability />
  </>
}
