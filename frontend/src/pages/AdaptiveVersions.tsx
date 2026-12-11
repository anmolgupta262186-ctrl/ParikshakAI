import { useState } from 'react'
import { datasetPath, useApi } from '../api'
import type { Page } from '../contracts'
import { DataState, Notice, Pager, Table, humanize, strategyName } from '../ui'

interface Active {
  name: string; namespace: string; policy: string; origin: string; alias: string; version: string | null
  previous_version: string | null; strategy: string | null; status: string; replay_complete: boolean | null
}
const originLabels: Record<string, string> = {
  'exploratory-retrospective-replay': 'Exploratory retrospective replay',
  'synthetic-demonstration': 'Synthetic demonstration',
  'local-lifecycle': 'Local lifecycle operation',
  triggered: 'Drift and performance triggered',
}
const label = (value: string) => originLabels[value] ?? humanize(value)
const modelVersion = (version: string | null) => version === null ? '—' : `v${version}`

export default function AdaptiveVersions({ dataset }: { dataset: string }) {
  const [offset, setOffset] = useState(0)
  const query = useApi<Page<Active>>(`${datasetPath(dataset)}/monitoring/active?offset=${offset}`)
  return <DataState query={query}>{(page) => page.items.length ? <>
    <Table label="Active adaptive versions" headers={['Policy', 'Scope', 'Registry model and alias', 'Active', 'Previous', 'Status']}>
      {page.items.map((item) => <tr key={item.name}>
        <th scope="row">{label(item.policy)}</th><td>{label(item.origin)}<br />{item.namespace}
          {item.replay_complete === false && <><br />Incomplete replay</>}</td>
        <td className="mono wrap-token">{item.name}<br />{item.alias}</td>
        <td>{modelVersion(item.version)}{item.strategy && <><br />{strategyName(item.strategy)}</>}</td>
        <td>{modelVersion(item.previous_version)}</td><td>{label(item.status)}</td>
      </tr>)}
    </Table>
    <Pager {...page} onChange={setOffset} />
  </> : <Notice>No active adaptive model is recorded for this dataset.</Notice>}</DataState>
}

