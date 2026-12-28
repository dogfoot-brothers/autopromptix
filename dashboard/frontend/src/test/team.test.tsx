/** Login, roles, teamwork, prompt history, insights and settings. */
import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { AxiosError, AxiosHeaders } from 'axios'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { SessionProvider } from '../session'
import * as api from '../services/api'

vi.mock('../services/api', async (original) => {
  const real = await original<typeof api>()
  const kept = ['errorMessage', 'onSessionEnd', 'periodReportUrl', 'reportUrl', 'runReportUrl']
  const mocked = Object.fromEntries(
    Object.entries(real).map(([name, value]) => [name, kept.includes(name) ? value : vi.fn()]),
  )
  return mocked as typeof api
})

const socket = vi.hoisted(() => ({
  handlers: {} as Record<string, (data: unknown) => void>,
  disconnect: vi.fn(),
  on(name: string, handler: (data: unknown) => void) {
    this.handlers[name] = handler
  },
}))
vi.mock('socket.io-client', () => ({ io: () => socket }))

const mocks = vi.mocked(api)
const NOW = '2026-01-02 03:04:05'

const user = (role: api.Role): api.User => ({ username: 'ann', role, created: NOW })
const signIn = (role: api.Role | null) =>
  mocks.getMe.mockResolvedValue({ login_required: role !== null, user: role && user(role) })

const refused = (message: string) =>
  new AxiosError('failed', undefined, undefined, undefined, {
    status: 401,
    statusText: '',
    headers: {},
    config: { headers: new AxiosHeaders() },
    data: { error: message },
  })

const open = (path: string) =>
  render(
    <MemoryRouter initialEntries={[path]}>
      <SessionProvider>
        <App />
      </SessionProvider>
    </MemoryRouter>,
  )

const details: api.FunctionDetails = {
  id: 'app.greet',
  name: 'greet',
  module: 'app',
  registered: true,
  metadata: {},
  stats: {
    execution_count: 0,
    failure_count: 0,
    avg_execution_time: null,
    improvement_count: 0,
    test_count: 1,
    avg_score: 0.4,
    latest_run: null,
  },
  has_test_pool: false,
  test_pool_info: null,
  current_prompt: null,
  runs: [],
  improvements: [],
}

const report: api.RunReport = {
  run_id: 'r1',
  function_id: 'app.greet',
  target_score: 0.8,
  case_count: 1,
  results: [],
  versions: [],
  initial_prompt: 'A',
  best_prompt: 'A',
  initial_score: 0.4,
  best_score: 0.4,
  best_parameters: {},
  notes: [],
  passed: false,
  improved: false,
}

const version = (number: number, prompt: string, score: number | null): api.PromptVersion => ({
  version: number,
  prompt,
  source: 'user',
  note: 'shorter',
  username: 'ann',
  score,
  timestamp: NOW,
})

beforeEach(() => {
  vi.resetAllMocks()
  socket.handlers = {}
  localStorage.clear()
  window.scrollTo = vi.fn()
  mocks.getActivity.mockResolvedValue([])
  mocks.getUsers.mockResolvedValue([])
  mocks.getTokens.mockResolvedValue([])
  mocks.getWebhooks.mockResolvedValue({ webhooks: [], events: ['run.passed', 'run.failed'] })
  mocks.getPrompts.mockResolvedValue([])
  mocks.getComments.mockResolvedValue([])
  mocks.getFunction.mockResolvedValue(details)
  mocks.getInsights.mockResolvedValue([])
  mocks.getRun.mockResolvedValue(report)
})

describe('Login', () => {
  it('comes first, explains a failure and then opens the page', async () => {
    mocks.getMe.mockResolvedValue({ login_required: true, user: null })
    mocks.login.mockRejectedValueOnce(refused('The user name or the password is wrong'))
    open('/team')
    await userEvent.type(await screen.findByLabelText(/User name/), 'ann')
    await userEvent.type(screen.getByLabelText(/Password/), 'secret')
    await userEvent.click(screen.getByRole('button', { name: 'Log in' }))
    expect(await screen.findByText('The user name or the password is wrong')).toBeTruthy()
    expect(mocks.getActivity).not.toHaveBeenCalled()

    signIn('member')
    await userEvent.click(screen.getByRole('button', { name: 'Log in' }))
    expect(mocks.login).toHaveBeenLastCalledWith('ann', 'secret')
    expect(await screen.findByRole('heading', { name: 'Team' })).toBeTruthy()
  })

  it('returns when the session ends and after logging out', async () => {
    signIn('admin')
    open('/team')
    await screen.findByRole('heading', { name: 'Team' })
    mocks.getMe.mockResolvedValue({ login_required: true, user: null })
    act(() => {
      window.dispatchEvent(new Event('autopromptix-session-end'))
    })
    expect(await screen.findByRole('button', { name: 'Log in' })).toBeTruthy()

    signIn('admin')
    act(() => {
      window.dispatchEvent(new Event('autopromptix-session-end'))
    })
    const button = await screen.findByRole('button', { name: 'Log out ann' })
    mocks.getMe.mockResolvedValue({ login_required: true, user: null })
    await userEvent.click(button)
    expect(mocks.logout).toHaveBeenCalled()
    expect(await screen.findByRole('button', { name: 'Log in' })).toBeTruthy()
  })
})

describe('Roles', () => {
  it('hide what a viewer may not do', async () => {
    signIn('viewer')
    mocks.getPrompts.mockResolvedValue([version(1, 'A', 0.5)])
    open('/functions/app.greet')
    expect(await screen.findByText('Version 1')).toBeTruthy()
    for (const name of ['Run test', 'Test', 'Save prompt']) {
      expect(screen.queryByRole('button', { name })).toBeNull()
    }
  })

  it('keep the users to the admins', async () => {
    signIn('member')
    open('/team')
    expect(await screen.findByRole('heading', { name: 'Activity' })).toBeTruthy()
    expect(mocks.getUsers).not.toHaveBeenCalled()
  })
})

describe('Team', () => {
  it('explains how to turn the login on', async () => {
    signIn(null)
    open('/team')
    expect(await screen.findByText(/This server has no login/)).toBeTruthy()
  })

  it('adds and removes users and shows what happened', async () => {
    signIn('admin')
    mocks.getUsers.mockResolvedValue([user('admin'), { ...user('member'), username: 'max' }])
    mocks.getActivity.mockResolvedValue([
      { id: 1, username: 'max', action: 'run.started', target: 'app.f', detail: '', timestamp: NOW },
    ])
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    open('/team')
    expect(await screen.findByText('run started')).toBeTruthy()
    // Nobody removes themself by accident.
    expect(screen.queryByRole('button', { name: 'Remove ann' })).toBeNull()
    await userEvent.click(await screen.findByRole('button', { name: 'Remove max' }))
    expect(mocks.removeUser).toHaveBeenCalledWith('max')

    await userEvent.type(screen.getByLabelText(/New user/), 'new')
    await userEvent.type(screen.getByLabelText(/First password/), 'long enough')
    await userEvent.click(screen.getByRole('button', { name: 'Add user' }))
    expect(mocks.addUser).toHaveBeenCalledWith('new', 'long enough', 'member')
  })
})

describe('Prompt history', () => {
  it('shows, compares, tests and saves prompts', async () => {
    signIn(null)
    mocks.getPrompts.mockResolvedValue([version(2, 'Second', null), version(1, 'First', 0.5)])
    mocks.comparePrompts.mockResolvedValue({ diff: '-First\n+Second' })
    mocks.testPrompt.mockResolvedValue(report)
    open('/functions/app.greet')
    expect(await screen.findByText('Not measured')).toBeTruthy()
    await userEvent.click(screen.getAllByRole('button', { name: 'Show' })[1])
    expect(screen.getByText('First')).toBeTruthy()
    // The first version has nothing before it.
    await userEvent.click(screen.getByRole('button', { name: 'Changes' }))
    expect(mocks.comparePrompts).toHaveBeenCalledWith('app.greet', 1, 2)
    expect(await screen.findByText(/\+Second/)).toBeTruthy()

    await userEvent.click(screen.getAllByRole('button', { name: 'Test' })[0])
    expect(mocks.testPrompt).toHaveBeenCalledWith('app.greet', 2)
    expect(await screen.findByText(/Below target/)).toBeTruthy()

    await userEvent.type(screen.getByLabelText('New prompt'), 'Third')
    await userEvent.type(screen.getByLabelText('Note'), 'idea')
    await userEvent.click(screen.getByRole('button', { name: 'Save prompt' }))
    expect(mocks.savePrompt).toHaveBeenCalledWith('app.greet', 'Third', 'idea')
  })

  it('has comments and a report for a run', async () => {
    signIn('member')
    mocks.runTest.mockResolvedValue(report)
    mocks.getComments.mockResolvedValue([{ id: 1, username: 'max', text: 'Why?', timestamp: NOW }])
    open('/functions/app.greet')
    await userEvent.click(await screen.findByRole('button', { name: 'Run test' }))
    expect(await screen.findByText('Why?')).toBeTruthy()
    expect(screen.getByRole('link', { name: 'Download report' }).getAttribute('href')).toBe(
      '/api/v1/runs/r1/report?format=html',
    )
    await userEvent.type(screen.getByLabelText('Comment'), 'Because')
    await userEvent.click(screen.getByRole('button', { name: 'Send' }))
    expect(mocks.addComment).toHaveBeenCalledWith('r1', 'Because')
  })
})

describe('Insights', () => {
  it('shows findings and the scores per day', async () => {
    signIn(null)
    mocks.getInsights.mockResolvedValue([
      { kind: 'regression', severity: 'warning', function_id: 'app.f', message: 'It fell.' },
      { kind: 'pattern', severity: 'info', function_id: null, message: 'Examples help.' },
    ])
    const day = { runs: 2, average_best_score: 0.9, success_rate: 0.5 }
    mocks.getTimeline.mockResolvedValue([
      { ...day, date: '2026-01-01', average_score: 0.4 },
      { ...day, date: '2026-01-02', average_score: 0.6 },
    ])
    open('/insights')
    expect(await screen.findByText(/It fell/)).toBeTruthy()
    expect(screen.getByRole('link', { name: 'app.f' }).getAttribute('href')).toBe('/functions/app.f')
    expect(screen.getByRole('img', { name: 'Average score on 2 days' })).toBeTruthy()
    const rows = within(screen.getByRole('table', { name: 'Scores per day' })).getAllByRole('row')
    expect(rows[1].textContent).toBe('2026-01-0220.600.9050%')
    expect(mocks.getTimeline).toHaveBeenCalledWith(30)
  })
})

describe('Settings', () => {
  it('creates a token and shows it once', async () => {
    signIn('viewer')
    mocks.createToken.mockResolvedValue({ id: 1, name: 'ci', created: NOW, token: 'apx_123' })
    open('/settings')
    await userEvent.type(await screen.findByLabelText(/Name of the new token/), 'ci')
    await userEvent.click(screen.getByRole('button', { name: 'Create token' }))
    expect(await screen.findByText('apx_123')).toBeTruthy()
    expect(screen.queryByText('Webhooks')).toBeNull()
  })

  it('asks for a new login after a new password', async () => {
    signIn('viewer')
    open('/settings')
    await userEvent.type(await screen.findByLabelText(/Current password/), 'old password')
    await userEvent.type(screen.getByLabelText(/New password/), 'new password')
    await userEvent.click(screen.getByRole('button', { name: 'Change password' }))
    expect(mocks.changePassword).toHaveBeenCalledWith('old password', 'new password')
    await waitFor(() => expect(mocks.logout).toHaveBeenCalled())
  })

  it('adds a webhook for the chosen events', async () => {
    signIn(null)
    mocks.addWebhook.mockResolvedValue({
      id: 1,
      url: 'https://a.example',
      events: ['run.failed'],
      last_status: null,
      secret: 'the secret',
    })
    open('/settings')
    await userEvent.type(await screen.findByLabelText(/Address/), 'https://a.example')
    await userEvent.click(screen.getByRole('checkbox', { name: 'run.passed' }))
    await userEvent.click(screen.getByRole('button', { name: 'Add webhook' }))
    expect(mocks.addWebhook).toHaveBeenCalledWith('https://a.example', ['run.failed'])
    expect(await screen.findByText('the secret')).toBeTruthy()
  })
})

describe('Notifications', () => {
  const shown = vi.fn()
  class FakeNotification {
    static permission = 'default'
    static requestPermission = vi.fn()
    constructor(title: string, options: unknown) {
      shown(title, options)
    }
  }

  beforeEach(() => vi.stubGlobal('Notification', FakeNotification))

  it('tell about runs until they are turned off', async () => {
    signIn(null)
    FakeNotification.requestPermission.mockResolvedValue('granted')
    open('/team')
    await userEvent.click(await screen.findByRole('button', { name: 'Notify me about test runs' }))
    await waitFor(() => expect(socket.handlers.event).toBeTruthy())
    act(() => {
      socket.handlers.event({ event: 'run.failed', text: 'f missed', data: { function_id: 'a.f' } })
    })
    await waitFor(() =>
      expect(shown).toHaveBeenCalledWith(
        'AutoPromptix',
        expect.objectContaining({ body: 'f missed', data: { url: '/functions/a.f' } }),
      ),
    )
    await userEvent.click(screen.getByRole('button', { name: /Stop notifications/ }))
    expect(socket.disconnect).toHaveBeenCalled()
  })

  it('say when the browser refuses', async () => {
    signIn(null)
    FakeNotification.requestPermission.mockResolvedValue('denied')
    const alert = vi.spyOn(window, 'alert').mockReturnValue()
    open('/team')
    await userEvent.click(await screen.findByRole('button', { name: 'Notify me about test runs' }))
    expect(alert).toHaveBeenCalled()
    expect(socket.handlers.event).toBeUndefined()
  })
})
