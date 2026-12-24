import { UsageSummary } from './services/api'

const whole = new Intl.NumberFormat('en-US', { maximumFractionDigits: 0 })
const compact = new Intl.NumberFormat('en-US', { notation: 'compact', maximumFractionDigits: 1 })

export const formatTokens = (tokens: number | null) =>
  tokens === null ? 'unknown' : whole.format(tokens)

export const formatCompact = (value: number) => compact.format(value)

export const formatMoney = (amount: number) => {
  if (amount > 0 && amount < 0.0001) return '<$0.0001'
  const digits = amount > 0 && amount < 0.1 ? 4 : 2
  return `$${amount.toLocaleString('en-US', {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })}`
}

export const formatCost = ({ cost, cost_complete }: Pick<UsageSummary, 'cost' | 'cost_complete'>) =>
  cost === null ? 'unknown' : `${cost_complete ? '' : 'at least '}${formatMoney(cost)}`

/** What LLM calls are for, as the server names it. */
export const PURPOSES: Record<string, string> = {
  call: 'Ordinary calls',
  function: 'Functions under test',
  judge: 'Scoring',
  improver: 'Improving prompts',
  optimizer: 'Optimizing prompts',
  test_data: 'Writing and sorting test cases',
  analysis: 'Explaining failures',
}

const DAY = 24 * 60 * 60 * 1000

/** Every day from `since` to `until`, both as YYYY-MM-DD. */
export const daysBetween = (since: string, until: string) => {
  const days = []
  for (let time = Date.parse(since); time <= Date.parse(until); time += DAY) {
    days.push(new Date(time).toISOString().slice(0, 10))
  }
  return days
}

/** The highest value of an axis that has room for `value` and a round number in the middle. */
export const axisMaximum = (value: number) => {
  if (value <= 0) return 1
  const power = 10 ** Math.floor(Math.log10(value))
  return power * ([1, 2, 4, 6, 8, 10].find((step) => step * power >= value) ?? 10)
}
