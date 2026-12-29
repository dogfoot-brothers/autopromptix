import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { AxiosError, AxiosHeaders } from 'axios'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import RunReportView from '../components/RunReportView'
import * as api from '../services/api'
import { SessionProvider } from '../session'

vi.mock('../services/api', async (original) => {
  const real = await original<typeof api>()
  const kept = ['errorMessage', 'poolExportUrl']
  const mocked = Object.fromEntries(
    Object.entries(real).map(([name, value]) => [name, kept.includes(name) ? value : vi.fn()]),
  )
  return mocked as typeof api
})
vi.mock('socket.io-client', () => ({
  io: () => ({ on: vi.fn(), emit: vi.fn(), disconnect: vi.fn() }),
}))

const mocks = vi.mocked(api)

const refusal = (status: number, message: string) =>
  new AxiosError('failed', undefined, undefined, undefined, {
    status,
    statusText: '',
    headers: {},
    config: { headers: new AxiosHeaders() },
    data: { error: message },
  })

const testCase = (id: string, fields: Partial<api.TestCase> = {}): api.TestCase => ({
  id,
  input: `input ${id}`,
  expected_output: `output ${id}`,
  description: '',
  weight: 1,
  tags: [],
  priority: 'normal',
  category: '',
  type: 'test_cases',
  ...fields,
})

const pool: api.PoolDetails = {
  name: 'greet',
  description: 'Names',
  category: 'general',
  stats: { total_cases: 2 },
  version: 3,
  modified: false,
  test_cases: [
    testCase('1', { input: { name: 'Ann' }, expected_output: null, priority: 'high' }),
    testCase('2', { tags: ['old'], category: 'names', weight: 2 }),
  ],
}

const open = async (tab?: string) => {
  render(
    <MemoryRouter initialEntries={['/test-pools/greet']}>
      <App />
    </MemoryRouter>,
  )
  if (tab) await userEvent.click(await screen.findByRole('tab', { name: tab }))
}

beforeEach(() => {
  vi.resetAllMocks()
  mocks.getPoolDetails.mockResolvedValue(pool)
  mocks.getPoolTemplates.mockResolvedValue([])
  vi.spyOn(window, 'confirm').mockReturnValue(true)
})

describe('Pool list', () => {
  it('opens the page of a pool', async () => {
    mocks.getTestPools.mockResolvedValue([pool])
    render(
      <MemoryRouter initialEntries={['/test-pools']}>
        <App />
      </MemoryRouter>,
    )
    await userEvent.click(await screen.findByRole('button', { name: 'View Details' }))
    expect(await screen.findByText('Version 3')).toBeTruthy()
    expect(mocks.getPoolDetails).toHaveBeenCalledWith('greet')
  })

  it('creates a pool from a template', async () => {
    mocks.getTestPools.mockResolvedValue([])
    mocks.getPoolTemplates.mockResolvedValue([
      { name: 'safety', title: 'Safety', description: 'Refuse', advice: 'Adapt.', total_cases: 6 },
    ])
    render(
      <MemoryRouter initialEntries={['/test-pools']}>
        <App />
      </MemoryRouter>,
    )
    await userEvent.click(await screen.findByRole('button', { name: 'Create Pool' }))
    const dialog = within(screen.getByRole('dialog'))
    await userEvent.type(dialog.getByLabelText('Pool Name'), 'safe')
    await userEvent.click(dialog.getByLabelText('Start with example cases'))
    await userEvent.click(await screen.findByRole('option', { name: 'Safety' }))
    expect(dialog.getByText('6 cases: Refuse. Adapt.')).toBeTruthy()
    await userEvent.click(dialog.getByRole('button', { name: 'Create Pool' }))
    expect(mocks.createPool).toHaveBeenCalledWith(
      expect.objectContaining({ name: 'safe', template: 'safety', test_cases: [] }),
    )
  })
})

describe('Cases', () => {
  it('shows, searches and filters them', async () => {
    await open()
    expect(await screen.findByText(/"name": "Ann"/)).toBeTruthy()
    expect(screen.getByText('high priority')).toBeTruthy()
    expect(screen.getByText('weight 2')).toBeTruthy()
    await userEvent.type(screen.getByLabelText('Search'), 'OLD')
    expect(screen.getByText('1 of 2 cases')).toBeTruthy()
    expect(screen.queryByText(/"name": "Ann"/)).toBeNull()
    await userEvent.type(screen.getByLabelText('Search'), ' nothing')
    expect(screen.getByText('No case matches.')).toBeTruthy()
  })

  it('edits a structured case', async () => {
    await open()
    await userEvent.click(await screen.findByRole('button', { name: 'Edit 1' }))
    const dialog = within(screen.getByRole('dialog'))
    const input = dialog.getByLabelText('Input')
    await userEvent.clear(input)
    await userEvent.type(input, '{{"name": 5')
    await userEvent.click(dialog.getByRole('button', { name: 'Save' }))
    expect(await dialog.findByText(/Input is not valid JSON/)).toBeTruthy()
    expect(mocks.changePoolCases).not.toHaveBeenCalled()

    await userEvent.type(input, '}')
    await userEvent.type(dialog.getByLabelText('Tags'), 'a, b,')
    await userEvent.click(dialog.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(mocks.changePoolCases).toHaveBeenCalledWith('greet', {
      base_version: 3,
      note: 'Changed 1',
      update: [
        {
          id: '1',
          input: { name: 5 },
          expected_output: null,
          description: '',
          category: '',
          tags: ['a', 'b'],
          type: 'test_cases',
          priority: 'high',
          weight: 1,
        },
      ],
    })
    expect(mocks.getPoolDetails).toHaveBeenCalledTimes(2)
  })

  it('keeps the text and the old version after a conflict', async () => {
    mocks.changePoolCases.mockRejectedValue(refusal(409, 'Somebody else changed 2'))
    await open()
    await userEvent.click(await screen.findByRole('button', { name: 'Edit 2' }))
    mocks.getPoolDetails.mockResolvedValue({ ...pool, version: 4 })
    const dialog = within(screen.getByRole('dialog'))
    await userEvent.type(dialog.getByLabelText('Description'), 'mine')
    await userEvent.click(dialog.getByRole('button', { name: 'Save' }))
    expect(await dialog.findByText('Somebody else changed 2')).toBeTruthy()
    expect(dialog.getByLabelText<HTMLInputElement>('Description').value).toBe('mine')

    // The pool behind the dialog is new, but the text still comes from version 3.
    await userEvent.click(dialog.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(mocks.changePoolCases).toHaveBeenCalledTimes(2))
    expect(mocks.changePoolCases.mock.calls[1][1].base_version).toBe(3)
  })

  it('adds and deletes a case', async () => {
    await open()
    await userEvent.click(await screen.findByRole('button', { name: 'Add case' }))
    const dialog = within(screen.getByRole('dialog'))
    await userEvent.type(dialog.getByLabelText('Input'), 'Bob')
    await userEvent.click(dialog.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(mocks.changePoolCases.mock.calls[0][1].add).toEqual([
      expect.objectContaining({ input: 'Bob', expected_output: null, weight: 1 }),
    ])
    await userEvent.click(screen.getByRole('button', { name: 'Delete 2' }))
    expect(mocks.changePoolCases).toHaveBeenLastCalledWith('greet', {
      remove: ['2'],
      base_version: 3,
    })
  })

  it('lets viewers only look', async () => {
    mocks.getMe.mockResolvedValue({
      login_required: true,
      user: { username: 'eve', role: 'viewer', created: '' },
    })
    render(
      <MemoryRouter initialEntries={['/test-pools/greet']}>
        <SessionProvider>
          <App />
        </SessionProvider>
      </MemoryRouter>,
    )
    await userEvent.click(await screen.findByRole('button', { name: 'Show 1' }))
    const dialog = within(screen.getByRole('dialog'))
    expect(dialog.queryByRole('button', { name: 'Save' })).toBeNull()
    await userEvent.click(dialog.getByRole('button', { name: 'Close' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    for (const name of ['Import', 'Edit details', 'Delete 1', 'Add case']) {
      expect(screen.queryByRole('button', { name })).toBeNull()
    }
    expect(screen.queryByRole('tab', { name: 'Generate' })).toBeNull()
    expect(screen.getByRole('button', { name: 'Export' })).toBeTruthy()
  })
})

describe('Pool', () => {
  it('changes the details', async () => {
    await open()
    await userEvent.click(await screen.findByRole('button', { name: 'Edit details' }))
    const dialog = within(screen.getByRole('dialog'))
    await userEvent.type(dialog.getByLabelText('Description'), '!')
    await userEvent.click(dialog.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(mocks.changePool).toHaveBeenCalledWith('greet', {
      description: 'Names!',
      category: 'general',
      base_version: 3,
    })
  })

  it('imports a file and offers exports', async () => {
    mocks.importPool.mockResolvedValue({ added: 1, updated: 0, unchanged: 2 })
    await open()
    await userEvent.click(await screen.findByRole('button', { name: 'Import' }))
    const file = new File(['input\nx\n'], 'My cases.CSV')
    file.text = async () => 'input\nx\n'
    await userEvent.upload(screen.getByLabelText('File with test cases'), file, {
      applyAccept: false,
    })
    await userEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Import' }))
    expect(await screen.findByText('1 added, 0 updated, 2 unchanged.')).toBeTruthy()
    expect(mocks.importPool).toHaveBeenCalledWith('greet', {
      content: 'input\nx\n',
      format: 'csv',
      replace: false,
    })
    await userEvent.click(screen.getByRole('button', { name: 'Close' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    await userEvent.click(screen.getByRole('button', { name: 'Export' }))
    const csv = await screen.findByRole('menuitem', { name: /CSV/ })
    expect(csv.getAttribute('href')).toBe('/api/v1/test-pools/greet/export?format=csv')
  })

  it('says that the file was edited by hand', async () => {
    mocks.getPoolDetails.mockResolvedValue({ ...pool, modified: true })
    await open()
    expect(await screen.findByText(/edited outside AutoPromptix since version 3/)).toBeTruthy()
  })

  it('shows the quality', async () => {
    mocks.getPoolQuality.mockResolvedValue([
      { kind: 'contradiction', severity: 'error', message: '1, 2 contradict', case_ids: ['1'] },
    ])
    await open('Quality')
    expect(await screen.findByText('1, 2 contradict')).toBeTruthy()
    expect(mocks.getPoolQuality).toHaveBeenCalledTimes(1)
    mocks.checkOutputs.mockResolvedValue({
      issues: [
        { kind: 'wrong_output', severity: 'warning', message: '2 may be wrong', case_ids: ['2'] },
      ],
      message: 'The LLM looked at 2 of 2 cases.',
      is_mock: false,
    })
    await userEvent.click(screen.getByRole('button', { name: /Ask the LLM/ }))
    expect(await screen.findByText('2 may be wrong')).toBeTruthy()
    expect(screen.getByText('1, 2 contradict')).toBeTruthy()
  })

  it('does not say that nothing stands out when the LLM has doubts', async () => {
    mocks.getPoolQuality.mockResolvedValue([])
    const doubt = { kind: 'wrong_output', severity: 'warning' as const, case_ids: ['2'] }
    mocks.checkOutputs.mockResolvedValue({
      issues: [
        { ...doubt, message: '2 may be wrong' },
        { ...doubt, message: '2 has the wrong language' },
      ],
      message: 'The LLM looked at 2 of 2 cases.',
      is_mock: false,
    })
    const complaints = vi.spyOn(console, 'error').mockImplementation(() => {})
    await open('Quality')
    expect(await screen.findByText('Nothing stands out.')).toBeTruthy()
    await userEvent.click(screen.getByRole('button', { name: /Ask the LLM/ }))
    expect(await screen.findByText('2 has the wrong language')).toBeTruthy()
    expect(screen.getByText('2 may be wrong')).toBeTruthy()
    expect(screen.queryByText('Nothing stands out.')).toBeNull()
    expect(complaints.mock.calls.flat().join()).not.toMatch(/same key/)
    complaints.mockRestore()
  })
})

describe('Proposals', () => {
  it('adds only the generated cases that are accepted', async () => {
    mocks.generateCases.mockResolvedValue({
      cases: [
        { input: 'Bob', expected_output: 'Hi Bob', type: 'test_cases', tags: ['generated'] },
        { input: 'Cid', expected_output: 'wrong', type: 'edge_cases', tags: ['generated'] },
        { input: 'Dee', expected_output: 'bad', type: 'edge_cases', tags: ['generated'] },
      ],
      message: '3 proposed.',
      is_mock: false,
      function_id: null,
    })
    await open('Generate')
    await userEvent.type(screen.getByLabelText(/What they should be about/), 'names')
    await userEvent.click(screen.getByRole('button', { name: 'Generate' }))
    expect(mocks.generateCases).toHaveBeenCalledWith('greet', 10, 'names')
    expect(await screen.findByText('3 proposed.')).toBeTruthy()
    expect(screen.getByRole<HTMLButtonElement>('button', { name: 'Add 0 accepted' }).disabled).toBe(
      true,
    )
    await userEvent.click(screen.getByRole('checkbox', { name: 'Accept proposal 1' }))
    // Correcting a case accepts it.
    await userEvent.click(screen.getAllByRole('button', { name: 'Correct' })[1])
    const dialog = within(screen.getByRole('dialog'))
    await userEvent.clear(dialog.getByLabelText('Expected output'))
    await userEvent.type(dialog.getByLabelText('Expected output'), 'Hi Cid')
    await userEvent.click(dialog.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    await userEvent.click(screen.getByRole('button', { name: 'Add 2 accepted' }))
    const changes = mocks.changePoolCases.mock.calls[0][1]
    expect(changes.note).toBe('Generated cases accepted: 2')
    expect(changes.add?.map((item) => item.expected_output)).toEqual(['Hi Bob', 'Hi Cid'])
    expect(await screen.findByText('Cases added: 2')).toBeTruthy()
    expect(screen.getByText('Dee')).toBeTruthy()
  })

  it('says that the mock generated nothing', async () => {
    mocks.generateCases.mockResolvedValue({
      cases: [],
      message: 'No LLM is configured, so nothing was generated.',
      is_mock: true,
      function_id: null,
    })
    await open('Generate')
    await userEvent.click(screen.getByRole('button', { name: 'Generate' }))
    expect(await screen.findByText(/nothing was generated/)).toBeTruthy()
    expect(screen.queryByRole('table')).toBeNull()
  })

  it('takes cases from recorded calls', async () => {
    mocks.casesFromCalls.mockResolvedValue({
      cases: [{ input: 'Eve', expected_output: 'Hi Eve', type: 'test_cases', tags: ['from-calls'] }],
      message: '1 proposed from 5 recorded calls of app.greet.',
      function_id: 'app.greet',
    })
    await open('From calls')
    await userEvent.click(screen.getByRole('checkbox', { name: /Only calls that raised/ }))
    await userEvent.type(screen.getByLabelText(/^Function/), 'app.greet')
    await userEvent.click(screen.getByRole('button', { name: 'Look at calls' }))
    expect(mocks.casesFromCalls).toHaveBeenCalledWith('greet', 10, 'app.greet', true)
    expect(await screen.findByText(/1 proposed from 5/)).toBeTruthy()
    await userEvent.click(screen.getByRole('checkbox', { name: 'Accept proposal 1' }))
    await userEvent.click(screen.getByRole('button', { name: 'Add 1 accepted' }))
    expect(mocks.changePoolCases.mock.calls[0][1].note).toBe('Cases from calls accepted: 1')
  })

  it('changes only the categories that are accepted', async () => {
    const change = (id: string) => ({
      id,
      input: `input ${id}`,
      before: { category: '', tags: [] },
      category: 'question',
      tags: ['short'],
    })
    mocks.classifyCases.mockResolvedValue({
      changes: [change('1'), change('2')],
      message: '2 of 2 cases would change.',
      method: 'rules',
    })
    await open('Classify')
    await userEvent.click(screen.getByRole('button', { name: 'Classify' }))
    expect(mocks.classifyCases).toHaveBeenCalledWith('greet', 'auto', false)
    expect(await screen.findByText(/By rules, without an LLM/)).toBeTruthy()
    await userEvent.click(screen.getByLabelText('Select all'))
    await userEvent.click(screen.getByRole('checkbox', { name: 'Accept proposal 1' }))
    await userEvent.click(screen.getByRole('button', { name: 'Change 1 accepted' }))
    expect(mocks.changePoolCases).toHaveBeenCalledWith('greet', {
      update: [{ id: '2', category: 'question', tags: ['short'] }],
      note: 'Cases classified: 1',
      base_version: 3,
    })
  })
})

describe('Priorities', () => {
  it('changes only the accepted ones', async () => {
    const change = { input: 'x', before: 'normal', priority: 'high' as const, why: 'It failed' }
    mocks.prioritizeCases.mockResolvedValue({
      changes: [
        { ...change, id: '1' },
        { ...change, id: '2' },
      ],
      message: '2 of 2 cases would change, from 5 runs.',
    })
    await open('Priorities')
    await userEvent.click(screen.getByRole('button', { name: 'Propose priorities' }))
    expect(await screen.findByText(/from 5 runs/)).toBeTruthy()
    await userEvent.click(screen.getByRole('checkbox', { name: 'Accept proposal 2' }))
    await userEvent.click(screen.getByRole('button', { name: 'Change 1 accepted' }))
    expect(mocks.changePoolCases).toHaveBeenCalledWith('greet', {
      update: [{ id: '2', priority: 'high' }],
      note: 'Priorities changed: 1',
      base_version: 3,
    })
  })
})

describe('Versions', () => {
  it('shows what changed and restores one', async () => {
    const version = { created: '2026-01-02T03:04:05+00:00', author: 'ann', note: 'typo' }
    mocks.getPoolVersions.mockResolvedValue({
      current: 3,
      modified: false,
      versions: [
        { ...version, version: 3, total_cases: 2 },
        { ...version, version: 1, total_cases: 1, author: null },
      ],
    })
    mocks.comparePoolVersions.mockResolvedValue({
      details: { description: { before: 'Old', after: 'Names' } },
      added: [testCase('9')],
      removed: [testCase('8')],
      changed: [
        {
          id: '2',
          fields: ['type'],
          before: testCase('2'),
          after: testCase('2', { type: 'edge_cases' }),
        },
      ],
    })
    await open('Versions')
    expect(await screen.findByText(/2 cases, ann, typo/)).toBeTruthy()
    await userEvent.click(screen.getByRole('button', { name: 'Changes' }))
    expect(mocks.comparePoolVersions).toHaveBeenCalledWith('greet', 1, 3)
    const table = within(await screen.findByRole('table', { name: 'Changes in version 3' }))
    for (const text of ['Old', 'input 9', 'input 8', 'Edge case']) {
      expect(table.getByText(text)).toBeTruthy()
    }
    await userEvent.click(screen.getByRole('button', { name: 'Restore' }))
    expect(mocks.restorePoolVersion).toHaveBeenCalledWith('greet', 1, 3)
  })
})

it('shows the version of the pool in the report of a run', () => {
  const report = {
    results: [], versions: [], notes: [], best_parameters: {}, initial_score: 1, target_score: 1,
    test_pool: { name: 'greet', version: 3, modified: true },
  } // prettier-ignore
  render(
    <MemoryRouter>
      <RunReportView report={report as unknown as api.RunReport} />
    </MemoryRouter>,
  )
  expect(screen.getByRole('link', { name: 'greet' }).getAttribute('href')).toBe('/test-pools/greet')
  expect(screen.getByText(/version 3, edited by hand since/)).toBeTruthy()
})
