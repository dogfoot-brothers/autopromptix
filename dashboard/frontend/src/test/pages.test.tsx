import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { AxiosError, AxiosHeaders } from 'axios'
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

const serverError = (message: string) =>
  new AxiosError('failed', undefined, undefined, undefined, {
    status: 400,
    statusText: '',
    headers: {},
    config: { headers: new AxiosHeaders() },
    data: { error: message },
  })

const run: api.RunSummary = {
  run_id: 'r1',
  function_id: 'app.greet',
  timestamp: '2026-01-02 03:04:05',
  initial_score: 0.4,
  best_score: 0.9,
  target_score: 0.8,
  case_count: 1,
}

const details: api.FunctionDetails = {
  id: 'app.greet',
  name: 'greet',
  module: 'app',
  registered: true,
  metadata: { description: 'Greets people' },
  stats: {
    execution_count: 0,
    failure_count: 0,
    avg_execution_time: null,
    improvement_count: 0,
    test_count: 1,
    avg_score: 0.4,
    latest_run: {
      initial_score: 0.4,
      best_score: 0.9,
      target_score: 0.8,
      timestamp: run.timestamp,
    },
  },
  has_test_pool: false,
  test_pool_info: null,
  current_prompt: 'Say hello.',
  runs: [run],
  improvements: [],
}

const report: api.RunReport = {
  ...run,
  results: [
    {
      test_name: 'case_1',
      prompt_version: 'v0',
      input: { name: 'Ann' },
      expected_output: 'Hello Ann',
      actual_output: 'Bye',
      score: 0.4,
      success: true,
      passed: false,
      error: null,
      duration: 0.1,
    },
  ],
  versions: [
    { version: 'v0', score: 0.4, passed_cases: 0, prompt: null, parameters: {} },
    { version: 'v1', score: 0.9, passed_cases: 1, prompt: 'Say hello kindly.', parameters: {} },
  ],
  initial_prompt: 'Say hello.',
  best_prompt: 'Say hello kindly.',
  best_parameters: {},
  notes: [],
  passed: false,
  improved: true,
}

const open = (path: string) =>
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  )

beforeEach(() => {
  vi.resetAllMocks()
  socket.handlers = {}
  mocks.getExamples.mockResolvedValue([])
  mocks.getPrompts.mockResolvedValue([])
  mocks.getComments.mockResolvedValue([])
  mocks.getInsights.mockResolvedValue([])
  mocks.getFunctions.mockResolvedValue([])
  mocks.getRun.mockResolvedValue(report)
  window.scrollTo = vi.fn()
})

describe('Dashboard', () => {
  const stats: api.SystemStats = {
    total_functions: 3,
    total_test_pools: 0,
    total_test_cases: 0,
    total_calls: 0,
    failed_calls: 0,
    total_runs: 1,
    total_results: 4,
    passed_results: 3,
    provider: 'mock',
    is_mock: true,
    system_status: 'running',
  }

  it('shows totals, recent runs and the missing API key', async () => {
    mocks.getStats.mockResolvedValue(stats)
    mocks.getRecentRuns.mockResolvedValue([run])
    open('/')
    expect(await screen.findByText('75%')).toBeTruthy()
    expect(screen.getByText(/No LLM API key is set/)).toBeTruthy()
    expect(screen.getByRole('link', { name: 'app.greet' }).getAttribute('href')).toBe(
      '/functions/app.greet',
    )
  })

  it('says when the server cannot be reached and tries again', async () => {
    mocks.getStats.mockRejectedValueOnce(new AxiosError('Network Error'))
    mocks.getRecentRuns.mockResolvedValue([run])
    open('/')
    expect(await screen.findByText('The AutoPromptix server cannot be reached.')).toBeTruthy()
    mocks.getStats.mockResolvedValue(stats)
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByText('75%')).toBeTruthy()
    expect(screen.queryByText('The AutoPromptix server cannot be reached.')).toBeNull()
  })

  it('names what needs attention, the worst first, and the next step', async () => {
    const func = (name: string, score: number | null): api.FunctionInfo => ({
      ...details,
      id: `app.${name}`,
      name,
      stats: {
        ...details.stats,
        latest_run: score === null ? null : { ...details.stats.latest_run!, initial_score: score },
      },
    })
    mocks.getStats.mockResolvedValue(stats)
    mocks.getRecentRuns.mockResolvedValue([run])
    mocks.getFunctions.mockResolvedValue([
      func('fine', 0.9),
      func('fresh', null),
      func('low', 0.6),
      func('worst', 0.1),
      func('unsteady', 1),
      { ...func('retired', 0), registered: false },
    ])
    mocks.getInsights.mockResolvedValue([
      { kind: 'unstable', severity: 'warning', function_id: 'app.unsteady', message: 'Flaky.' },
      { kind: 'better_prompt', severity: 'info', function_id: 'app.low', message: 'Found.' },
      { kind: 'better_prompt', severity: 'info', function_id: 'app.fine', message: 'Also.' },
      { kind: 'pattern', severity: 'info', function_id: null, message: 'Roles help.' },
    ])
    open('/')
    const names = (links: HTMLElement[]) =>
      links.map((link) => link.getAttribute('aria-label') ?? link.textContent)
    const attention = within(await screen.findByRole('region', { name: 'Needs attention' }))
    await waitFor(() =>
      expect(names(attention.getAllByRole('link'))).toEqual([
        'worst', 'Look at the results: worst',
        'low', 'Take over the better prompt: low',
        'fresh', 'Run the first test: fresh',
        'unsteady', 'Look at the results: unsteady',
      ]),
    )
    expect(attention.getByText('Unstable cases')).toBeTruthy()
    expect(screen.getByText('3 of 5')).toBeTruthy()
    expect(screen.getByRole('region', { name: 'What tends to help' }).textContent).toContain(
      'Roles help.',
    )
  })

  it('stays useful without the insights', async () => {
    mocks.getStats.mockResolvedValue(stats)
    mocks.getRecentRuns.mockResolvedValue([run])
    mocks.getFunctions.mockResolvedValue([details])
    mocks.getInsights.mockRejectedValue(serverError('too slow'))
    open('/')
    expect(await screen.findByText('Insights are missing: too slow')).toBeTruthy()
    expect(screen.getByRole('link', { name: 'Look at the results: greet' })).toBeTruthy()
  })

  it('guides from an empty server to the first test', async () => {
    mocks.getStats.mockResolvedValue({ ...stats, total_runs: 0, total_results: 0 })
    mocks.getRecentRuns.mockResolvedValue([])
    const { unmount } = open('/')
    expect(await screen.findByText('Mark a function in your code')).toBeTruthy()
    expect(screen.getByText(/autopromptix serve --load/)).toBeTruthy()
    unmount()

    mocks.getFunctions.mockResolvedValue([details])
    open('/')
    expect(await screen.findByRole('link', { name: 'Show my functions' })).toBeTruthy()
    expect(screen.getAllByTitle('Done').length).toBe(2)
    expect(screen.queryByText(/autopromptix serve --load/)).toBeNull()
  })
})

describe('Functions', () => {
  const passed = {
    ...details,
    id: 'app.sort',
    name: 'sort',
    metadata: { description: 'Sorts letters' },
    stats: { ...details.stats, latest_run: { ...details.stats.latest_run!, initial_score: 0.95 } },
  }
  const retired = { ...details, id: 'old.f', name: 'f', registered: false }
  const names = () =>
    within(screen.getByRole('table', { name: 'Functions' }))
      .getAllByRole('link')
      .map((link) => link.textContent)

  it('lists functions with their latest score', async () => {
    mocks.getFunctions.mockResolvedValue([passed, details, retired])
    open('/functions')
    expect((await screen.findAllByText('0.40')).length).toBe(2)
    expect(screen.getAllByText('Not loaded').length).toBe(1)
    expect(screen.getAllByText('Below target').length).toBe(2)
    expect(names()).toEqual(['greet', 'sort', 'f'])
    expect(document.title).toBe('Functions - AutoPromptix')
  })

  it('finds, filters and sorts them', async () => {
    mocks.getFunctions.mockResolvedValue([passed, details, retired])
    open('/functions?sort=name')
    const search = await screen.findByLabelText('Search functions')
    expect(names()).toEqual(['f', 'greet', 'sort'])
    await userEvent.type(search, 'letters app')
    expect(names()).toEqual(['sort'])
    expect(screen.getByText('1 of 3')).toBeTruthy()

    await userEvent.clear(search)
    await userEvent.click(screen.getByRole('combobox', { name: 'Show' }))
    await userEvent.click(screen.getByRole('option', { name: 'Not loaded' }))
    expect(names()).toEqual(['f'])
    await userEvent.type(search, 'nothing')
    expect(screen.getByText('No function matches')).toBeTruthy()
  })

  it('runs a test and shows the better prompt', async () => {
    mocks.getFunction.mockResolvedValue(details)
    mocks.runTest.mockResolvedValue(report)
    open('/functions/app.greet')
    mocks.getRun.mockResolvedValue({ ...report, improved: false, best_prompt: 'Say hello.' })
    expect(await screen.findByText('Say hello.')).toBeTruthy()
    expect(screen.queryByRole('group', { name: 'Better prompt' })).toBeNull()
    expect(screen.getByRole('img', { name: /Score over 1 test runs, latest 0.40/ })).toBeTruthy()

    await userEvent.click(screen.getByRole('button', { name: 'Test and improve' }))
    expect(mocks.runTest).toHaveBeenCalledWith('app.greet', true)
    const better = await screen.findByRole('group', { name: 'Better prompt' })
    expect(better.textContent).toBe('Say hello kindly.')
    expect(better.querySelector('ins')!.textContent).toBe('hello kindly.')
    expect(screen.getByText('Better prompt: 0.90 (+0.50)')).toBeTruthy()
    expect(screen.getByText(/Below target: score 0.40/)).toBeTruthy()
    const cases = within(screen.getByRole('table', { name: 'Test cases' }))
    expect(cases.getByText('Fail')).toBeTruthy()
    expect(cases.getByText('Bye')).toBeTruthy()
    expect(mocks.getFunction).toHaveBeenCalledTimes(2)
  })

  it('opens an earlier run', async () => {
    const older = { ...run, run_id: 'r0', timestamp: '2026-01-01 03:04:05' }
    mocks.getFunction.mockResolvedValue({ ...details, runs: [run, older] })
    mocks.getRun.mockImplementation(async (id) => ({ ...report, run_id: id, notes: [`Run ${id}`] }))
    open('/functions/app.greet')
    // The latest one is there without asking.
    expect(await screen.findByText('Run r1')).toBeTruthy()
    await userEvent.click(screen.getByRole('button', { name: /Open the run of .*1/ }))
    expect(await screen.findByText('Run r0')).toBeTruthy()
    expect(screen.queryByText('Run r1')).toBeNull()
    await userEvent.click(screen.getByRole('button', { name: 'Show the latest' }))
    expect(await screen.findByText('Run r1')).toBeTruthy()
  })

  it('opens the run in the address', async () => {
    mocks.getFunction.mockResolvedValue(details)
    mocks.getRun.mockResolvedValue({ ...report, run_id: 'r0' })
    open('/functions/app.greet?run=r0')
    expect(await screen.findByRole('table', { name: 'Test cases' })).toBeTruthy()
    expect(mocks.getRun).toHaveBeenCalledWith('r0')
    expect(mocks.getRun).not.toHaveBeenCalledWith('r1')
  })

  it('does not offer a prompt that the code already has', async () => {
    mocks.getFunction.mockResolvedValue({ ...details, current_prompt: 'Say hello kindly.' })
    open('/functions/app.greet')
    expect(await screen.findByText(/already has the better prompt/)).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Copy better prompt' })).toBeNull()
  })

  it('shows failed cases first and filters them', async () => {
    const result = report.results[0]
    mocks.getFunction.mockResolvedValue(details)
    mocks.getRun.mockResolvedValue({
      ...report,
      results: [
        { ...result, test_name: 'good', passed: true, score: 1 },
        { ...result, test_name: 'broken', error: 'Timeout' },
        { ...result, test_name: 'good', prompt_version: 'v1', passed: true },
      ],
    })
    open('/functions/app.greet')
    expect(await screen.findByText('1 of 2 cases passed')).toBeTruthy()
    const rows = () =>
      within(screen.getByRole('table', { name: 'Test cases' }))
        .getAllByRole('row')
        .slice(1)
        .map((row) => row.textContent!.slice(0, 5))
    expect(rows()).toEqual(['Error', 'Pass1'])
    await userEvent.click(screen.getByRole('button', { name: 'Passed (1)' }))
    expect(rows()).toEqual(['Pass1'])
  })

  it('shows why a test could not run', async () => {
    mocks.getFunction.mockResolvedValue(details)
    mocks.runTest.mockRejectedValue(serverError('app.greet has no test cases'))
    open('/functions/app.greet')
    await userEvent.click(await screen.findByRole('button', { name: 'Run test' }))
    expect(await screen.findByText('app.greet has no test cases')).toBeTruthy()
  })

  it('cannot test a function that is not loaded', async () => {
    mocks.getFunction.mockResolvedValue({ ...details, registered: false, runs: [] })
    open('/functions/app.greet')
    expect(await screen.findByText(/is not loaded/)).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Run test' })).toBeNull()
    expect(screen.getByText('No test runs yet.')).toBeTruthy()
  })
})

describe('Test pools', () => {
  const pool: api.TestPool = {
    name: 'greet',
    description: 'Names',
    category: 'general',
    stats: { total_cases: 1 },
  }

  it('keeps the form open and explains a failed creation', async () => {
    mocks.getTestPools.mockResolvedValue([])
    mocks.createPool.mockRejectedValue(serverError('Test data pool already exists'))
    open('/test-pools')
    await userEvent.click(await screen.findByRole('button', { name: 'Create Pool' }))
    const dialog = within(screen.getByRole('dialog'))
    await userEvent.type(dialog.getByLabelText('Pool Name'), 'greet')
    await userEvent.click(dialog.getByRole('button', { name: 'Add Test Case' }))
    await userEvent.type(dialog.getByLabelText('Input'), 'Ann')
    await userEvent.click(dialog.getByRole('button', { name: 'Create Pool' }))

    expect(await dialog.findByText('Test data pool already exists')).toBeTruthy()
    expect(mocks.createPool).toHaveBeenCalledWith({
      name: 'greet',
      description: '',
      category: 'general',
      test_cases: [{ input: 'Ann', expected_output: '', description: '' }],
    })
  })

  it('shows structured cases and adds one', async () => {
    mocks.getTestPools.mockResolvedValue([pool])
    mocks.getPoolDetails.mockResolvedValue({
      ...pool,
      test_cases: [{ id: '1', input: { name: 'Ann' }, expected_output: null, description: 'Ann' }],
    })
    open('/test-pools')
    await userEvent.click(await screen.findByRole('button', { name: 'View Details' }))
    const dialog = within(await screen.findByRole('dialog'))
    expect(dialog.getByText(/"name": "Ann"/)).toBeTruthy()

    await userEvent.type(dialog.getByLabelText('Input'), 'Bob')
    await userEvent.click(dialog.getByRole('button', { name: 'Add' }))
    expect(mocks.addPoolCase).toHaveBeenCalledWith('greet', {
      input: 'Bob',
      expected_output: '',
      description: '',
    })
    await waitFor(() => expect(mocks.getPoolDetails).toHaveBeenCalledTimes(2))
  })

  it('finds pools by their text and category', async () => {
    const other = { ...pool, name: 'refunds', description: 'Money back', category: 'support' }
    mocks.getTestPools.mockResolvedValue([pool, other])
    open('/test-pools?category=support')
    expect(await screen.findByRole('heading', { name: 'refunds' })).toBeTruthy()
    expect(screen.queryByRole('heading', { name: 'greet' })).toBeNull()
    await userEvent.type(screen.getByLabelText('Search pools'), 'names')
    expect(screen.getByText('No pool matches')).toBeTruthy()
  })

  it('reports a failed deletion', async () => {
    mocks.getTestPools.mockResolvedValue([pool])
    mocks.deletePool.mockRejectedValue(serverError('Test data pool not found'))
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    open('/test-pools')
    await userEvent.click(await screen.findByRole('button', { name: 'Delete greet' }))
    expect(await screen.findByText('Test data pool not found')).toBeTruthy()
  })
})

describe('Optimize', () => {
  const trial: api.Trial = {
    name: 'structure',
    prompt: 'A structured prompt',
    output: 'An answer',
    score: 0.7,
    breakdown: { expected_output: 0.7 },
    method: 'llm',
    reasoning: 'Clear',
  }
  const fire = (name: string, data?: unknown) => act(() => socket.handlers[name](data))
  const start = async () => {
    open('/optimize')
    await userEvent.type(await screen.findByLabelText(/Request/), 'Write a plan')
    await userEvent.click(screen.getByRole('button', { name: /More details/ }))
    await userEvent.type(screen.getByLabelText('Words to avoid'), 'maybe{enter}perhaps')
    await userEvent.click(screen.getByRole('button', { name: 'Optimize' }))
    fire('connect')
  }

  it('sends the form and shows progress and the result', async () => {
    await start()
    expect(socket.emit).toHaveBeenCalledWith('start_optimization', {
      user_input: 'Write a plan',
      expected_output: '',
      product_name: '',
      exclude_keywords: ['maybe', 'perhaps'],
      custom_mutators: [],
    })
    fire('optimization_update', {
      type: 'evaluation_result',
      data: { message: 'structure: 0.700', trial },
    })
    expect(screen.getByText('structure: 0.700')).toBeTruthy()
    expect(screen.getByText('A structured prompt')).toBeTruthy()

    fire('optimization_update', {
      type: 'final_results',
      data: {
        message: 'Best: structure',
        best_prompt: 'The best prompt',
        best_output: 'The best answer',
        best_score: 0.7,
        best_variant: 'structure',
        is_mock: true,
      },
    })
    fire('optimization_complete')
    expect(screen.getByText('The best prompt')).toBeTruthy()
    expect(screen.getByText(/a mock model answered/)).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Optimize' })).toBeTruthy()
  })

  it('can be stopped', async () => {
    await start()
    await userEvent.click(screen.getByRole('button', { name: 'Stop' }))
    expect(socket.emit).toHaveBeenLastCalledWith('stop_optimization')
    fire('optimization_stopped')
    expect(screen.getByText('Stopped')).toBeTruthy()
    expect(socket.disconnect).toHaveBeenCalled()
  })

  it('reports failures and lost connections', async () => {
    await start()
    fire('optimization_error', { error: 'wrong key' })
    expect(screen.getByText('wrong key')).toBeTruthy()

    await userEvent.click(screen.getByRole('button', { name: 'Optimize' }))
    fire('disconnect', 'transport close')
    expect(screen.getByText(/connection was lost/)).toBeTruthy()
  })
})
