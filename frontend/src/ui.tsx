import { AlertCircle, ChevronLeft, ChevronRight } from 'lucide-react'
import type { ReactNode } from 'react'
import type { Dataset } from './contracts'

const strategyNames: Record<string, string> = {
  constant: 'Constant prevalence',
  historical: 'Historical rate',
  smoothed: 'Smoothed history',
  logistic: 'Logistic regression',
  random_forest: 'Random forest',
  xgboost_default: 'XGBoost default',
  xgboost_tuned: 'XGBoost tuned',
  random: 'Random baseline',
}
const methodNames: Record<string, string> = {
  probability: 'Highest failure probability',
  heap: 'Probability heap',
  random: 'Seeded random',
  shortest: 'Lowest estimated cost',
  ratio: 'Probability per cost unit',
  knapsack: 'Bounded Knapsack',
  greedy: 'Greedy by probability per cost unit',
}
export const strategyName = (key: string) => strategyNames[key] || key
export const methodName = (key: string) => methodNames[key] || key
export const humanize = (key: string) => key.replaceAll('_', ' ').replace(/^./, (char) => char.toUpperCase())
export const integer = (value?: number | null) => value == null ? '—' : value.toLocaleString('en-US')
export const decimal = (value?: number | null, digits = 3) => value == null ? '—' : value.toFixed(digits)
export const percent = (value?: number | null, digits = 1) => value == null ? '—' : `${(value * 100).toFixed(digits)}%`

export function PageHeading({ title, description, action }: { title: string; description: string; action?: ReactNode }) {
  return <div className="page-heading">
    <div><h1>{title}</h1><p>{description}</p></div>
    {action}
  </div>
}

export function Panel({ title, description, action, children, className = '' }: {
  title: string; description?: string; action?: ReactNode; children: ReactNode; className?: string
}) {
  return <section className={`panel ${className}`}>
    <header className="panel-header">
      <div><h2>{title}</h2>{description && <p>{description}</p>}</div>
      {action}
    </header>
    {children}
  </section>
}

export function Notice({ children, kind = 'info', retry }: {
  children: ReactNode; kind?: 'info' | 'error'; retry?: () => void
}) {
  return <div role={kind === 'error' ? 'alert' : 'status'} className={`notice ${kind}`}>
    <AlertCircle size={17} aria-hidden="true" />
    <div>{children}</div>
    {retry && <button className="button secondary" onClick={retry}>Retry</button>}
  </div>
}

export function DataState<T>({ query, children, loading = 'Loading…', empty = 'No data is available.' }: {
  query: { data?: T; error?: string; loading: boolean; retry?: () => void }
  children: (data: T) => ReactNode
  loading?: string
  empty?: string
}) {
  if (query.error) return <Notice kind="error" retry={query.retry}>{query.error}</Notice>
  if (query.loading) return <div className="loading" role="status">{loading}</div>
  return query.data === undefined ? <Notice>{empty}</Notice> : children(query.data)
}

export function DatasetSelect({ datasets, value, onChange }: {
  datasets: Dataset[]; value: string; onChange: (key: string) => void
}) {
  return <label className="field dataset-picker">
    <span>Dataset</span>
    <select value={value} onChange={(event) => onChange(event.target.value)}>
      {datasets.map((dataset) => <option key={dataset.key} value={dataset.key}>
        {dataset.name}{dataset.available ? '' : ' (unavailable)'}
      </option>)}
    </select>
  </label>
}

export function Pager({ offset, limit, total, onChange }: {
  offset: number; limit: number; total: number; onChange: (offset: number) => void
}) {
  if (total <= limit) return null
  return <div className="pager">
    <span>{integer(offset + 1)}–{integer(Math.min(offset + limit, total))} of {integer(total)}</span>
    <button className="button secondary icon-button" type="button" aria-label="Previous page"
      onClick={() => onChange(Math.max(0, offset - limit))} disabled={offset === 0}><ChevronLeft size={17} /></button>
    <button className="button secondary icon-button" type="button" aria-label="Next page"
      onClick={() => onChange(offset + limit)} disabled={offset + limit >= total}><ChevronRight size={17} /></button>
  </div>
}

export function Table({ label, headers, children, className = '' }: {
  label: string; headers: string[]; children: ReactNode; className?: string
}) {
  return <div className={`table-wrap ${className}`} role="region" aria-label={label} tabIndex={0}>
    <table aria-label={label}>
      <thead><tr>{headers.map((header) => <th key={header} scope="col">{header}</th>)}</tr></thead>
      <tbody>{children}</tbody>
    </table>
  </div>
}

export function DatasetView({ datasets, dataset, onChange, title, description, children }: {
  datasets: { data?: Dataset[]; loading: boolean; error?: string; retry?: () => void }
  dataset: string
  onChange: (key: string) => void
  title: string
  description: string
  children: (key: string) => ReactNode
}) {
  const choices = datasets.data || []
  const key = dataset || choices.find((item) => item.available)?.key || choices[0]?.key || ''
  return <>
    <PageHeading title={title} description={description}
      action={choices.length > 0 && <DatasetSelect datasets={choices} value={key} onChange={onChange} />} />
    <DataState query={datasets} loading="Loading datasets…">{() => key ? children(key) : <Notice>No datasets are configured.</Notice>}</DataState>
  </>
}
