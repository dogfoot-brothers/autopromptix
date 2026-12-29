/** The usage page, and usage in a run's report. */
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import RunReportView from '../components/RunReportView'
import { SessionProvider } from '../session'
import * as api from '../services/api'
import { axisMaximum, daysBetween, formatCost, formatMoney } from '../usageFormat'

vi.mock('../services/api', async (original) => {
  const real = await original<typeof api>()
  const kept = ['errorMessage', 'onSessionEnd', 'usageReportUrl']
  const mocked = Object.fromEntries(
    Object.entries(real).map(([name, value]) => [name, kept.includes(name) ? value : vi.fn()]),
  )
  return mocked as typeof api
})
vi.mock('socket.io-client', () => ({ io: () => ({ on: vi.fn(), disconnect: vi.fn() }) }))

const mocks = vi.mocked(api)

const summary: api.UsageSummary = {
  calls: 3,
  failed_calls: 0,
  unknown_calls: 0,
  input_tokens: 1000,
  output_tokens: 234,
  tokens: 1234,
  cost: 0.5,
  cost_complete: true,
  average_seconds: 1.25,
  saved_calls: 0,
  saved_tokens: 0,
  saved_cost: 0,
}
const unknown = { ...summary, tokens: null, input_tokens: null, cost: null, cost_complete: false }

const usage: api.UsageStatistics = {
  since: '2026-01-01',
  until: '2026-01-07',
  totals: summary,
  by_day: [
    { ...summary, day: '2026-01-02' },
    { ...unknown, day: '2026-01-07' },
  ],
  by_model: [{ ...summary, model: 'small' }],
  by_function: [{ ...summary, function_id: null }],
  by_purpose: [{ ...summary, purpose: 'judge' }],
  models_without_price: ['small'],
}

const call: api.UsageCall = {
  ...summary,
  id: 'a',
  timestamp: '2026-01-07 10:00:00',
  function_id: 'app.greet',
  purpose: 'call',
  run_id: null,
  models: ['small'],
  seconds: null,
}

const budget: api.Budget = {
  id: 7,
  amount: 100,
  unit: 'tokens',
  period: 'day',
  function_id: '',
  warn_at: 0.8,
  unknown_usage: 'stop',
  description: '100 tokens per day for all functions',
  spent: 90,
  unknown: false,
  state: 'warning',
}

const choose = async (view: string) => {
  await userEvent.click(screen.getByLabelText('View'))
  await userEvent.click(screen.getByRole('option', { name: view }))
}

const open = (address = '/usage') =>
  render(
    <MemoryRouter initialEntries={[address]}>
      <SessionProvider>
        <App />
      </SessionProvider>
    </MemoryRouter>,
  )

const signIn = (role: api.Role) =>
  mocks.getMe.mockResolvedValue({
    login_required: true,
    user: { username: 'ann', role, created: '2026-01-02 03:04:05' },
  })

beforeEach(() => {
  vi.resetAllMocks()
  signIn('admin')
  mocks.getUsage.mockResolvedValue(usage)
  mocks.getUsageSuggestions.mockResolvedValue([])
  mocks.getPrices.mockResolvedValue([])
  mocks.getBudgets.mockResolvedValue([budget])
  mocks.getFunctions.mockResolvedValue([])
})

describe('Usage', () => {
  it('shows totals, breakdowns and suggestions', async () => {
    mocks.getUsageSuggestions.mockResolvedValue([
      { function_id: 'app.greet', run_id: 'r', kind: 'faster', message: 'v1 is faster.' },
    ])
    open()
    expect(await screen.findByText('1,000 input, 234 output')).toBeTruthy()
    expect(screen.getByText(/v1 is faster/)).toBeTruthy()
    for (const [view, name, text] of [
      ['By model', 'Usage by model', 'small'],
      ['By function', 'Usage by function', 'no function'],
      ['By purpose', 'Usage by purpose', 'Scoring'],
    ]) {
      await choose(view)
      expect(within(screen.getByRole('table', { name })).getByText(text)).toBeTruthy()
      expect(screen.queryByRole('table', { name: 'Usage per day' })).toBeNull()
    }
    const link = screen.getByRole('link', { name: 'Download report' })
    expect(link.getAttribute('href')).toContain('days=30')
  })

  it('shows every call by itself', async () => {
    mocks.getUsageCalls.mockResolvedValue({
      calls: [
        { ...call, id: 'b', failed_calls: 1, saved_calls: 2, seconds: 2.5 },
        { ...call, ...unknown, id: 'a', function_id: null, purpose: 'improver', models: [] },
      ],
      more: true,
    })
    open()
    await screen.findByLabelText('View')
    expect(mocks.getUsageCalls).not.toHaveBeenCalled()
    await choose('Per call')
    const table = await screen.findByRole('table', { name: 'Usage per call' })
    expect(mocks.getUsageCalls).toHaveBeenLastCalledWith(30)
    expect(within(table).getByRole('link', { name: 'app.greet' })).toBeTruthy()
    expect(within(table).getByText('3 (1 failed) + 2 from the cache')).toBeTruthy()
    expect(within(table).getByText('2.5 s')).toBeTruthy()
    expect(within(table).getAllByText('unknown').length).toBe(2)
    expect(screen.getByText(/Only the newest 2 calls/)).toBeTruthy()
    // The newest is on the right.
    const chart = screen.getByRole('img', { name: 'Tokens of each of the newest 2 calls' })
    fireEvent.keyDown(chart, { key: 'ArrowLeft' })
    expect(screen.getByRole('status').textContent).toContain('1,234 tokens')

    await userEvent.click(screen.getByLabelText('Period'))
    await userEvent.click(screen.getByRole('option', { name: '7 days' }))
    await waitFor(() => expect(mocks.getUsageCalls).toHaveBeenLastCalledWith(7))
  })

  it.each([
    [false, 'No calls in this period.'],
    [true, 'The newest call has too many LLM calls to be listed.'],
  ])('says why no call is listed (more: %s)', async (more, text) => {
    mocks.getUsageCalls.mockResolvedValue({ calls: [], more })
    open('/usage?by=call')
    expect(await screen.findByText(text)).toBeTruthy()
  })

  it('starts with the view in the address, if there is such a view', async () => {
    open('/usage?by=model')
    expect(await screen.findByRole('table', { name: 'Usage by model' })).toBeTruthy()
    cleanup()
    open('/usage?by=toString')
    expect(await screen.findByRole('table', { name: 'Usage per day' })).toBeTruthy()
  })

  it('never shows unknown usage as nothing', async () => {
    mocks.getUsage.mockResolvedValue({ ...usage, totals: unknown })
    open()
    expect(await screen.findByText('Some prices or tokens are unknown')).toBeTruthy()
    const table = screen.getByRole('table', { name: 'Usage per day' })
    expect(within(table).getAllByText('unknown').length).toBe(2)
  })

  it('can be read day by day with the keyboard, in tokens and money', async () => {
    open()
    const chart = await screen.findByRole('img', { name: /Tokens on each day/ })
    fireEvent.keyDown(chart, { key: 'ArrowLeft' })
    expect(screen.getByRole('status').textContent).toContain('unknown tokens')
    fireEvent.keyDown(chart, { key: 'ArrowLeft' })
    expect(screen.getByRole('status').textContent).toContain('No calls')
    // One day has a known number, so there is one column.
    expect(chart.querySelectorAll('path').length).toBe(1)

    await userEvent.click(screen.getByLabelText('Show'))
    await userEvent.click(screen.getByRole('option', { name: 'Cost' }))
    expect(screen.getByRole('img', { name: /Cost on each day/ })).toBeTruthy()
  })

  it('loads another period', async () => {
    open()
    await userEvent.click(await screen.findByLabelText('Period'))
    await userEvent.click(screen.getByRole('option', { name: '7 days' }))
    await waitFor(() => expect(mocks.getUsage).toHaveBeenLastCalledWith(7))
  })

  it('says when there is nothing yet', async () => {
    mocks.getUsage.mockResolvedValue({ ...usage, by_day: [] })
    open()
    expect(await screen.findByText(/No LLM calls in this period/)).toBeTruthy()
  })

  it('adds a budget for ordinary calls', async () => {
    open()
    await userEvent.type(await screen.findByLabelText(/^Amount/), '5')
    await userEvent.click(screen.getByRole('combobox', { name: 'For' }))
    await userEvent.click(screen.getByRole('option', { name: /Ordinary calls/ }))
    expect(screen.queryByLabelText(/Go on when usage/)).toBeNull()
    await userEvent.click(screen.getByRole('button', { name: 'Add budget' }))
    expect(mocks.addBudget.mock.calls[0][0]).toMatchObject({ covers: 'calls', period: 'day' })
  })

  it('manages budgets', async () => {
    open()
    expect(await screen.findByText('Nearly used up')).toBeTruthy()
    expect(screen.getByText(/90 tokens \(90%\)/)).toBeTruthy()
    await userEvent.type(screen.getByLabelText(/Amount/), '5000')
    await userEvent.click(screen.getByLabelText(/Go on when usage/))
    await userEvent.click(screen.getByRole('button', { name: 'Add budget' }))
    expect(mocks.addBudget).toHaveBeenCalledWith({
      amount: 5000,
      unit: 'tokens',
      period: 'day',
      function_id: '',
      warn_at: 0.8,
      unknown_usage: 'allow',
      covers: 'tests',
    })
    await userEvent.click(screen.getByRole('button', { name: /Delete the budget/ }))
    expect(mocks.deleteBudget).toHaveBeenCalledWith(7)
  })

  it('saves a price and computes the costs again', async () => {
    mocks.getUsageCalls.mockResolvedValue({ calls: [call], more: false })
    open('/usage?by=call')
    expect(await screen.findByText('Without a price: small')).toBeTruthy()
    await userEvent.type(screen.getByLabelText(/Model/), 'small')
    await userEvent.type(screen.getByLabelText(/^Input/), '1.5')
    await userEvent.type(screen.getByLabelText(/^Output/), '6')
    await userEvent.click(screen.getByRole('button', { name: 'Save price' }))
    expect(mocks.setPrice).toHaveBeenCalledWith({
      model: 'small',
      input_price: 1.5,
      output_price: 6,
      cached_input_price: null,
      cache_write_price: null,
    })
    await waitFor(() => expect(mocks.getUsage).toHaveBeenCalledTimes(2))
    expect(mocks.getBudgets).toHaveBeenCalledTimes(2)
    expect(mocks.getUsageCalls).toHaveBeenCalledTimes(2)
  })

  it('lets only admins change something', async () => {
    signIn('member')
    open()
    expect(await screen.findByText('Nearly used up')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Add budget' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Save price' })).toBeNull()
    expect(screen.queryByRole('button', { name: /Delete/ })).toBeNull()
  })
})

describe('Run report', () => {
  const report: api.RunReport = {
    run_id: 'r1',
    function_id: 'app.greet',
    target_score: 0.8,
    case_count: 2,
    results: [],
    versions: [],
    initial_prompt: null,
    best_prompt: null,
    initial_score: 1,
    best_score: 1,
    best_parameters: {},
    notes: [],
    passed: false,
    improved: false,
  }

  it('shows the usage and that a budget stopped it', () => {
    const by_purpose = [
      { ...summary, purpose: 'function' },
      { ...summary, purpose: 'judge', tokens: null },
    ]
    render(
      <RunReportView
        report={{ ...report, incomplete: true, usage: { ...summary, saved_calls: 1, by_purpose } }}
      />,
    )
    expect(screen.getByText(/Stopped early: score 1.00/)).toBeTruthy()
    expect(screen.getByText(/Tokens: 1,234 in 3 LLM calls. Cost: \$0.50/).textContent).toContain(
      'Scoring: unknown',
    )
  })

  it('does not call a version the best if its lead did not last', () => {
    const version = { passed_cases: 1, prompt: null, parameters: {} }
    const versions = [
      { ...version, version: 'v0', score: 0.5 },
      { ...version, version: 'v1', score: 0.6, confirmed: false },
    ]
    render(<RunReportView report={{ ...report, versions }} />)
    expect(screen.getByText(/v1 \(no clear lead\)/).textContent).not.toContain('Best')
    expect(screen.getByText(/v0 \(unchanged\)/).textContent).toContain('Best')
  })

  it('shows how the versions did on cases that the LLM did not see', () => {
    const version = { passed_cases: 1, prompt: null, parameters: {}, confirmed: true }
    const versions = [
      { ...version, version: 'v0', score: 0.5 },
      { ...version, version: 'v1', score: 0.9, overfitted: true },
      { ...version, version: 'v2', score: 0.8, overfitted: false },
    ]
    const held_out = { cases: ['a', 'b'], initial_score: 0.4, best_score: 0.7 }
    const { rerender } = render(
      <RunReportView report={{ ...report, versions, held_out, improved: true }} />,
    )
    expect(screen.getByText(/v1 \(no clear gain on unseen cases\)/).textContent).not.toContain('Best')
    expect(screen.getByText(/^v2/).textContent).toContain('Best')
    expect(screen.getByText(/did not see/).textContent).toBe(
      'On the 2 cases that the LLM did not see: score 0.40 before, 0.70 now.',
    )
    rerender(<RunReportView report={{ ...report, versions, held_out }} />)
    expect(screen.queryByText(/did not see/)).toBeNull()
  })

  it('also shows runs of older versions', () => {
    render(<RunReportView report={report} />)
    expect(screen.getByText(/Below target/)).toBeTruthy()
    expect(screen.queryByText(/Tokens/)).toBeNull()
  })
})

describe('Formats', () => {
  it('writes money and unknown costs', () => {
    expect([0, 0.00001, 0.0123, 1234.5].map(formatMoney)).toEqual([
      '$0.00',
      '<$0.0001',
      '$0.0123',
      '$1,234.50',
    ])
    expect(formatCost({ cost: null, cost_complete: false })).toBe('unknown')
    expect(formatCost({ cost: 2, cost_complete: false })).toBe('at least $2.00')
  })

  it('finds days and axes', () => {
    expect(daysBetween('2026-02-27', '2026-03-01')).toEqual([
      '2026-02-27',
      '2026-02-28',
      '2026-03-01',
    ])
    expect([0, 7, 35, 1000, 0.03].map(axisMaximum)).toEqual([1, 8, 40, 1000, 0.04])
  })
})
