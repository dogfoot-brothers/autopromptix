/** The colours, the building blocks and the frame around the pages. */
import { act, fireEvent, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { getContrastRatio } from '@mui/material/styles'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ColorModeProvider } from '../colorMode'
import CopyButton from '../components/CopyButton'
import ErrorBoundary from '../components/ErrorBoundary'
import Layout from '../components/Layout'
import NotFound from '../components/NotFound'
import { DataTable } from '../components/ui'
import { diffWords } from '../diff'
import { formatRelativeTime } from '../format'
import { createAppTheme } from '../theme'

afterEach(() => vi.unstubAllGlobals())

describe.each(['light', 'dark'] as const)('The %s theme', (mode) => {
  const { palette } = createAppTheme(mode)
  const kinds = ['primary', 'success', 'warning', 'error', 'info'] as const

  it.each([
    ['page', palette.background.default],
    ['paper', palette.background.paper],
    ['code', palette.code],
  ])('has readable text on %s', (_, background) => {
    const { primary, secondary } = palette.text
    const texts = [primary, secondary, ...kinds.map((kind) => palette[kind].main)]
    for (const text of texts) {
      expect(getContrastRatio(text, background), text).toBeGreaterThanOrEqual(4.5)
    }
  })

  it('has readable buttons and visible marks', () => {
    for (const kind of kinds) {
      const { main, contrastText } = palette[kind]
      expect(getContrastRatio(contrastText, main), kind).toBeGreaterThanOrEqual(4.5)
    }
    expect(getContrastRatio(palette.chart.line, palette.background.paper)).toBeGreaterThanOrEqual(3)
  })
})

describe('Light or dark', () => {
  const system = (dark: boolean) =>
    vi.stubGlobal('matchMedia', (query: string) => ({
      matches: query.includes('dark') && dark,
      addListener: vi.fn(),
      removeListener: vi.fn(),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    }))
  const open = () =>
    render(
      <MemoryRouter>
        <ColorModeProvider>
          <Layout>Page</Layout>
        </ColorModeProvider>
      </MemoryRouter>,
    )
  const mode = () => document.documentElement.style.colorScheme

  beforeEach(() => localStorage.clear())

  it('follows the system until one is chosen, and remembers that', async () => {
    system(true)
    const { unmount } = open()
    expect(mode()).toBe('dark')
    await userEvent.click(screen.getByRole('button', { name: 'Light or dark' }))
    await userEvent.click(screen.getByRole('menuitemradio', { name: 'Light' }))
    expect(mode()).toBe('light')
    unmount()

    open()
    expect(mode()).toBe('light')
    await userEvent.click(screen.getByRole('button', { name: 'Light or dark' }))
    await userEvent.click(screen.getByRole('menuitemradio', { name: 'Like the system' }))
    expect(mode()).toBe('dark')
  })
})

describe('The frame', () => {
  const open = (path: string) =>
    render(
      <MemoryRouter initialEntries={[path]}>
        <Layout>Page</Layout>
      </MemoryRouter>,
    )

  it('marks the page in the menu and moves the focus to a new one', async () => {
    window.scrollTo = vi.fn()
    open('/functions/app.greet')
    const menu = within(screen.getByRole('navigation', { name: 'Pages' }))
    expect(menu.getByRole('link', { name: 'Functions' }).getAttribute('aria-current')).toBe('page')
    await userEvent.click(menu.getByRole('link', { name: 'Team' }))
    expect(menu.getByRole('link', { name: 'Team' }).getAttribute('aria-current')).toBe('page')
    expect(document.activeElement).toBe(screen.getByRole('main'))
  })

  it('has a bar at the bottom of phones, with the other pages behind "More"', async () => {
    vi.stubGlobal('matchMedia', () => ({
      matches: true,
      addListener: vi.fn(),
      removeListener: vi.fn(),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    }))
    open('/')
    const bar = within(screen.getByRole('navigation', { name: 'Main pages' }))
    expect(bar.getByRole('link', { name: 'Dashboard' }).getAttribute('aria-current')).toBe('page')
    expect(screen.queryByRole('link', { name: 'Settings' })).toBeNull()
    await userEvent.click(bar.getByRole('button', { name: 'More' }))
    expect(screen.getByRole('link', { name: 'Settings' })).toBeTruthy()
  })

  it('explains an unknown address and a broken page', () => {
    render(<NotFound />, { wrapper: MemoryRouter })
    expect(screen.getByRole('link', { name: 'Go to the dashboard' })).toBeTruthy()

    const Broken = () => {
      throw new Error('gone')
    }
    vi.spyOn(console, 'error').mockImplementation(() => {})
    const quiet = (event: Event) => event.preventDefault()
    window.addEventListener('error', quiet)
    render(
      <ErrorBoundary>
        <Broken />
      </ErrorBoundary>,
    )
    expect(screen.getByRole('button', { name: 'Reload' })).toBeTruthy()
    window.removeEventListener('error', quiet)
    vi.restoreAllMocks()
  })
})

describe('Building blocks', () => {
  it('copy a text and say so, also without HTTPS', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined)
    vi.stubGlobal('navigator', { clipboard: { writeText } })
    render(<CopyButton text="A prompt" />)
    const button = screen.getByRole('button', { name: 'Copy' })
    await act(async () => fireEvent.click(button))
    expect(writeText).toHaveBeenCalledWith('A prompt')
    expect(button.textContent).toBe('Copied')

    vi.stubGlobal('navigator', {})
    document.execCommand = vi.fn(() => false)
    await act(async () => fireEvent.click(button))
    expect(document.execCommand).toHaveBeenCalledWith('copy')
    expect(button.textContent).toBe('Select and copy the text')
  })

  it('name the column of every value for the stacked view of phones', () => {
    render(
      <DataTable
        label="People"
        rows={['Ann']}
        rowKey={(name) => name}
        columns={[{ label: 'Name', value: (name) => name }]}
      />,
    )
    expect(screen.getByRole('cell', { name: 'Ann' }).getAttribute('data-label')).toBe('Name')
  })
})

describe('diffWords', () => {
  /** `-` before dropped and `+` before new parts. */
  const show = (before: string, after: string) =>
    diffWords(before, after)
      .map(({ kind, text }) => ({ same: '', added: '+', removed: '-' })[kind] + `[${text}]`)
      .join('')

  it('finds new, dropped and unchanged words', () => {
    expect(show('Sort the old ticket.', 'Sort the ticket. Never guess.')).toBe(
      '[Sort the ]-[old ][ticket.]+[ Never guess.]',
    )
    expect(show('Same', 'Same')).toBe('[Same]')
    expect(show('', 'New')).toBe('+[New]')
  })

  it.each([
    ['a b c d', 'a x c y d'],
    ['one\n two  three', 'two three\n four'],
    ['x '.repeat(3000), 'y '.repeat(3000)],
  ])('loses nothing of both texts', (before, after) => {
    const parts = diffWords(before, after)
    const side = (without: string) =>
      parts.filter((part) => part.kind !== without).map((part) => part.text).join('')
    expect(side('added')).toBe(before)
    expect(side('removed')).toBe(after)
  })
})

it('says how long ago something was', () => {
  const now = Date.UTC(2026, 0, 10, 12)
  expect(formatRelativeTime('2026-01-10 11:59:40', now)).toBe('just now')
  expect(formatRelativeTime('2026-01-10 11:15:00', now)).toBe('45 minutes ago')
  expect(formatRelativeTime('2026-01-10 09:00:00', now)).toBe('3 hours ago')
  expect(formatRelativeTime('2026-01-09 11:00:00', now)).toBe('yesterday')
  expect(formatRelativeTime('2025-06-01 11:00:00', now)).toContain('2025')
})
