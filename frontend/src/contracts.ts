// Response shapes from /api/v1. Numeric metrics may be undefined for a cohort.
export type Unit = 'count' | 'cost'
export type Ordering = 'probability' | 'heap' | 'random' | 'shortest' | 'ratio'
export type Selection = Ordering | 'knapsack' | 'greedy'
export type MaybeNumber = number | null
export type Scalar = string | number | boolean | null

export interface Page<T> { items: T[]; offset: number; limit: number; total: number }
export interface Dataset {
  key: string
  name: string
  available: boolean
  executions: MaybeNumber
  cycles: MaybeNumber
}
export interface Config {
  modes: ('historical' | 'custom')[]
  strategies: string[]
  count_ordering_methods: Ordering[]
  cost_ordering_methods: Ordering[]
  cost_selection_methods: Selection[]
  max_candidates: number
  mlflow_ui: string
}
export interface Readiness { status: 'ready' | 'degraded'; datasets: Record<string, string>; mode?: 'demo' }
export interface Cycle { cycle: number; candidate_count: number }
export interface CyclePage extends Page<Cycle> { strategies: string[] }
export interface Candidate {
  execution_id: number
  test_case_id: string
  probability: number
  estimated_cost?: number | null
}
interface ScheduleOptions {
  budget: { kind: Unit; limit: number }
  mandatory_ids: number[]
  ordering_method: Ordering
  selection_method: Selection | null
  seed: number
  save: boolean
}

export type ScheduleRequest = ScheduleOptions & (
  { mode: 'historical'; dataset: string; cycle: number; strategy: string } |
  { mode: 'custom'; candidates: Candidate[] }
)
export interface SavedSchedule {
  id: string
  mode: ScheduleRequest['mode']
  created_at: string
  dataset: string | null
  strategy: string | null
}
export interface ScheduleResult extends Omit<SavedSchedule, 'id'> {
  id: string | null
  cycle: number | null
  budget_kind: Unit
  budget_limit: number
  budget_used: number
  budget_utilization: MaybeNumber
  selection_method: Selection
  ordering_method: Ordering
  fallback_reason: string | null
  expected_failing_executions: number
  selected: Candidate[]
  unselected: Candidate[]
  mandatory_ids: number[]
  fingerprints: Record<string, string>
  evaluation: {
    scope: string
    observed_failures: number
    detected_failures: number
    recall: MaybeNumber
    precision: MaybeNumber
    first_failure_rank: MaybeNumber
    observed_verdicts: Record<string, 0 | 1>
  } | null
}

export interface Partition {
  cycles: number
  records: number
  first_cycle: MaybeNumber
  last_cycle: MaybeNumber
  failures: number
}
export interface Source {
  key: string
  url: string
  filename: string
  revision: string
  sha256: string
  size_bytes: number
  published_records: MaybeNumber
}
export interface Quality {
  accepted_records: number
  raw_records: number
  quarantined_records: number
  published_count_delta: MaybeNumber
  missing_values: Record<string, number>
  source: Source
  split: { status: string; partitions: Record<string, Partition> }
}
export interface FeatureContract {
  version: string
  cutoff: string
  excluded: string[]
  features: { name: string; description: string }[]
}
export interface PipelineStage {
  name: string
  recorded: boolean
  dependencies: string[]
  requires: string[]
  outputs: string[]
  locked_outputs: { path: string; md5?: string }[]
}
export interface Reproduction {
  reproduction_run_id: string
  holdout_rows_per_strategy: number
  probability_tolerance: number
  predictions: { max_absolute_error: number }
  scheduling_cycle_rows: number
}
export interface Pipeline {
  scope: string
  stages: PipelineStage[]
  sources: Source[]
  reproduction: Record<string, Reproduction> | null
}

export interface ModelMetrics {
  average_precision: MaybeNumber
  roc_auc: MaybeNumber
  brier_score: MaybeNumber
  precision: MaybeNumber
  recall: MaybeNumber
  f1: MaybeNumber
  balanced_accuracy: MaybeNumber
  expected_calibration_error: MaybeNumber
  threshold: MaybeNumber
}
export interface ModelComparison {
  strategy: string
  validation: ModelMetrics
  holdout: ModelMetrics
}
export interface Models {
  dataset: string
  selected_strategy: string
  run_id: string
  fingerprints: Record<string, string>
  validation_selection: Partition
  holdout: Partition
  strategies: ModelComparison[]
}

export interface ReplayBudget {
  strategy: string
  budget_percent: number
  selected: number
  detected: number
  failures: number
  pooled_recall: MaybeNumber
  pooled_precision: MaybeNumber
}
export interface ReplayRanking {
  strategy: string
  failure_cycles: number
  macro_apfd_style: MaybeNumber
  mean_first_failure_rank: MaybeNumber
}
export interface ReplaySummary {
  budget_metrics: ReplayBudget[]
  ranking_metrics: ReplayRanking[]
  repeat_counts: Record<string, number>
  case_sensitivity_budget_metrics: ReplayBudget[]
  case_sensitivity_ranking_metrics: ReplayRanking[]
}
export interface CycleResult {
  cycle_id: number
  strategy: string
  unit: 'execution' | 'case_in_cycle'
  seed: MaybeNumber
  budget_percent: number
  selected: number
  failures: number
  detected: number
  recall: MaybeNumber
  apfd_style: MaybeNumber
  first_failure_rank: MaybeNumber
}
export interface RandomVariation {
  unit: string
  budget_percent: MaybeNumber
  metric: string
  seeds: number
  mean: MaybeNumber
  sample_sd: MaybeNumber
  min: MaybeNumber
  max: MaybeNumber
}
export interface Scaling {
  candidate_count: number
  operation: string
  method_used: string | null
  samples: number
  median_ms: number
  p95_ms: number
}

export interface Experiment { id: string; name: string; historical_runs: number }
export interface RunSummary {
  id: string
  name: string
  experiment_id: string
  status: string
  started_at_ms: number
  tags: Record<string, string>
}
export interface RunList { items: RunSummary[]; next_token: string | null }
export interface RunDetail extends RunSummary {
  metrics: Record<string, number>
  parameters: Record<string, string>
}
export interface ModelVersion {
  name: string
  version: string
  run_id: string
  status: string
  created_at_ms: number
  tags: Record<string, string>
  aliases: string[]
}
