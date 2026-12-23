import { useState } from 'react'
import {
  Alert,
  Box,
  Button,
  Card,
  CardContent,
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
  getUsageSuggestions,
  usageReportUrl,
  UsageStatistics,
  UsageSummary,
} from '../services/api'
import { functionPath } from '../format'
import { useLoad } from '../hooks'
import {
  daysBetween,
  formatCompact,
  formatCost,
  formatMoney,
  formatTokens,
  PURPOSES,
} from '../usageFormat'
import { Budgets, Prices } from './UsageBudgets'
import UsageChart from './UsageChart'
import { Column, DataTable, ErrorAlert, Loading, PageHeader, Section } from './ui'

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

const Tile: React.FC<{ label: string; value: string; children?: React.ReactNode }> = ({
  label,
  value,
  children,
}) => (
  <Grid item xs={12} sm={6} md={3}>
    <Card sx={{ height: '100%' }}>
      <CardContent>
        <Typography variant="body2" color="text.secondary">
          {label}
        </Typography>
        <Typography variant="h5" sx={{ fontWeight: 600, overflowWrap: 'anywhere' }}>
          {value}
        </Typography>
        <Typography variant="body2" color="text.secondary">
          {children}
        </Typography>
      </CardContent>
    </Card>
  </Grid>
)

const seconds = (value: number | null) => (value === null ? '-' : `${value.toFixed(1)} s`)

const NUMBERS: Column<UsageSummary>[] = [
  { label: 'Calls', align: 'right', value: (row) => formatTokens(row.calls) },
  { label: 'Input', align: 'right', value: (row) => formatTokens(row.input_tokens) },
  { label: 'Output', align: 'right', value: (row) => formatTokens(row.output_tokens) },
  { label: 'Cost', align: 'right', value: (row) => formatCost(row) },
  { label: 'Average time', align: 'right', value: (row) => seconds(row.average_seconds) },
]

interface BreakdownProps<Row> {
  title: string
  rows: Row[]
  name: (row: Row) => string
}

const Breakdown = <Row extends UsageSummary>({ title, rows, name }: BreakdownProps<Row>) => (
  <Section title={title}>
    <DataTable
      label={title}
      rows={rows}
      rowKey={name}
      columns={[{ label: 'Name', longText: true, value: name }, ...NUMBERS]}
    />
  </Section>
)

const Daily: React.FC<{ usage: UsageStatistics }> = ({ usage }) => {
  const [measure, setMeasure] = useState('tokens')
  const days = new Map(usage.by_day.map((day) => [day.day, day]))
  const cost = measure === 'cost'

  const columns = daysBetween(usage.since, usage.until).map((day) => {
    const row = days.get(day)
    if (!row) return { day, value: 0, text: 'No calls', details: '' }
    return {
      day,
      value: (cost ? row.cost : row.tokens) ?? 0,
      text: cost ? `Cost: ${formatCost(row)}` : `${formatTokens(row.tokens)} tokens`,
      details: `${formatTokens(row.calls)} calls`,
    }
  })

  return (
    <Section title={cost ? 'Cost per day' : 'Tokens per day'}>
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
      {cost && !usage.totals.cost_complete && (
        <Typography variant="body2" color="text.secondary" gutterBottom>
          The cost of some calls is unknown and missing here.
        </Typography>
      )}
      <Box sx={{ mb: 2 }}>
        <UsageChart
          label={`${cost ? 'Cost' : 'Tokens'} on each day from ${usage.since} to ${usage.until}`}
          columns={columns}
          format={cost ? formatMoney : formatCompact}
        />
      </Box>
      {/* Up to 90 rows would push everything else far down. */}
      <Box
        role="region"
        aria-label="Usage per day, scrollable"
        tabIndex={0}
        sx={{ maxHeight: 320, overflow: 'auto' }}
      >
        <DataTable
          label="Usage per day"
          rows={[...usage.by_day].reverse()}
          rowKey={(row) => row.day}
          columns={[{ label: 'Day (UTC)', value: (row) => row.day }, ...NUMBERS]}
        />
      </Box>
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

  if (!data) return error ? <ErrorAlert message={error} /> : <Loading />

  const { usage, suggestions } = data
  const { totals } = usage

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
        <Tile label="Tokens" value={formatTokens(totals.tokens)}>
          {formatTokens(totals.input_tokens)} input, {formatTokens(totals.output_tokens)} output
        </Tile>
        <Tile label="Cost" value={formatCost(totals)}>
          {!totals.cost_complete && 'Some prices or tokens are unknown'}
        </Tile>
        <Tile label="LLM calls" value={formatTokens(totals.calls)}>
          {totals.failed_calls > 0 && `${totals.failed_calls} failed. `}
          {totals.unknown_calls > 0 && `${totals.unknown_calls} did not tell their tokens.`}
        </Tile>
        <Tile label="Saved by the cache" value={`${formatTokens(totals.saved_tokens)} tokens`}>
          {formatTokens(totals.saved_calls)} calls
        </Tile>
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
        <Section title="Tokens per day">
          <Typography color="text.secondary">
            No LLM calls in this period. The mock provider does not count.
          </Typography>
        </Section>
      ) : (
        <>
          <Daily usage={usage} />
          <Breakdown
            title="By model"
            rows={usage.by_model}
            name={(row) => row.model ?? 'unnamed'}
          />
          <Breakdown
            title="By function"
            rows={usage.by_function}
            name={(row) => row.function_id ?? 'no function'}
          />
          <Breakdown
            title="By purpose"
            rows={usage.by_purpose}
            name={(row) => PURPOSES[row.purpose] ?? row.purpose}
          />
        </>
      )}

      {/* The key loads the budgets again, since those in dollars depend on the prices. */}
      <Budgets key={priceChanges} />
      <Prices missing={usage.models_without_price} onChange={showNewCosts} />
    </Box>
  )
}

export default Usage
