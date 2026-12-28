/** Analysis of runs, comparison and refactoring of prompts, and monitoring. */
import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import * as api from '../services/api'

vi.mock('../services/api', async (original) => {
  const real = await original<typeof api>()
  const mocked = Object.fromEntries(
    Object.entries(real).map(([name, value]) => [name, name === 'errorMessage' ? value : vi.fn()]),
  )
  return mocked as typeof api
})

type Handler = (data?: unknown) => void

const socket = vi.hoisted(() => ({
  handlers: {} as Record<string, Handler>,
  emit: vi.fn(),
  disconnect: vi.fn(),
  on(name: string, handler: Handler) {
    this.handlers[name] = handler
  },
}))
vi.mock('socket.io-client', () => ({ io: () => socket }))

const mocks = vi.mocked(api)
const NOW = '2026-01-02 03:04:05'

const open = (path: string) =>
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  )

beforeEach(() => {
  vi.resetAllMocks()
  socket.handlers = {}
  window.scrollTo = vi.fn()
})

describe('Monitoring', () => {
  const figures = { calls: 4, failures: 1, median_seconds: 1.5, slow_seconds: 3 }
  const call: api.MonitoredCall = {
    id: 1,
    function_id: 'app.greet',
    timestamp: NOW,
    seconds: 1.5,
    success: true,
    error: null,
    unusual: null,
  }
  const alert: api.MonitoringAlert = {
    id: 7,
    function_id: 'app.greet',
    kind: 'failures',
    status: 'open',
    message: 'app.greet fails more often than before.',
    timestamp: NOW,
    closed: null,
    username: null,
  }
  const overview: api.MonitoringOverview = {
    minutes: 60,
    total: figures,
    truncated: false,
    functions: [
      { ...figures, function_id: 'app.greet', unusual: 2, last_call: NOW, calls_missing: 46, alerts: 0 },
    ],
    timeline: [
      { ...figures, start: NOW },
      { calls: 1, failures: 1, median_seconds: null, slow_seconds: null, start: '2026-01-02 04:04:05' },
    ],
    recent_calls: [call],
    alerts: [alert],
    limits: { recent: 20, past: 30, failures_in_a_row: 5 },
  }

  beforeEach(() => {
    mocks.getMonitoring.mockResolvedValue(overview)
    mocks.getAlerts.mockResolvedValue([
      alert,
      { ...alert, id: 6, status: 'accepted', closed: NOW, username: 'ann', message: 'An old one.' },
    ])
    mocks.getFunctions.mockResolvedValue([{ id: 'app.greet' } as api.FunctionInfo])
  })

  it('shows what is used of the budgets for ordinary calls', async () => {
    const budget: api.Budget = {
      id: 3,
      amount: 100,
      unit: 'tokens',
      period: 'day',
      function_id: '',
      warn_at: 0.8,
      unknown_usage: 'allow',
      covers: 'calls',
      description: '100 tokens per day for ordinary calls of all functions',
      spent: 90,
      unknown: false,
      state: 'warning',
    }
    mocks.getMonitoring.mockResolvedValue({ ...overview, budgets: [budget] })
    open('/monitoring')
    expect(await screen.findByText(/90 tokens \(90%\)/)).toBeTruthy()
    expect(screen.getByText('Nearly used up')).toBeTruthy()
  })

  it('says how to set a limit for the cost', async () => {
    open('/monitoring')
    expect(await screen.findByText(/No limit is set/)).toBeTruthy()
  })

  it('shows problems, numbers and what is missing to judge', async () => {
    open('/monitoring')
    expect(await screen.findByText(/fails more often than before/)).toBeTruthy()
    expect(screen.getByText('46 more calls needed to judge')).toBeTruthy()
    expect(screen.getByText('accepted as normal by ann')).toBeTruthy()
    expect(screen.getByRole('img', { name: /without a failure in 2 parts/ })).toBeTruthy()
    // Nothing succeeded in the second part, so it has no time.
    expect(screen.getByRole('img', { name: /Median seconds per call in 1 parts/ })).toBeTruthy()
    expect(screen.getByText(/the last 20 calls with at least 30 before them/)).toBeTruthy()
  })

  it('shows new calls as they come', async () => {
    open('/monitoring')
    await screen.findByText('Not connected')
    act(() => socket.handlers.connect())
    expect(screen.getByText('Live')).toBeTruthy()
    expect(socket.emit).toHaveBeenCalledWith('watch_calls')
    act(() =>
      socket.handlers.calls({
        calls: [
          { ...call, unusual: 'empty' }, // The one that is shown already.
          { ...call, id: 2, success: false, error: 'TimeoutError', unusual: 'failed' },
        ],
      }),
    )
    const rows = within(screen.getByRole('table', { name: 'Newest calls' })).getAllByRole('row')
    expect(rows).toHaveLength(3)
    expect(rows[1].textContent).toContain('TimeoutError')
    expect(rows[2].textContent).toContain('Empty answer')
    act(() => socket.handlers.disconnect())
    expect(screen.getByText('Not connected')).toBeTruthy()
  })

  it('loads again for an alert, another period and after accepting', async () => {
    open('/monitoring')
    await screen.findByText(/fails more often than before/)
    await act(async () => socket.handlers.event({ event: 'run.passed' }))
    expect(mocks.getMonitoring).toHaveBeenCalledTimes(1)
    await act(async () => socket.handlers.event({ event: 'alert.opened' }))
    expect(mocks.getMonitoring).toHaveBeenCalledTimes(2)
    await userEvent.click(screen.getByRole('button', { name: /Accept as normal/ }))
    expect(mocks.acceptAlert).toHaveBeenCalledWith(7)
    await userEvent.click(screen.getByRole('combobox', { name: 'Period' }))
    await userEvent.click(screen.getByRole('option', { name: 'Last 7 days' }))
    await waitFor(() => expect(mocks.getMonitoring).toHaveBeenLastCalledWith(10080, undefined))
  })

  it('says that there are no calls yet', async () => {
    const none = { calls: 0, failures: 0, median_seconds: null, slow_seconds: null }
    mocks.getMonitoring.mockResolvedValue({
      ...overview, total: none, functions: [], timeline: [], recent_calls: [], alerts: [],
    })
    mocks.getAlerts.mockResolvedValue([])
    open('/monitoring')
    expect(await screen.findByText('No open problems.')).toBeTruthy()
    expect(screen.getByText('No calls in this period.')).toBeTruthy()
  })
})

describe('A function', () => {
  const run: api.RunSummary = {
    run_id: 'r1',
    function_id: 'app.greet',
    timestamp: NOW,
    initial_score: 0.4,
    best_score: 0.4,
    target_score: 0.8,
    case_count: 1,
  }
  const diagnosis: api.Diagnosis = {
    test_name: 'case_1',
    kind: 'extra_text',
    label: 'Extra text around the right answer',
    explanation: 'It is in the answer.',
    suggestion: 'Reply with only the word.',
    method: 'rules',
  }
  const variant = { errors: 0, passed_cases: 1, average_seconds: 1 }
  const comparison: api.Comparison = {
    comparison_id: 'c1',
    timestamp: NOW,
    group_by: 'tag',
    case_count: 1,
    repeat: 1,
    is_mock: false,
    variants: [
      { ...variant, label: 'Prompt in the code', score: 0.4 },
      { ...variant, label: 'Version 2', score: 0.9, cost: 0.5 },
    ],
    scenarios: [
      {
        name: 'All cases',
        cases: 1,
        scores: [
          { score: 0.4, passed_cases: 0, complete: true },
          { score: 0.9, passed_cases: 1, complete: true },
        ],
        best: 1,
        clear: false,
      },
    ],
    cases: [
      {
        test_name: 'case_1',
        input: 'hi',
        expected_output: 'Hello',
        answers: [
          { actual_output: 'Bye', score: 0.4, passed: false, error: null, diagnosis: 'Wrong content' },
          { actual_output: 'Hello', score: 0.9, passed: true, error: null, diagnosis: null },
        ],
      },
    ],
    notes: ['A note.'],
  }

  beforeEach(() => {
    mocks.getFunction.mockResolvedValue({
      id: 'app.greet',
      name: 'greet',
      module: 'app',
      registered: true,
      metadata: {},
      stats: {} as api.FunctionDetails['stats'],
      has_test_pool: false,
      test_pool_info: null,
      current_prompt: null,
      runs: [run],
      improvements: [],
    })
    mocks.getRun.mockResolvedValue({
      ...run,
      results: [],
      versions: [],
      initial_prompt: null,
      best_prompt: null,
      best_parameters: {},
      notes: [],
      passed: false,
      improved: false,
    })
    mocks.getPrompts.mockResolvedValue([
      { version: 2, prompt: 'x', source: 'user', note: null, username: null, score: null, timestamp: NOW },
    ])
    mocks.getComments.mockResolvedValue([])
    mocks.getComparisons.mockResolvedValue([])
  })

  it('explains how far a score can be trusted and why cases failed', async () => {
    mocks.getRun.mockResolvedValue({
      ...(await mocks.getRun('r1')),
      results: [
        {
          test_name: 'case_1',
          prompt_version: 'v0',
          input: 'the input',
          expected_output: 'Hello',
          actual_output: 'Hello you',
          score: 0,
          success: true,
          passed: false,
          error: null,
        } as api.TestResult,
      ],
    })
    mocks.getRunAnalysis.mockResolvedValue({
      quality: {
        trust: 0.21,
        level: 'low',
        pass_interval: [0, 0.8],
        attempts: 1,
        spread: null,
        reasons: [{ kind: 'few_cases', severity: 'warning', message: 'Only one case.' }],
      },
      diagnoses: [diagnosis],
    })
    mocks.explainRun.mockResolvedValue({
      diagnoses: [{ ...diagnosis, suggestion: 'The LLM says so.', method: 'llm' }],
      note: null,
    })
    open('/functions/app.greet')
    expect(await screen.findByText(/can hardly be trusted \(0.21 of 1\)/)).toBeTruthy()
    expect(screen.getByText('Only one case.')).toBeTruthy()
    const failed = screen.getByRole('table', { name: 'Why cases failed' })
    expect(within(failed).getByText('the input')).toBeTruthy()
    expect(screen.getByText('Reply with only the word.')).toBeTruthy()
    await userEvent.click(screen.getByRole('button', { name: /Ask the LLM/ }))
    expect(await screen.findByText('The LLM says so.')).toBeTruthy()
  })

  it('compares prompts per scenario', async () => {
    mocks.compareVersions.mockResolvedValue(comparison)
    open('/functions/app.greet')
    const compare = await screen.findByRole('button', { name: 'Compare' })
    expect(compare).toHaveProperty('disabled', true)
    await userEvent.click(await screen.findByRole('checkbox', { name: 'v2' }))
    await userEvent.type(screen.getByRole('textbox', { name: /Models/ }), 'openai, gemini')
    mocks.getComparisons.mockResolvedValue([comparison])
    await userEvent.click(compare)
    expect(await screen.findByText(/Prompt in the code unknown; Version 2 \$0.50/)).toBeTruthy()
    expect(mocks.compareVersions).toHaveBeenCalledWith('app.greet', {
      versions: [2],
      models: ['openai', 'gemini'],
      group_by: 'tag',
      repeat: 1,
    })
    const table = await screen.findByRole('table', { name: 'Scores per scenario' })
    expect(within(table).getByText('Version 2, but that can be chance')).toBeTruthy()
    expect(screen.getByText('A note.')).toBeTruthy()
    mocks.getComparison.mockResolvedValue({ ...comparison, notes: ['Loaded again.'] })
    await userEvent.click(await screen.findByRole('button', { name: /Prompt in the code \/ Ver/ }))
    expect(await screen.findByText('Loaded again.')).toBeTruthy()
  })

  it('measures suggestions for the prompt', async () => {
    mocks.getRefactoring.mockResolvedValue({
      prompt: 'Please greet.',
      suggestions: [{ kind: 'wordy', message: 'Too wordy.', details: ['1 word fewer'], prompt: 'Greet.' }],
    })
    mocks.testRefactoring.mockResolvedValue({
      prompt: 'Greet.',
      changed: true,
      saved_version: 3,
      original_score: 0.4,
      score: 0.5,
      words_before: 2,
      words_after: 1,
      steps: [{ kind: 'wordy', message: 'Too wordy.', score: 0.5, score_before: 0.4, adopted: true }],
      notes: [],
    })
    open('/functions/app.greet')
    await userEvent.click(await screen.findByRole('button', { name: 'Measure the suggestions' }))
    expect(await screen.findByText(/Saved as version 3: 1 instead of 2 words/)).toBeTruthy()
    expect(screen.getByText(/Adopted: Too wordy/)).toBeTruthy()
    // The history and the comparison show the new version.
    await waitFor(() => expect(mocks.getPrompts).toHaveBeenCalledTimes(4))
  })

  it('shows where failures concentrate', async () => {
    mocks.getFailurePatterns.mockResolvedValue({
      runs: 2,
      cases: 10,
      failed_cases: 5,
      diagnoses: [{ kind: 'empty', label: 'Empty answer', cases: 5, examples: ['case_1'] }],
      groups: [
        {
          dimension: 'tag', value: 'long', cases: 5, failed: 5, other_cases: 5, other_failed: 0,
          concentrated: true,
        },
      ],
      concentrations: ['5 of 5 cases with the tag "long" fail.'],
    })
    open('/functions/app.greet')
    expect(await screen.findByText(/with the tag "long" fail/)).toBeTruthy()
    expect(screen.getByText('5 of 5 (100%)')).toBeTruthy()
    expect(mocks.getFailurePatterns).toHaveBeenCalledWith('app.greet')
  })
})
