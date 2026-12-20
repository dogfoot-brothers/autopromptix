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
