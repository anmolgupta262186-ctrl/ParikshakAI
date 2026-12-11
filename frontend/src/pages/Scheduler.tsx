import { Download, Play, Trash2 } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { api, datasetPath, download, downloadBlob, jsonPost, useApi } from '../api'
import type {
  Candidate, Config, CyclePage, Dataset, Ordering, Page, SavedSchedule, ScheduleRequest, ScheduleResult, Selection, Unit,
} from '../contracts'
import {
  DataState, DatasetSelect, Notice, PageHeading, Pager, Panel, Table, decimal, integer, methodName, percent, strategyName,
} from '../ui'

const tableSize = 15
const cyclePageSize = 100
type Mode = ScheduleRequest['mode']

function numberField(value: string, label: string) {
  if (!/^\d+$/.test(value.trim()) || !Number.isSafeInteger(Number(value))) {
    throw new Error(`${label} must be a nonnegative integer.`)
  }
  return Number(value)
}

function parseCandidates(text: string, maxCandidates: number) {
  const lines = text.trim().split(/\r?\n/).filter((line) => line.trim())
  if (lines[0]?.trim().toLowerCase() === 'execution_id,test_case_id,probability,estimated_cost') lines.shift()
  if (lines[0]?.trim().toLowerCase() === 'execution_id,test_case_id,probability') lines.shift()
  if (!lines.length) throw new Error('Add at least one custom candidate.')
  if (lines.length > maxCandidates) throw new Error(`Enter at most ${integer(maxCandidates)} candidates.`)
  return lines.map((line, index): Candidate => {
    const [id, testCase, probability, cost, ...extra] = line.split(',').map((value) => value.trim())
    const label = `Row ${index + 1}`
    if (!id || !testCase || !probability || extra.length) {
      throw new Error(`${label} needs an execution ID, a case ID, a probability, and optionally a cost.`)
    }
    const estimate = Number(probability)
    if (!Number.isFinite(estimate) || estimate < 0 || estimate > 1) {
      throw new Error(`${label} probability must be between 0 and 1.`)
    }
    return {
      execution_id: numberField(id, `${label} execution ID`), test_case_id: testCase, probability: estimate,
      estimated_cost: cost ? numberField(cost, `${label} cost`) : null,
    }
  })
}

function ScheduleTable({ items, selected, mandatoryIds }: {
  items: Candidate[]; selected: boolean; mandatoryIds: number[]
}) {
  const [offset, setOffset] = useState(0)
  const label = selected ? 'Selected execution order' : 'Deferred executions'
  if (!items.length) return <Notice>{selected ? 'No executions fit the selection.' : 'All candidates were selected.'}</Notice>
  return <>
    <Table label={label} className="schedule-table"
      headers={[...(selected ? ['Rank'] : []), 'Execution ID', 'Test case', 'Failure probability', 'Estimated cost', 'Mandatory']}>
      {items.slice(offset, offset + tableSize).map((item, index) => <tr key={item.execution_id}>
        {selected && <td className="mono">{offset + index + 1}</td>}
        <th scope="row" className="mono">{item.execution_id}</th><td className="mono">{item.test_case_id}</td>
        <td>{percent(item.probability, 2)}</td><td>{integer(item.estimated_cost)}</td>
        <td>{mandatoryIds.includes(item.execution_id) ? 'Yes' : '—'}</td>
      </tr>)}
    </Table>
    <Pager offset={offset} limit={tableSize} total={items.length} onChange={setOffset} />
  </>
}

function ScheduleOutput({ result, submitted }: { result: ScheduleResult; submitted?: ScheduleRequest }) {
  const [tab, setTab] = useState<'selected' | 'unselected'>('selected')
  const [exportError, setExportError] = useState('')
  const [exporting, setExporting] = useState(false)
  const unit = result.budget_kind === 'count' ? 'executions' : 'cost units'
  const evaluation = result.evaluation
  const exportFile = async (format: 'json' | 'csv') => {
    if (!submitted && !result.id) return
    setExportError('')
    if (format === 'json' && !result.id) {
      downloadBlob(new Blob([JSON.stringify(result, null, 2)], { type: 'application/json' }), 'schedule.json')
      return
    }
    setExporting(true)
    try {
      const path = result.id ? `/schedules/${result.id}/export` : '/schedules/export'
      await download(`${path}?format=${format}`, `schedule.${format}`,
        result.id ? undefined : jsonPost(submitted))
    } catch (error) {
      setExportError((error as Error).message)
    } finally {
      setExporting(false)
    }
  }
  return <div className="stack">
    <Panel title="Schedule result" description={result.mode === 'historical'
      ? `CI cycle ${result.cycle} · ${strategyName(result.strategy ?? '')}` : 'Custom candidate schedule'}
      action={<div className="actions">
        <button className="button secondary" disabled={exporting} onClick={() => void exportFile('json')}>
          <Download size={15} /> Export JSON
        </button>
        <button className="button secondary" disabled={exporting} onClick={() => void exportFile('csv')}>
          <Download size={15} /> Export CSV
        </button>
      </div>}>
      {exportError && <Notice kind="error">{exportError}</Notice>}
      <dl className="result-stats">
        <div><dt>Selected executions</dt><dd>{integer(result.selected.length)}</dd></div>
        <div><dt>Deferred executions</dt><dd>{integer(result.unselected.length)}</dd></div>
        <div><dt>Budget used</dt><dd>{integer(result.budget_used)} / {integer(result.budget_limit)} <small>{unit}</small></dd></div>
        <div><dt>Budget utilization</dt><dd>{percent(result.budget_utilization)}</dd></div>
        <div><dt>Expected failing executions</dt><dd>{decimal(result.expected_failing_executions, 2)}</dd></div>
      </dl>
      <div className="result-description">
        <span>Selection: <strong>{methodName(result.selection_method)}</strong></span>
        <span>Ordering: <strong>{methodName(result.ordering_method)}</strong></span>
      </div>
      {result.fallback_reason && <Notice>Selection used a fallback. {result.fallback_reason}.</Notice>}
      <div className="segmented" role="group" aria-label="Schedule candidate partition">
        <button type="button" aria-pressed={tab === 'selected'} onClick={() => setTab('selected')}>Selected</button>
        <button type="button" aria-pressed={tab === 'unselected'} onClick={() => setTab('unselected')}>Deferred</button>
      </div>
      <ScheduleTable key={tab} items={result[tab]} selected={tab === 'selected'} mandatoryIds={result.mandatory_ids} />
    </Panel>
    {evaluation && <Panel title="Retrospective evaluation" description="Observed outcomes of executions in the historical cohort.">
      <dl className="result-stats">
        <div><dt>Detected failures</dt><dd>{evaluation.detected_failures} / {evaluation.observed_failures}</dd></div>
        <div><dt>Failure recall</dt><dd>{percent(evaluation.recall)}</dd></div>
        <div><dt>Selection precision</dt><dd>{percent(evaluation.precision)}</dd></div>
        <div><dt>First detected failure rank</dt><dd>{integer(evaluation.first_failure_rank)}</dd></div>
      </dl>
      <details className="details"><summary>View detected execution IDs</summary>
        <p className="mono wrap-token">{result.selected.filter((item) => evaluation.observed_verdicts[item.execution_id] === 1)
          .map((item) => item.execution_id).join(', ') || 'No detected failures.'}</p>
      </details>
    </Panel>}
  </div>
}

function HistoricalFields({ dataset, config, cycle, setCycle, strategy, setStrategy }: {
  dataset: string; config: Config; cycle: number; setCycle: (cycle: number) => void
  strategy: string; setStrategy: (strategy: string) => void
}) {
  const [offset, setOffset] = useState(0)
  const cycles = useApi<CyclePage>(dataset ? `${datasetPath(dataset)}/cycles?limit=${cyclePageSize}&offset=${offset}` : undefined)
  return <>
    <DataState query={cycles} loading="Loading frozen cycles…">{(data) => data.items.length ? <>
      <label className="field"><span>CI cycle</span>
        <select required value={data.items.some((item) => item.cycle === cycle) ? cycle : ''}
          onChange={(event) => setCycle(Number(event.target.value))}>
          <option value="" disabled>Choose a cycle</option>
          {data.items.map((item) => <option key={item.cycle} value={item.cycle}>
            {item.cycle} · {integer(item.candidate_count)} executions
          </option>)}
        </select>
      </label>
      <Pager offset={data.offset} limit={data.limit} total={data.total} onChange={(value) => { setCycle(0); setOffset(value) }} />
    </> : <Notice>No frozen holdout cycles are available.</Notice>}</DataState>
    <label className="field"><span>Prediction strategy</span>
      <select required value={strategy} onChange={(event) => setStrategy(event.target.value)}>
        {config.strategies.map((item) => <option key={item} value={item}>{strategyName(item)}</option>)}
      </select>
    </label>
    {cycle > 0 && <CandidatePreview key={`${dataset}:${cycle}:${strategy}`} dataset={dataset} cycle={cycle} strategy={strategy} />}
  </>
}

function CandidatePreview({ dataset, cycle, strategy }: { dataset: string; cycle: number; strategy: string }) {
  const [offset, setOffset] = useState(0)
  const candidates = useApi<Page<Candidate>>(
    `${datasetPath(dataset)}/cycles/${cycle}/candidates?strategy=${encodeURIComponent(strategy)}&limit=${tableSize}&offset=${offset}`,
  )
  return <details className="details candidate-preview">
    <summary>Browse cycle candidate IDs</summary>
    <DataState query={candidates}>{(page) => <>
      <Table label="Historical candidate IDs" headers={['Execution ID', 'Test case', 'Failure probability']}>
        {page.items.map((item) => <tr key={item.execution_id}>
          <td className="mono">{item.execution_id}</td><td className="mono">{item.test_case_id}</td><td>{percent(item.probability, 2)}</td>
        </tr>)}
      </Table>
      <Pager offset={page.offset} limit={page.limit} total={page.total} onChange={setOffset} />
    </>}</DataState>
  </details>
}

function Builder({ config, onSaved, fixtureRows }: { config: Config; onSaved: () => void; fixtureRows?: string }) {
  const [mode, setMode] = useState<Mode>(config.modes[0])
  const [dataset, setDataset] = useState('')
  const [cycle, setCycle] = useState(0)
  const [strategy, setStrategy] = useState(config.strategies.includes('smoothed') ? 'smoothed' : config.strategies[0])
  const [costsAvailable, setCostsAvailable] = useState(false)
  const [budgetKind, setBudgetKind] = useState<Unit>('count')
  const [budget, setBudget] = useState('10')
  const [order, setOrder] = useState<Ordering>('probability')
  const [selection, setSelection] = useState<Selection | ''>('')
  const [mandatory, setMandatory] = useState('')
  const [seed, setSeed] = useState('0')
  const [candidateText, setCandidateText] = useState('')
  const [save, setSave] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [output, setOutput] = useState<{ request: ScheduleRequest; result: ScheduleResult }>()
  const datasets = useApi<Dataset[]>(mode === 'historical' ? '/datasets' : undefined)
  const activeDataset = dataset || datasets.data?.find((item) => item.available)?.key || datasets.data?.[0]?.key || ''
  const orderChoices = mode === 'custom' && costsAvailable
    ? [...config.count_ordering_methods, ...config.cost_ordering_methods] : config.count_ordering_methods
  const selectionChoices = budgetKind === 'cost' ? config.cost_selection_methods : orderChoices

  function changeMode(value: Mode) {
    setMode(value)
    setCycle(0)
    setBudgetKind('count')
    setOrder('probability')
    setSelection('')
    setMandatory('')
    setError('')
    setOutput(undefined)
  }

  function changeCandidates(text: string) {
    setCandidateText(text)
    let completeCosts = false
    try {
      completeCosts = parseCandidates(text, config.max_candidates).every((candidate) => (candidate.estimated_cost ?? 0) > 0)
    } catch {
      // Submission reports row-level input errors.
    }
    setCostsAvailable(completeCosts)
    if (!completeCosts) {
      if (budgetKind === 'cost') { setBudgetKind('count'); setSelection('') }
      if (config.cost_ordering_methods.includes(order)) setOrder('probability')
      if (selection && config.cost_ordering_methods.some((method) => method === selection)) setSelection('')
    }
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError('')
    setOutput(undefined)
    setBusy(true)
    try {
      const options = {
        budget: { kind: budgetKind, limit: numberField(budget, 'Budget') },
        mandatory_ids: mandatory.trim() ? mandatory.split(',').map((item) => numberField(item, 'Mandatory ID')) : [],
        ordering_method: order, selection_method: selection || null, save,
        seed: numberField(seed, 'Random seed'),
      }
      const request: ScheduleRequest = mode === 'historical'
        ? { ...options, mode, dataset: activeDataset, cycle, strategy }
        : { ...options, mode, candidates: parseCandidates(candidateText, config.max_candidates) }
      if (request.mode === 'historical' && !request.cycle) throw new Error('Choose a CI cycle.')
      const result = await api<ScheduleResult>('/schedules', jsonPost(request))
      setOutput({ request, result })
      if (result.id) onSaved()
    } catch (cause) {
      setError((cause as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return <>
    <Panel title="Schedule configuration" description="Choose the candidate cohort, budget, and scheduling methods.">
      <form onSubmit={(event) => void submit(event)}>
        <fieldset disabled={busy} className="schedule-form" aria-label="Schedule configuration">
          <div className="schedule-source">
            <div className="segmented" role="group" aria-label="Scheduling mode">
              {config.modes.includes('historical') && <button type="button" aria-pressed={mode === 'historical'}
                onClick={() => changeMode('historical')}>Historical replay</button>}
              <button type="button" aria-pressed={mode === 'custom'}
                onClick={() => changeMode('custom')}>Custom candidates</button>
            </div>
            <p className="mode-description">{mode === 'historical'
              ? 'Replay a frozen CI cycle using stored failure probabilities and compare the plan with observed outcomes.'
              : 'Supply execution IDs and estimated failure probabilities. Add a positive cost to each row to use a cost budget.'}</p>
            {mode === 'historical' ? <DataState query={datasets} loading="Loading datasets…">{(items) => items.length
              ? <div className="form-grid">
                <DatasetSelect datasets={items} value={activeDataset}
                  onChange={(key) => { setDataset(key); setCycle(0); setMandatory('') }} />
                <HistoricalFields key={activeDataset} dataset={activeDataset} cycle={cycle} setCycle={setCycle}
                  config={config} strategy={strategy} setStrategy={setStrategy} />
              </div> : <Notice>No datasets are configured.</Notice>}</DataState>
            : <label className="field"><span>Candidate rows</span>
              <textarea rows={5} value={candidateText} onChange={(event) => changeCandidates(event.target.value)}
                placeholder="execution_id,test_case_id,probability,estimated_cost" maxLength={350_000} aria-describedby="candidate-format" />
              <small id="candidate-format">Enter one comma-separated execution per line, with optional header. Costs must be positive integers when using a cost budget.</small>
            </label>}
            {fixtureRows && <button type="button" className="button secondary fixture-button"
              onClick={() => { changeCandidates(fixtureRows); setBudget('2') }}>Load generated pytest candidates</button>}
          </div>
          <div className="form-grid schedule-options">
            <fieldset className="schedule-section">
              <legend>Budget</legend>
              <div className="form-grid">
                <label className="field"><span>Budget type</span><select value={budgetKind} onChange={(event) => {
                  setBudgetKind(event.target.value as Unit); setSelection('')
                }}>
                  <option value="count">Execution count</option>
                  {mode === 'custom' && costsAvailable && <option value="cost">Estimated cost units</option>}
                </select></label>
                <label className="field"><span>Budget limit</span>
                  <span className="budget-input">
                    <input type="number" min="0" max="2000000000" required value={budget}
                      onChange={(event) => setBudget(event.target.value)} />
                    <span aria-hidden="true">{budgetKind === 'count' ? 'executions' : 'units'}</span>
                  </span>
                </label>
              </div>
            </fieldset>
            <fieldset className="schedule-section">
              <legend>Selection and ordering</legend>
              <div className="form-grid">
                <label className="field"><span>Selection method</span><select value={selection}
                  onChange={(event) => setSelection(event.target.value as Selection | '')}>
                  <option value="">Automatic ({methodName(budgetKind === 'count' ? 'probability' : 'knapsack')})</option>
                  {selectionChoices.map((key) => <option key={key} value={key}>{methodName(key)}</option>)}
                </select></label>
                <label className="field"><span>Ordering method</span><select value={order}
                  onChange={(event) => setOrder(event.target.value as Ordering)}>
                  {orderChoices.map((key) => <option key={key} value={key}>{methodName(key)}</option>)}
                </select></label>
                <label className="field"><span>Mandatory execution IDs</span><input value={mandatory}
                  onChange={(event) => setMandatory(event.target.value)} placeholder="Comma-separated IDs" maxLength={40_000} /></label>
                {(order === 'random' || selection === 'random') && <label className="field"><span>Random seed</span>
                  <input type="number" min="0" max="4294967295" value={seed} onChange={(event) => setSeed(event.target.value)} />
                </label>}
              </div>
            </fieldset>
          </div>
          <div className="actions form-actions">
            <button className="button primary" disabled={busy || (mode === 'historical' && !cycle)} type="submit">
              <Play size={16} />{busy ? 'Generating…' : 'Generate schedule'}
            </button>
            <label className="checkbox"><input type="checkbox" checked={save}
              onChange={(event) => setSave(event.target.checked)} /> Save locally</label>
          </div>
        </fieldset>
      </form>
      {error && <Notice kind="error">{error}</Notice>}
    </Panel>
    {output && <ScheduleOutput key={output.result.created_at} result={output.result} submitted={output.request} />}
  </>
}

function History() {
  const [offset, setOffset] = useState(0)
  const [record, setRecord] = useState<ScheduleResult>()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const schedules = useApi<Page<SavedSchedule>>(`/schedules?limit=10&offset=${offset}`)
  async function action(id: string, method: 'GET' | 'DELETE') {
    setError('')
    setBusy(true)
    try {
      const result = await api<ScheduleResult>(`/schedules/${id}`, { method })
      if (method === 'GET') setRecord(result)
      else {
        if (record?.id === id) setRecord(undefined)
        if (offset > 0 && schedules.data?.items.length === 1) setOffset(offset - 10)
        else schedules.retry()
      }
    } catch (cause) {
      setError((cause as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return <>
    <Panel title="Saved schedules" description="Schedules saved in this workspace."
      action={<button className="button secondary" onClick={schedules.retry}>Refresh</button>}>
      {error && <Notice kind="error">{error}</Notice>}
      <DataState query={schedules}>{(page) => page.items.length ? <>
        <Table label="Saved schedules" headers={['Created', 'Mode', 'Dataset', 'Strategy', 'Actions']}>
          {page.items.map((item) => <tr key={item.id}>
            <td>{new Date(item.created_at).toLocaleString()}</td><td>{item.mode}</td>
            <td>{item.dataset ?? '—'}</td><td>{item.strategy ? strategyName(item.strategy) : '—'}</td>
            <td><div className="actions"><button className="button secondary" disabled={busy}
              onClick={() => void action(item.id, 'GET')}>View</button>
              <button className="button secondary icon-button" aria-label="Delete saved schedule" disabled={busy}
                onClick={() => void action(item.id, 'DELETE')}><Trash2 size={16} /></button></div></td>
          </tr>)}
        </Table>
        <Pager offset={page.offset} total={page.total} limit={page.limit} onChange={setOffset} />
      </> : <Notice>No schedules saved yet.</Notice>}</DataState>
    </Panel>
    {record && <ScheduleOutput key={record.id} result={record} />}
  </>
}

export default function Scheduler({ fixtureRows }: { fixtureRows?: string } = {}) {
  const config = useApi<Config>('/config')
  const [revision, setRevision] = useState(0)
  return <>
    <PageHeading title="Test Scheduler" description={fixtureRows
      ? 'Schedule generated pytest candidates or enter your own estimates. Fixture costs are milliseconds.'
      : 'Replay a frozen holdout cycle or schedule your own candidate estimates.'} />
    <DataState query={config} loading="Loading scheduler capabilities…">
      {(data) => <Builder config={data} fixtureRows={fixtureRows} onSaved={() => setRevision((value) => value + 1)} />}
    </DataState>
    <History key={revision} />
  </>
}
