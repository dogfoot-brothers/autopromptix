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
