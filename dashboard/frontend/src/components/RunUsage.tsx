import { Typography } from '@mui/material'
import { RunReport } from '../services/api'
import { formatCost, formatTokens, PURPOSES } from '../usageFormat'

/** Tokens and cost of a test run in one line. */
export const RunUsage: React.FC<{ usage: RunReport['usage'] }> = ({ usage }) => {
  if (!usage || usage.calls + usage.saved_calls === 0) return null
  const parts = usage.by_purpose
    .filter((part) => part.calls > 0)
    .map((part) => `${PURPOSES[part.purpose] ?? part.purpose}: ${formatTokens(part.tokens)}`)
  return (
    <Typography variant="body2" color="text.secondary">
      Tokens: {formatTokens(usage.tokens)} in {usage.calls} LLM calls. Cost: {formatCost(usage)}.
      {parts.length > 1 && ` ${parts.join(', ')}.`}
      {usage.saved_calls > 0 && ` The cache saved ${formatTokens(usage.saved_tokens)} tokens.`}
    </Typography>
  )
}
