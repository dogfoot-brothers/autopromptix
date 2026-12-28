import { useState } from 'react'
import {
  Alert,
  Box,
  Button,
  Grid,
  Link,
  MenuItem,
  TextField,
  Typography,
} from '@mui/material'
import UsageIcon from '@mui/icons-material/DataUsage'
import { Link as RouterLink } from 'react-router-dom'
import {
  getUsage,
  getUsageCalls,
  getUsageSuggestions,
  UsageCall,
  UsageCalls,
  usageReportUrl,
  UsageStatistics,
  UsageSummary,
} from '../services/api'
import { formatTime, functionPath } from '../format'
import { useLoad, useUrlState } from '../hooks'
import {
  daysBetween,
  formatCompact,
  formatCost,
  formatMoney,
  formatTokens,
  PURPOSES,
} from '../usageFormat'
import StatTile from './StatTile'
import { Budgets, Prices } from './UsageBudgets'
import UsageChart from './UsageChart'
import { Column, DataTable, DataTableProps, ErrorAlert, Loading, PageHeader, Section } from './ui'

// More days would not leave a visible column for each.
const PERIODS = [7, 30, 90]
// One stable function per period, as useLoad needs it.
const LOADERS = Object.fromEntries(
  PERIODS.map((days) => [
    days,
    async () => {
      const [usage, suggestions] = await Promise.all([getUsage(days), getUsageSuggestions()])
      return { usage, suggestions, days }
    },
  ]),
)
const CALL_LOADERS = Object.fromEntries(PERIODS.map((days) => [days, () => getUsageCalls(days)]))

const seconds = (value: number | null) => (value === null ? '-' : `${value.toFixed(1)} s`)

const NUMBERS: Column<UsageSummary>[] = [
  { label: 'Calls', align: 'right', value: (row) => formatTokens(row.calls) },
  { label: 'Input', align: 'right', value: (row) => formatTokens(row.input_tokens) },
  { label: 'Output', align: 'right', value: (row) => formatTokens(row.output_tokens) },
  { label: 'Cost', align: 'right', value: (row) => formatCost(row) },
  { label: 'Average time', align: 'right', value: (row) => seconds(row.average_seconds) },
]

const purposeOf = (row: { purpose: string }) => PURPOSES[row.purpose] ?? row.purpose

/** Up to 100 rows would push everything else far down. */
const ScrollingTable = <Row,>(props: DataTableProps<Row>) => (
  <Box
    role="region"
    aria-label={`${props.label}, scrollable`}
    tabIndex={0}
    sx={{ maxHeight: 400, overflow: 'auto' }}
  >
    <DataTable {...props} />
  </Box>
)

const named = <Row extends UsageSummary>(
  label: string,
  title: string,
  rows: Row[],
  name: (row: Row) => string,
) => (
  <ScrollingTable
    label={label}
    rows={rows}
    rowKey={name}
    columns={[{ label: title, longText: true, value: name }, ...NUMBERS]}
  />
)

interface MeasuredProps {
  label: string
  /** Oldest first. No `usage`: there were no calls. */
  entries: { id: string; label: string; usage?: UsageSummary; details: string }[]
  ends?: [string, string]
}

/** Columns of tokens or of the cost. */
const MeasuredChart: React.FC<MeasuredProps> = ({ label, entries, ends }) => {
  const [measure, setMeasure] = useState('tokens')
  const cost = measure === 'cost'
  const incomplete = entries.some(({ usage }) => usage && !usage.cost_complete)

  const columns = entries.map(({ id, label, usage, details }) => {
    if (!usage) return { id, label, value: 0, text: 'No calls', details }
    return {
      id,
      label,
      value: (cost ? usage.cost : usage.tokens) ?? 0,
      text: cost ? `Cost: ${formatCost(usage)}` : `${formatTokens(usage.tokens)} tokens`,
      details,
    }
  })

  return (
    <>
      <TextField
        select
        size="small"
        label="Show"
        value={measure}
        onChange={(event) => setMeasure(event.target.value)}
        sx={{ mb: 2, minWidth: 140 }}
      >
        <MenuItem value="tokens">Tokens</MenuItem>
        <MenuItem value="cost">Cost</MenuItem>
      </TextField>
      {cost && incomplete && (
        <Typography variant="body2" color="text.secondary" gutterBottom>
          The cost of some calls is unknown and missing here.
        </Typography>
      )}
      <Box sx={{ mb: 2 }}>
        <UsageChart
          label={`${cost ? 'Cost' : 'Tokens'} ${label}`}
          columns={columns}
          ends={ends}
          format={cost ? formatMoney : formatCompact}
        />
      </Box>
    </>
  )
}

const Daily: React.FC<{ usage: UsageStatistics }> = ({ usage }) => {
  const days = new Map(usage.by_day.map((day) => [day.day, day]))
  const entries = daysBetween(usage.since, usage.until).map((day) => {
    const row = days.get(day)
    const details = row ? `${formatTokens(row.calls)} LLM calls` : ''
    return { id: day, label: day, usage: row, details }
  })
  return (
    <>
      <MeasuredChart
        label={`on each day from ${usage.since} to ${usage.until}`}
        entries={entries}
      />
      {named('Usage per day', 'Day (UTC)', [...usage.by_day].reverse(), (row) => row.day)}
    </>
  )
}

/** How often a call asked the LLM. */
const requests = ({ calls, failed_calls, saved_calls }: UsageCall) =>
  formatTokens(calls) +
  (failed_calls > 0 ? ` (${failed_calls} failed)` : '') +
  (saved_calls > 0 ? ` + ${saved_calls} from the cache` : '')

const CALL_COLUMNS: Column<UsageCall>[] = [
  {
    label: 'Time',
    value: (call) => (
      <Box component="span" sx={{ whiteSpace: 'nowrap' }}>
        {formatTime(call.timestamp)}
      </Box>
    ),
  },
  {
    label: 'Function',
    longText: true,
    value: (call) => (
      <>
        {call.function_id ? (
          <Link component={RouterLink} to={functionPath(call.function_id)}>
            {call.function_id}
          </Link>
        ) : (
          'no function'
        )}
        <Typography variant="caption" color="text.secondary" component="div">
          {[purposeOf(call), ...call.models].join(' · ')}
        </Typography>
      </>
    ),
  },
  { label: 'LLM calls', align: 'right', value: requests },
  { label: 'Input', align: 'right', value: (call) => formatTokens(call.input_tokens) },
  { label: 'Output', align: 'right', value: (call) => formatTokens(call.output_tokens) },
  { label: 'Cost', align: 'right', value: formatCost },
  { label: 'LLM time', align: 'right', value: (call) => seconds(call.seconds) },
]

/** Every call by itself. `load` must keep its identity between renders. */
const PerCall: React.FC<{ load: () => Promise<UsageCalls> }> = ({ load }) => {
  const { data, error, reload } = useLoad(load)
  if (error) return <ErrorAlert message={error} onRetry={reload} />
  if (!data) return <Loading />
  const { calls, more } = data
  if (calls.length === 0) {
    return (
      <Typography color="text.secondary">
        {more ? 'The newest call has too many LLM calls to be listed.' : 'No calls in this period.'}
      </Typography>
    )
  }
  return (
    <>
      <MeasuredChart
        label={`of each of the newest ${calls.length} calls`}
        ends={['Oldest', 'Newest']}
        entries={[...calls].reverse().map((call) => ({
          id: call.id,
          label: formatTime(call.timestamp),
          usage: call,
          details: `${call.function_id ?? 'no function'}, ${purposeOf(call)}`,
        }))}
      />
      <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
        A row is one call of a function with everything it asked the LLM. In test runs, scoring an
        answer has its own row.
        {more && ` Only the newest ${calls.length} calls are shown.`}
      </Typography>
      <ScrollingTable
        label="Usage per call"
        rows={calls}
        rowKey={(call) => call.id}
        columns={CALL_COLUMNS}
      />
    </>
  )
}

const VIEWS = {
  day: 'Per day',
  call: 'Per call',
  model: 'By model',
  function: 'By function',
  purpose: 'By purpose',
}

interface DetailsProps {
  usage: UsageStatistics
  days: number
  priceChanges: number
}

/** One table, for which the reader chooses what a row stands for. */
const Details: React.FC<DetailsProps> = ({ usage, days, priceChanges }) => {
  const [chosen, setView] = useUrlState('by', 'day')
  // The address can say anything.
  const view = Object.keys(VIEWS).includes(chosen) ? chosen : 'day'
  return (
    <Section title="Details">
      <TextField
        select
        size="small"
        label="View"
        value={view}
        onChange={(event) => setView(event.target.value)}
        sx={{ mb: 2, mr: 2, minWidth: 160 }}
      >
        {Object.entries(VIEWS).map(([name, title]) => (
          <MenuItem key={name} value={name}>
            {title}
          </MenuItem>
        ))}
      </TextField>
      {view === 'day' && <Daily usage={usage} />}
      {/* The key loads the calls again, since their cost depends on the prices. */}
      {view === 'call' && <PerCall key={priceChanges} load={CALL_LOADERS[days]} />}
      {view === 'model' &&
        named('Usage by model', 'Model', usage.by_model, (row) => row.model ?? 'unnamed')}
      {view === 'function' &&
        named(
          'Usage by function',
          'Function',
          usage.by_function,
          (row) => row.function_id ?? 'no function',
        )}
      {view === 'purpose' && named('Usage by purpose', 'Purpose', usage.by_purpose, purposeOf)}
    </Section>
  )
}

const Usage: React.FC = () => {
  const [days, setDays] = useState(30)
  const [priceChanges, setPriceChanges] = useState(0)
  const { data, error, reload } = useLoad(LOADERS[days])

  const showNewCosts = async () => {
    setPriceChanges((count) => count + 1)
    await reload()
  }

  if (!data) return error ? <ErrorAlert message={error} onRetry={reload} /> : <Loading />

  const { usage, suggestions } = data
  const { totals } = usage
  const tiles = [
    {
      label: 'Tokens',
      value: formatTokens(totals.tokens),
      note: `${formatTokens(totals.input_tokens)} input, ${formatTokens(totals.output_tokens)} output`,
    },
    {
      label: 'Cost',
      value: formatCost(totals),
      note: totals.cost_complete ? undefined : 'Some prices or tokens are unknown',
    },
    {
      label: 'LLM calls',
      value: formatTokens(totals.calls),
      note: [
        totals.failed_calls > 0 && `${totals.failed_calls} failed.`,
        totals.unknown_calls > 0 && `${totals.unknown_calls} did not tell their tokens.`,
      ]
        .filter(Boolean)
        .join(' '),
    },
    {
      label: 'Saved by the cache',
      value: `${formatTokens(totals.saved_tokens)} tokens`,
      note: `${formatTokens(totals.saved_calls)} calls`,
    },
  ]

  return (
    <Box>
      <PageHeader
        title="Usage"
        icon={UsageIcon}
        subtitle="Tokens and cost of LLM calls, and budgets for testing"
        action={
          <Button href={usageReportUrl(days)} variant="outlined">
            Download report
          </Button>
        }
      />
      <ErrorAlert message={error} />

      <TextField
        select
        size="small"
        label="Period"
        value={days}
        onChange={(event) => setDays(Number(event.target.value))}
        sx={{ mb: 2, minWidth: 140 }}
      >
        {PERIODS.map((period) => (
          <MenuItem key={period} value={period}>
            {period} days
          </MenuItem>
        ))}
      </TextField>

      <Grid container spacing={2} sx={{ mb: 3 }}>
        {tiles.map((tile) => (
          <Grid item xs={6} md={3} key={tile.label}>
            <StatTile {...tile} />
          </Grid>
        ))}
      </Grid>

      {suggestions.length > 0 && (
        <Section title="Suggestions">
          {suggestions.map((suggestion) => (
            <Alert
              key={`${suggestion.kind} ${suggestion.function_id}`}
              severity="info"
              sx={{ mb: 1 }}
            >
              <Link component={RouterLink} to={functionPath(suggestion.function_id)}>
                {suggestion.function_id}
              </Link>
              : {suggestion.message}
            </Alert>
          ))}
        </Section>
      )}

      {usage.by_day.length === 0 ? (
        <Section title="Details">
          <Typography color="text.secondary">
            No LLM calls in this period. The mock provider does not count.
          </Typography>
        </Section>
      ) : (
        <Details usage={usage} days={data.days} priceChanges={priceChanges} />
      )}

      {/* The key loads the budgets again, since those in dollars depend on the prices. */}
      <Budgets key={priceChanges} />
      <Prices missing={usage.models_without_price} onChange={showNewCosts} />
    </Box>
  )
}

export default Usage
