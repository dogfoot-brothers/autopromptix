import axios from 'axios'

const api = axios.create({ baseURL: '/api' })

export interface SystemStats {
  total_functions: number
  total_test_pools: number
  total_test_cases: number
  total_calls: number
  failed_calls: number
  total_runs: number
  total_results: number
  passed_results: number
  provider: string
  is_mock: boolean
  system_status: string
}

/** One test run, without its individual results. Scores are 0 to 1. */
export interface RunSummary {
  run_id: string
  function_id: string
  /** UTC, as "YYYY-MM-DD HH:MM:SS". */
  timestamp: string
  initial_score: number
  best_score: number
  target_score: number
  case_count: number
}

export interface FunctionInfo {
  id: string
  name: string
  module: string
  registered: boolean
  metadata: { description?: string; [key: string]: unknown }
  stats: {
    execution_count: number
    failure_count: number
    avg_execution_time: number | null
    improvement_count: number
    test_count: number
    avg_score: number
    latest_run: { initial_score: number; best_score: number; timestamp: string } | null
  }
  has_test_pool: boolean
  test_pool_info: { total_cases: number; description: string } | null
}

export interface Improvement {
  id: number
  original_prompt: string
  improved_prompt: string
  improvement_reason: string
  performance_score: number
  /** null: the improvement was proposed but never measured. */
  baseline_score: number | null
  timestamp: string
}

export interface FunctionDetails extends FunctionInfo {
  current_prompt: string | null
  runs: RunSummary[]
  improvements: Improvement[]
}

export interface TestResult {
  test_name: string
  prompt_version: string
  input: unknown
  expected_output: unknown
  actual_output: unknown
  score: number
  success: boolean
  passed: boolean
  error: string | null
  duration: number
}

export interface RunReport {
  run_id: string
  function_id: string
  target_score: number
  case_count: number
  results: TestResult[]
  versions: {
    version: string
    score: number
    scoring_errors?: number
    passed_cases: number
    prompt: string | null
    parameters: Record<string, unknown>
  }[]
  initial_prompt: string | null
  best_prompt: string | null
  initial_score: number
  best_score: number
  best_parameters: Record<string, unknown>
  notes: string[]
  passed: boolean
  improved: boolean
}

export interface TestPool {
  name: string
  description: string
  category: string
  stats: { total_cases: number }
}

export interface TestCase {
  id: string
  input: unknown
  expected_output: unknown
  description: string
}

export interface PoolDetails extends TestPool {
  test_cases: TestCase[]
}

export interface NewTestCase {
  input: string
  expected_output: string
  description: string
}

export interface OptimizationRequest {
  user_input: string
  expected_output: string
  product_name: string
  exclude_keywords: string[]
  custom_mutators: string[]
}

export interface OptimizationExample {
  title: string
  description: string
  data: OptimizationRequest
}

export interface Trial {
  name: string
  prompt: string
  output: string
  score: number
  breakdown: Record<string, number>
  method: string
  reasoning: string
}

export interface OptimizationResult {
  best_prompt: string
  best_output: string
  best_score: number
  best_variant: string
  initial_score: number | null
  score_improvement: number | null
  all_trials: Trial[]
  provider: string
  is_mock: boolean
}

const functionPath = (id: string) => `/functions/${encodeURIComponent(id)}`
const poolPath = (name: string) => `/test-pools/${encodeURIComponent(name)}`

export const getStats = async () => (await api.get<SystemStats>('/stats')).data

export const getRecentRuns = async () =>
  (await api.get<{ recent_runs: RunSummary[] }>('/analytics/summary')).data.recent_runs

export const getFunctions = async () =>
  (await api.get<{ functions: FunctionInfo[] }>('/functions')).data.functions

export const getFunction = async (id: string) =>
  (await api.get<FunctionDetails>(functionPath(id))).data

export const runTest = async (id: string, autoImprove: boolean) =>
  (await api.post<RunReport>(`${functionPath(id)}/test`, { auto_improve: autoImprove })).data

export const getRun = async (runId: string) => (await api.get<RunReport>(`/runs/${runId}`)).data

export const getTestPools = async () =>
  (await api.get<{ pools: TestPool[] }>('/test-pools')).data.pools

export const getPoolDetails = async (name: string) =>
  (await api.get<PoolDetails>(poolPath(name))).data

export const createPool = async (pool: {
  name: string
  description: string
  category: string
  test_cases: NewTestCase[]
}) => {
  await api.post('/test-pools', pool)
}

export const addPoolCase = async (name: string, testCase: NewTestCase) => {
  await api.post(`${poolPath(name)}/cases`, testCase)
}

export const deletePool = async (name: string) => {
  await api.delete(poolPath(name))
}

export const getExamples = async () =>
  (await api.get<{ examples: OptimizationExample[] }>('/prompt-optimization/examples')).data.examples

/** The server's own explanation of a failed request, if it sent one. */
export const errorMessage = (error: unknown): string => {
  if (axios.isAxiosError(error)) {
    if (typeof error.response?.data?.error === 'string') return error.response.data.error
    if (!error.response) return 'The AutoPromptix server cannot be reached.'
  }
  return error instanceof Error ? error.message : String(error)
}
