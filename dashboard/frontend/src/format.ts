export const formatScore = (score: number) => score.toFixed(2)

export const formatValue = (value: unknown): string =>
  value === null || value === undefined
    ? '-'
    : typeof value === 'string'
      ? value
      : JSON.stringify(value, null, 2)

/** SQLite timestamps are UTC without saying so. */
export const parseTimestamp = (timestamp: string) => new Date(`${timestamp.replace(' ', 'T')}Z`)

export const formatTime = (timestamp: string) =>
  parseTimestamp(timestamp).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })

export const formatDate = (timestamp: string) =>
  parseTimestamp(timestamp).toLocaleDateString(undefined, { dateStyle: 'medium' })
/** For tables: one long value must not fill the page. */
export const shortValue = (value: unknown, length = 300) => {
  const text = formatValue(value)
  return text.length > length ? `${text.slice(0, length)}…` : text
}

/** ISO time with an offset, as pools use it. */
export const formatIsoTime = (time: string | null) => {
  const date = new Date(time ?? '')
  return Number.isNaN(date.getTime())
    ? 'Unknown time'
    : date.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
}

/** Address of a pool's page. */
export const poolPagePath = (name: string) => `/test-pools/${encodeURIComponent(name)}`

/** Address of a function's page. */
export const functionPath = (id: string) => `/functions/${encodeURIComponent(id)}`

export const formatPercent = (share: number) => `${Math.round(share * 100)}%`

/** With its sign, for example +0.43. */
export const formatChange = (change: number) => `${change < 0 ? '' : '+'}${change.toFixed(2)}`

const RELATIVE = new Intl.RelativeTimeFormat('en', { numeric: 'auto' })
const UNITS = [
  ['minute', 60],
  ['hour', 60 * 60],
  ['day', 24 * 60 * 60],
] as const

/** "5 minutes ago" for the last week, then the date. */
export const formatRelativeTime = (timestamp: string, now = Date.now()) => {
  const time = parseTimestamp(timestamp)
  const seconds = (now - time.getTime()) / 1000
  // The clock of the server can be ahead of this one.
  if (seconds < 60) return seconds > -300 ? 'just now' : formatTime(timestamp)
  if (seconds >= 7 * 24 * 60 * 60) return formatDate(timestamp)
  const [unit, length] = [...UNITS].reverse().find(([, size]) => seconds >= size)!
  return RELATIVE.format(-Math.floor(seconds / length), unit)
}
