import axios from 'axios'

const api = axios.create({ baseURL: '/api/v1' })

const SESSION_END = 'autopromptix-session-end'

api.interceptors.response.use(undefined, (error) => {
  // The session ran out or an admin ended it. A wrong password at the login is something else.
  if (axios.isAxiosError(error) && error.response?.status === 401) {
    if (error.config?.url !== '/auth/login') window.dispatchEvent(new Event(SESSION_END))
  }
  return Promise.reject(error)
})

/** Calls `listener` when the server wants a new login. Returns how to stop that. */
export const onSessionEnd = (listener: () => void) => {
  window.addEventListener(SESSION_END, listener)
  return () => window.removeEventListener(SESSION_END, listener)
}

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
  /** Where cases came from. Without a version, its file was edited by hand. */
  pool_name?: string | null
  pool_version?: number | null
  /** A budget ended it before every case was measured. The scores are those of the others. */
  incomplete?: boolean | number | null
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
    latest_run: Pick<
      RunSummary,
      'initial_score' | 'best_score' | 'target_score' | 'timestamp'
    > | null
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
    /** Runs of older versions lack these. null: unknown. */
    input_tokens?: number | null
    output_tokens?: number | null
    incomplete?: boolean
    /** false: it scored higher, but not clearly so when it was measured again. */
    confirmed?: boolean | null
    /** It scored higher, but not clearly higher on the cases that the LLM did not see. */
    overfitted?: boolean
  }[]
  initial_prompt: string | null
  best_prompt: string | null
  initial_score: number
  best_score: number
  best_parameters: Record<string, unknown>
  notes: string[]
  passed: boolean
  improved: boolean
  test_pool?: { name: string; version: number; modified: boolean } | null
  /** The cases that the LLM did not see when it wrote prompts, and the scores on them. */
  held_out?: { cases: string[]; initial_score: number; best_score: number } | null
  /** Runs of older versions lack these. */
  stopped?: string | null
  incomplete?: RunSummary['incomplete']
  usage?: UsageSummary & { by_purpose: (UsageSummary & { purpose: string })[] }
}

/** Tokens and cost of some LLM calls. null: unknown. */
export interface UsageSummary {
  calls: number
  failed_calls: number
  /** Calls that did not tell their tokens. */
  unknown_calls: number
  input_tokens: number | null
  output_tokens: number | null
  tokens: number | null
  /** US dollars. Too low if `cost_complete` is false. */
  cost: number | null
  cost_complete: boolean
  average_seconds: number | null
  saved_calls: number
  saved_tokens: number
  saved_cost: number | null
}

export interface UsageStatistics {
  /** First and last day, UTC. */
  since: string
  until: string
  totals: UsageSummary
  by_day: (UsageSummary & { day: string })[]
  by_model: (UsageSummary & { model: string | null })[]
  by_function: (UsageSummary & { function_id: string | null })[]
  by_purpose: (UsageSummary & { purpose: string })[]
  models_without_price: string[]
}

/** All LLM calls of one call of a function, or a single one for other work. */
export interface UsageCall extends UsageSummary {
  id: string
  timestamp: string
  function_id: string | null
  purpose: string
  run_id: string | null
  models: string[]
  /** How long the LLM took, all requests together. */
  seconds: number | null
}

export interface UsageCalls {
  /** The newest first. */
  calls: UsageCall[]
  /** Whether there are older ones. */
  more: boolean
}

export interface UsageSuggestion {
  function_id: string
  /** null: it comes from calls or a comparison. */
  run_id: string | null
  kind: string
  message: string
}

/** US dollars for a million tokens. */
export interface Price {
  model: string
  input_price: number
  output_price: number
  cached_input_price: number | null
  cache_write_price: number | null
}

export interface NewBudget {
  amount: number
  unit: string
  period: string
  function_id: string
  warn_at: number
  unknown_usage: string
  /** "calls": for the ordinary calls of functions. Only warns. */
  covers?: 'tests' | 'calls'
}

export interface Budget extends NewBudget {
  id: number
  description: string
  /** null for budgets per run: each one starts anew. */
  spent: number | null
  /** More was used that cannot be counted. */
  unknown: boolean
  state: 'ok' | 'warning' | 'exceeded' | 'unknown'
}

export interface TestPool {
  name: string
  description: string
  category: string
  stats: { total_cases: number }
}

export type CaseType = 'test_cases' | 'edge_cases' | 'negative_cases'
export type Priority = 'high' | 'normal' | 'low'

/** What a person can change in a test case. */
export interface CaseFields {
  input: unknown
  expected_output: unknown
  description: string
  weight: number
  tags: string[]
  priority: Priority
  category: string
  type: CaseType
}

export interface TestCase extends CaseFields {
  id: string
}

export interface PoolDetails extends TestPool {
  version: number
  /** The file was edited by hand since that version. */
  modified: boolean
  test_cases: TestCase[]
}

export interface PoolTemplate {
  name: string
  title: string
  description: string
  advice: string
  total_cases: number
}

/** Several changes that become one version of the pool. */
export interface PoolChanges {
  add?: Partial<CaseFields>[]
  update?: ({ id: string } & Partial<CaseFields>)[]
  remove?: string[]
  note?: string
  /** The version on the screen. If somebody changed the same case since then, the server refuses. */
  base_version?: number
}

export interface PoolIssue {
  kind: string
  severity: 'error' | 'warning' | 'info'
  message: string
  case_ids: string[]
}

export interface GeneratedCases {
  cases: Partial<CaseFields>[]
  message: string
  is_mock?: boolean
  function_id: string | null
}

export interface Classification {
  changes: {
    id: string
    input: unknown
    before: { category: string; tags: string[] }
    category: string
    tags: string[]
  }[]
  message: string
  method: 'llm' | 'rules' | 'none'
}

export interface Priorities {
  changes: {
    id: string
    input: unknown
    before: string
    priority: 'high' | 'normal' | 'low'
    why: string
  }[]
  message: string
}

export interface PoolVersion {
  version: number
  created: string | null
  author: string | null
  note: string | null
  total_cases: number
}

export interface PoolVersions {
  current: number | null
  modified: boolean
  versions: PoolVersion[]
}

export interface PoolDifference {
  details: Record<string, { before: string; after: string }>
  added: TestCase[]
  removed: TestCase[]
  changed: { id: string; fields: (keyof CaseFields)[]; before: TestCase; after: TestCase }[]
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

export type Role = 'viewer' | 'member' | 'admin'

export interface User {
  username: string
  role: Role
  created: string
}

export interface ApiToken {
  id: number
  name: string
  created: string
}

export interface PromptVersion {
  version: number
  prompt: string
  source: string
  note: string | null
  username: string | null
  /** null: it was never measured. */
  score: number | null
  timestamp: string
}

export interface Comment {
  id: number
  username: string | null
  text: string
  timestamp: string
}

export interface Activity {
  id: number
  username: string | null
  action: string
  target: string
  detail: string
  timestamp: string
}

export interface Insight {
  kind: string
  severity: 'warning' | 'info'
  function_id: string | null
  message: string
}

export interface Day {
  date: string
  runs: number
  average_score: number
  average_best_score: number
  success_rate: number
}

export interface Webhook {
  id: number
  url: string
  events: string[]
  last_status: string | null
}

export interface Diagnosis {
  test_name: string
  kind: string
  label: string
  explanation: string
  suggestion: string
  method: 'rules' | 'llm'
}

export interface Quality {
  /** 0 to 1. */
  trust: number
  level: 'high' | 'medium' | 'low' | 'none'
  /** Where the share of passed cases probably lies. */
  pass_interval: [number, number]
  attempts: number
  spread: number | null
  reasons: { kind: string; severity: 'warning' | 'info'; message: string }[]
}

export interface FailurePatterns {
  runs: number
  cases: number
  failed_cases: number
  diagnoses: { kind: string; label: string; cases: number; examples: string[] }[]
  groups: {
    dimension: string
    value: string
    cases: number
    failed: number
    other_cases: number
    other_failed: number
    concentrated: boolean
  }[]
  concentrations: string[]
}

export interface Comparison {
  comparison_id: string
  timestamp: string
  group_by: 'tag' | 'type'
  case_count: number
  repeat: number
  is_mock: boolean
  variants: {
    label: string
    score: number
    passed_cases: number
    errors: number
    average_seconds: number
    /** US dollars for all cases. null: unknown. Missing in old comparisons. */
    cost?: number | null
  }[]
  scenarios: {
    name: string
    cases: number
    scores: { score: number | null; passed_cases: number; complete: boolean }[]
    /** Position of the leading variant. null: no one leads. */
    best: number | null
    /** Whether the lead is too large to be chance. */
    clear: boolean
  }[]
  /** Only in a single comparison, not in the list. */
  cases?: {
    test_name: string
    input: unknown
    expected_output: unknown
    answers: {
      actual_output: unknown
      score: number
      passed: boolean
      error: string | null
      diagnosis: string | null
    }[]
  }[]
  notes: string[]
}

export interface ComparisonRequest {
  versions: number[]
  models: string[]
  group_by: 'tag' | 'type'
  repeat: number
}

export interface PromptSuggestion {
  kind: string
  message: string
  details: string[]
  /** The new prompt, if a rule can write it. */
  prompt: string | null
}

export interface RefactoringResult {
  prompt: string
  changed: boolean
  saved_version: number | null
  original_score: number
  score: number
  words_before: number
  words_after: number
  steps: { kind: string; message: string; score: number; score_before: number; adopted: boolean }[]
  notes: string[]
}

export interface Figures {
  calls: number
  failures: number
  /** null: no call succeeded. */
  median_seconds: number | null
  slow_seconds: number | null
}

export interface MonitoredCall {
  id: number
  function_id: string
  timestamp: string
  seconds: number
  success: boolean
  error: string | null
  unusual: string | null
}

export interface MonitoringAlert {
  id: number
  function_id: string
  kind: string
  status: 'open' | 'resolved' | 'accepted'
  message: string
  timestamp: string
  closed: string | null
  username: string | null
}

export interface MonitoringOverview {
  minutes: number
  total: Figures
  truncated: boolean
  functions: (Figures & {
    function_id: string
    unusual: number
    last_call: string | null
    calls_missing: number
    alerts: number
  })[]
  timeline: (Figures & { start: string })[]
  recent_calls: MonitoredCall[]
  alerts: MonitoringAlert[]
  /** Those for ordinary calls. */
  budgets?: Budget[]
  limits: { recent: number; past: number; failures_in_a_row: number }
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
  template?: string
}) => {
  await api.post('/test-pools', pool)
}

export const getPoolTemplates = async () =>
  (await api.get<{ templates: PoolTemplate[] }>('/pool-templates')).data.templates

export const changePool = async (
  name: string,
  change: { description: string; category: string; base_version: number },
) => {
  await api.patch(poolPath(name), change)
}

export const changePoolCases = async (name: string, changes: PoolChanges) => {
  await api.post(`${poolPath(name)}/changes`, changes)
}

export const importPool = async (
  name: string,
  file: { content: string; format: string; replace: boolean },
) =>
  (
    await api.post<{ added: number; updated: number; unchanged: number }>(
      `${poolPath(name)}/import`,
      file,
    )
  ).data

export const getPoolQuality = async (name: string) =>
  (await api.get<{ issues: PoolIssue[] }>(`${poolPath(name)}/quality`)).data.issues

export const generateCases = async (name: string, count: number, instructions: string) =>
  (await api.post<GeneratedCases>(`${poolPath(name)}/generate`, { count, instructions })).data

/** Asks the LLM about the expected outputs. */
export const checkOutputs = async (name: string) =>
  (
    await api.post<{ issues: PoolIssue[]; message: string; is_mock: boolean }>(
      `${poolPath(name)}/quality`,
      {},
    )
  ).data

export const prioritizeCases = async (name: string, overwrite: boolean) =>
  (await api.post<Priorities>(`${poolPath(name)}/prioritize`, { overwrite })).data

/** Without a function: the one that uses the pool. */
export const casesFromCalls = async (
  name: string,
  count: number,
  functionId: string,
  onlyFailed: boolean,
) =>
  (
    await api.post<GeneratedCases>(`${poolPath(name)}/from-calls`, {
      count,
      only_failed: onlyFailed,
      ...(functionId && { function_id: functionId }),
    })
  ).data

export const classifyCases = async (name: string, method: 'auto' | 'rules', overwrite: boolean) =>
  (await api.post<Classification>(`${poolPath(name)}/classify`, { method, overwrite })).data

export const getPoolVersions = async (name: string) =>
  (await api.get<PoolVersions>(`${poolPath(name)}/versions`)).data

export const comparePoolVersions = async (name: string, from: number, to: number) =>
  (
    await api.get<PoolDifference>(`${poolPath(name)}/versions/compare`, { params: { from, to } })
  ).data

export const restorePoolVersion = async (name: string, version: number, base_version?: number) => {
  await api.post(`${poolPath(name)}/versions/${version}/restore`, { base_version })
}

export const deletePool = async (name: string) => {
  await api.delete(poolPath(name))
}

export const getExamples = async () =>
  (await api.get<{ examples: OptimizationExample[] }>('/prompt-optimization/examples')).data.examples

export const getMe = async () =>
  (await api.get<{ login_required: boolean; user: User | null }>('/auth/me')).data

export const login = async (username: string, password: string) => {
  await api.post('/auth/login', { username, password })
}

export const logout = async () => {
  await api.post('/auth/logout', {})
}

export const changePassword = async (current_password: string, new_password: string) => {
  await api.post('/auth/password', { current_password, new_password })
}

export const getTokens = async () =>
  (await api.get<{ tokens: ApiToken[] }>('/auth/tokens')).data.tokens

export const createToken = async (name: string) =>
  (await api.post<ApiToken & { token: string }>('/auth/tokens', { name })).data

export const deleteToken = async (id: number) => {
  await api.delete(`/auth/tokens/${id}`)
}

const userPath = (username: string) => `/users/${encodeURIComponent(username)}`

export const getUsers = async () => (await api.get<{ users: User[] }>('/users')).data.users

export const addUser = async (username: string, password: string, role: Role) => {
  await api.post('/users', { username, password, role })
}

export const changeUser = async (username: string, change: { role?: Role; password?: string }) => {
  await api.patch(userPath(username), change)
}

export const removeUser = async (username: string) => {
  await api.delete(userPath(username))
}

export const getActivity = async () =>
  (await api.get<{ activity: Activity[] }>('/activity')).data.activity

export const getComments = async (runId: string) =>
  (await api.get<{ comments: Comment[] }>(`/runs/${runId}/comments`)).data.comments

export const addComment = async (runId: string, text: string) => {
  await api.post(`/runs/${runId}/comments`, { text })
}

export const getPrompts = async (id: string) =>
  (await api.get<{ prompts: PromptVersion[] }>(`${functionPath(id)}/prompts`)).data.prompts

export const savePrompt = async (id: string, prompt: string, note: string) => {
  await api.post(`${functionPath(id)}/prompts`, { prompt, note })
}

export const comparePrompts = async (id: string, from: number, to: number) =>
  (await api.get<{ diff: string }>(`${functionPath(id)}/prompts/diff`, { params: { from, to } }))
    .data

export const testPrompt = async (id: string, version: number) =>
  (await api.post<RunReport>(`${functionPath(id)}/prompts/${version}/test`, {})).data

export const getInsights = async (functionId?: string) =>
  (
    await api.get<{ insights: Insight[] }>('/analytics/insights', {
      params: { function_id: functionId },
    })
  ).data.insights

export const getTimeline = async (days: number) =>
  (await api.get<{ timeline: Day[] }>('/analytics/timeline', { params: { days } })).data.timeline

export const getWebhooks = async () =>
  (await api.get<{ webhooks: Webhook[]; events: string[] }>('/webhooks')).data

export const addWebhook = async (url: string, events: string[]) =>
  (await api.post<Webhook & { secret: string }>('/webhooks', { url, events })).data

export const testWebhook = async (id: number) => {
  await api.post(`/webhooks/${id}/test`, {})
}

export const deleteWebhook = async (id: number) => {
  await api.delete(`/webhooks/${id}`)
}

export const getRunAnalysis = async (runId: string) =>
  (await api.get<{ quality: Quality; diagnoses: Diagnosis[] }>(`/runs/${runId}/analysis`)).data

export const explainRun = async (runId: string) =>
  (await api.post<{ diagnoses: Diagnosis[]; note: string | null }>(`/runs/${runId}/explain`, {}))
    .data

export const getFailurePatterns = async (functionId?: string) =>
  (await api.get<FailurePatterns>('/analytics/failures', { params: { function_id: functionId } }))
    .data

export const getComparisons = async (id: string) =>
  (await api.get<{ comparisons: Comparison[] }>(`${functionPath(id)}/comparisons`)).data.comparisons

export const getComparison = async (comparisonId: string) =>
  (await api.get<Comparison>(`/comparisons/${comparisonId}`)).data

export const compareVersions = async (id: string, request: ComparisonRequest) =>
  (await api.post<Comparison>(`${functionPath(id)}/comparisons`, request)).data

export const getRefactoring = async (id: string) =>
  (
    await api.get<{ prompt: string | null; suggestions: PromptSuggestion[] }>(
      `${functionPath(id)}/refactoring`,
    )
  ).data

export const testRefactoring = async (id: string) =>
  (await api.post<RefactoringResult>(`${functionPath(id)}/refactoring`, {})).data

export const getMonitoring = async (minutes: number, functionId?: string) =>
  (await api.get<MonitoringOverview>('/monitoring', { params: { minutes, function_id: functionId } }))
    .data

export const getAlerts = async (functionId?: string) =>
  (
    await api.get<{ alerts: MonitoringAlert[] }>('/monitoring/alerts', {
      params: { function_id: functionId },
    })
  ).data.alerts

export const acceptAlert = async (id: number) => {
  await api.post(`/monitoring/alerts/${id}/accept`, {})
}

export const getUsage = async (days: number) =>
  (await api.get<UsageStatistics>('/usage', { params: { days } })).data

export const getUsageCalls = async (days: number) =>
  (await api.get<UsageCalls>('/usage/calls', { params: { days } })).data

export const getUsageSuggestions = async () =>
  (await api.get<{ suggestions: UsageSuggestion[] }>('/usage/suggestions')).data.suggestions

export const getPrices = async () =>
  (await api.get<{ prices: Price[] }>('/usage/prices')).data.prices

export const setPrice = async (price: Price) => {
  await api.post('/usage/prices', price)
}

export const deletePrice = async (model: string) => {
  // The name can contain slashes, which are part of the path here.
  await api.delete(`/usage/prices/${model.split('/').map(encodeURIComponent).join('/')}`)
}

export const getBudgets = async () =>
  (await api.get<{ budgets: Budget[] }>('/budgets')).data.budgets

export const addBudget = async (budget: NewBudget) => {
  await api.post('/budgets', budget)
}

export const deleteBudget = async (id: number) => {
  await api.delete(`/budgets/${id}`)
}

/** Files to download. The browser sends the session along. */
export const reportUrl = () => '/api/v1/reports?format=html'
export const periodReportUrl = (days: number) => `/api/v1/reports/period?format=html&days=${days}`
export const poolExportUrl = (name: string, format: string) =>
  `/api/v1${poolPath(name)}/export?format=${format}`
export const runReportUrl = (runId: string) => `/api/v1/runs/${runId}/report?format=html`

export const usageReportUrl = (days: number) => `/api/v1/usage/report?format=html&days=${days}`

/** The server's own explanation of a failed request, if it sent one. */
export const errorMessage = (error: unknown): string => {
  if (axios.isAxiosError(error)) {
    if (typeof error.response?.data?.error === 'string') return error.response.data.error
    if (!error.response) return 'The AutoPromptix server cannot be reached.'
  }
  return error instanceof Error ? error.message : String(error)
}
