import { useCallback, useEffect, useRef, useState } from 'react'
import { Alert, Box, Button, Chip, Link, MenuItem, TextField, Typography } from '@mui/material'
import MonitoringIcon from '@mui/icons-material/MonitorHeart'
import { Link as RouterLink } from 'react-router-dom'
import { io } from 'socket.io-client'
import {
  acceptAlert,
  Figures,
  getAlerts,
  getFunctions,
  getMonitoring,
  MonitoredCall,
} from '../services/api'
import { formatTime, functionPath, parseTimestamp } from '../format'
import { useAttempt, useLoad } from '../hooks'
import { useSession } from '../session'
import { LineChart } from './ScoreChart'
import { Column, DataTable, ErrorAlert, Loading, PageHeader, Section } from './ui'
import { Spent, STATES } from './UsageBudgets'

const PERIODS = [
  { minutes: 60, label: 'Last hour' },
  { minutes: 24 * 60, label: 'Last 24 hours' },
  { minutes: 7 * 24 * 60, label: 'Last 7 days' },
]
const SHOWN_CALLS = 50
// New calls appear at once. The numbers above them follow at most this often.
const REFRESH_MS = 5000

const UNUSUAL: Record<string, string> = {
  empty: 'Empty answer',
  refusal: 'Refusal',
  longer: 'Much longer than usual',
  shorter: 'Much shorter than usual',
}
const STATUS = { open: 'open', resolved: 'back to normal', accepted: 'accepted as normal' }

const seconds = (value: number | null) => (value === null ? '-' : `${value.toFixed(2)} s`)
const percent = (value: number) => `${Math.round(value * 100)}%`
const working = ({ calls, failures }: Figures) => 1 - failures / calls

/** A round number that is at least the largest value. */
const scaleEnd = (values: number[]) => {
  const largest = Math.max(...values, 0.01)
  const unit = 10 ** Math.floor(Math.log10(largest))
  const step = [1, 2, 5, 10].find((factor) => factor * unit >= largest) ?? 10
  return Number((step * unit).toPrecision(1))
}

const FunctionLink: React.FC<{ id: string }> = ({ id }) => (
  <Link component={RouterLink} to={functionPath(id)}>
    {id}
  </Link>
)

const Monitoring: React.FC = () => {
  const [minutes, setMinutes] = useState(60)
  const [functionId, setFunctionId] = useState('')
  const load = useCallback(async () => {
    const chosen = functionId || undefined
    const [overview, alerts] = await Promise.all([getMonitoring(minutes, chosen), getAlerts(chosen)])
    return { overview, alerts }
  }, [minutes, functionId])
  const { data, error: loadError, reload } = useLoad(load)
  const { data: functions } = useLoad(getFunctions)
  const { error, attempt } = useAttempt()
  const { can } = useSession()
  const [live, setLive] = useState<MonitoredCall[]>([])
  const [connected, setConnected] = useState(false)

  // The connection stays while the period or the function changes.
  const refresh = useRef(reload)
  refresh.current = reload

  useEffect(() => {
    let timer: number | undefined
    const refreshSoon = () => {
      timer ??= window.setTimeout(() => {
        timer = undefined
        refresh.current()
      }, REFRESH_MS)
    }
    const socket = io()
    socket.on('connect', () => {
      setConnected(true)
      socket.emit('watch_calls')
    })
    socket.on('disconnect', () => setConnected(false))
    socket.on('calls', ({ calls }: { calls: MonitoredCall[] }) => {
      setLive((known) => [...[...calls].reverse(), ...known].slice(0, 500))
      refreshSoon()
    })
    socket.on('event', ({ event }: { event: string }) => {
      if (event.startsWith('alert.') || event.startsWith('budget.')) refresh.current()
    })
    return () => {
      window.clearTimeout(timer)
      socket.disconnect()
    }
  }, [])

  if (!data) return loadError ? <ErrorAlert message={loadError} onRetry={reload} /> : <Loading />

  const { overview, alerts } = data
  const { total, timeline, limits } = overview
  const known = new Set(live.map((call) => call.id))
  const calls = [...live, ...overview.recent_calls.filter((call) => !known.has(call.id))]
    .filter((call) => !functionId || call.function_id === functionId)
    .sort((a, b) => b.id - a.id)
    .slice(0, SHOWN_CALLS)
  const timed = timeline.filter((part) => part.median_seconds !== null)
  const closed = alerts.filter((alert) => alert.status !== 'open')

  const details = (part: Figures) => `${part.calls} calls, ${part.failures} failed`
  const figures: Column<Figures>[] = [
    { label: 'Calls', align: 'right', value: (row) => row.calls },
    { label: 'Failed', align: 'right', value: (row) => row.failures },
    { label: 'Median time', align: 'right', value: (row) => seconds(row.median_seconds) },
    { label: '95% within', align: 'right', value: (row) => seconds(row.slow_seconds) },
  ]

  return (
    <Box>
      <PageHeader
        title="Monitoring"
        icon={MonitoringIcon}
        subtitle="Ordinary calls of decorated functions, from every program that uses this database. Test runs are not included."
        action={
          <Chip
            label={connected ? 'Live' : 'Not connected'}
            color={connected ? 'success' : 'default'}
            variant="outlined"
          />
        }
      />
      <ErrorAlert message={error ?? loadError} />

      <Box sx={{ display: 'flex', gap: 2, flexWrap: 'wrap', mb: 3 }}>
        <TextField
          select
          size="small"
          label="Period"
          value={minutes}
          onChange={(event) => setMinutes(Number(event.target.value))}
          sx={{ minWidth: 160 }}
        >
          {PERIODS.map((period) => (
            <MenuItem key={period.minutes} value={period.minutes}>
              {period.label}
            </MenuItem>
          ))}
        </TextField>
        <TextField
          select
          size="small"
          label="Function"
          value={functionId}
          onChange={(event) => setFunctionId(event.target.value)}
          sx={{ minWidth: 220 }}
          SelectProps={{ displayEmpty: true }}
          InputLabelProps={{ shrink: true }}
        >
          <MenuItem value="">All functions</MenuItem>
          {(functions ?? []).map(({ id }) => (
            <MenuItem key={id} value={id}>
              {id}
            </MenuItem>
          ))}
        </TextField>
      </Box>

      <Section title="Problems">
        {overview.alerts.length === 0 && (
          <Typography color="text.secondary">No open problems.</Typography>
        )}
        {overview.alerts.map((alert) => (
          <Alert
            key={alert.id}
            severity="warning"
            sx={{ mb: 1 }}
            action={
              can('member') && (
                <Button
                  color="inherit"
                  size="small"
                  aria-label={`Accept as normal: ${alert.message}`}
                  onClick={() =>
                    attempt(async () => {
                      await acceptAlert(alert.id)
                      await reload()
                    })
                  }
                >
                  Accept as normal
                </Button>
              )
            }
          >
            {alert.message} Since {formatTime(alert.timestamp)}.
          </Alert>
        ))}
        <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>
          Each function is compared with its own past: the last {limits.recent} calls with at least{' '}
          {limits.past} before them. Only {limits.failures_in_a_row} failures in a row count sooner.
        </Typography>
      </Section>

      <Section title="Cost of ordinary calls">
        {(overview.budgets ?? []).length === 0 ? (
          <Typography color="text.secondary">
            No limit is set. An admin can add a budget for ordinary calls on the page{' '}
            <Link component={RouterLink} to="/usage">
              Usage
            </Link>
            . It warns and stops nothing.
          </Typography>
        ) : (
          <DataTable
            label="Budgets for ordinary calls"
            rows={overview.budgets ?? []}
            rowKey={(budget) => String(budget.id)}
            columns={[
              { label: 'Budget', longText: true, value: (budget) => budget.description },
              { label: 'Used', value: (budget) => <Spent budget={budget} /> },
              {
                label: 'State',
                value: ({ state }) => <Chip size="small" variant="outlined" {...STATES[state]} />,
              },
            ]}
          />
        )}
      </Section>

      {total.calls > 0 && (
        <>
          <Section title="Calls without a failure">
            <LineChart
              label={`Share of calls without a failure in ${timeline.length} parts of the period`}
              format={percent}
              formatTick={percent}
              points={timeline.map((part) => ({
                key: part.start,
                score: working(part),
                name: formatTime(part.start),
                details: details(part),
              }))}
            />
          </Section>
          {timed.length > 0 && (
            <Section title="Median time of a call in seconds">
              <LineChart
                label={`Median seconds per call in ${timed.length} parts of the period`}
                format={seconds}
                max={scaleEnd(timed.map((part) => part.median_seconds ?? 0))}
                points={timed.map((part) => ({
                  key: part.start,
                  score: part.median_seconds ?? 0,
                  name: formatTime(part.start),
                  details: details(part),
                }))}
              />
              {overview.functions.length > 1 && (
                <Typography variant="body2" color="text.secondary">
                  This also changes when fast and slow functions are called in another proportion.
                  Choose a function to see only its own time.
                </Typography>
              )}
            </Section>
          )}
          <Section title="Numbers over time">
            <Box component="details">
              <Box component="summary" sx={{ cursor: 'pointer' }}>
                Show the numbers behind the charts. Parts without calls are left out.
              </Box>
              <DataTable
                label="Calls over time"
                rows={[...timeline].reverse()}
                rowKey={(part) => part.start}
                columns={[
                  { label: 'From', value: (part) => formatTime(part.start) },
                  ...(figures as Column<(typeof timeline)[number]>[]),
                ]}
              />
            </Box>
          </Section>
        </>
      )}

      <Section title="Functions">
        {overview.truncated && (
          <Alert severity="info" sx={{ mb: 2 }}>
            There were more calls than can be shown. The numbers cover the newest {total.calls}.
          </Alert>
        )}
        {overview.functions.length === 0 ? (
          <Typography color="text.secondary">No calls in this period.</Typography>
        ) : (
          <DataTable
            label="Functions with calls"
            rows={overview.functions}
            rowKey={(row) => row.function_id}
            columns={[
              { label: 'Function', value: (row) => <FunctionLink id={row.function_id} /> },
              ...(figures as Column<(typeof overview.functions)[number]>[]),
              { label: 'Unusual lately', align: 'right', value: (row) => row.unusual },
              {
                label: 'State',
                value: (row) =>
                  row.alerts > 0
                    ? `${row.alerts} open problem${row.alerts === 1 ? '' : 's'}`
                    : row.calls_missing > 0
                      ? `${row.calls_missing} more calls needed to judge`
                      : 'Normal',
              },
            ]}
          />
        )}
      </Section>

      <Section title="Newest calls">
        {calls.length === 0 ? (
          <Typography color="text.secondary">New calls appear here by themselves.</Typography>
        ) : (
          <DataTable
            label="Newest calls"
            rows={calls}
            rowKey={(call) => String(call.id)}
            columns={[
              {
                label: 'Time',
                value: (call) => parseTimestamp(call.timestamp).toLocaleTimeString(),
              },
              { label: 'Function', value: (call) => <FunctionLink id={call.function_id} /> },
              { label: 'Duration', align: 'right', value: (call) => seconds(call.seconds) },
              {
                label: 'Result',
                value: (call) =>
                  call.success ? (
                    'OK'
                  ) : (
                    <Chip size="small" color="error" variant="outlined" label={call.error} />
                  ),
              },
              {
                label: 'Unusual',
                value: (call) => (call.success && call.unusual ? UNUSUAL[call.unusual] : ''),
              },
            ]}
          />
        )}
      </Section>

      {closed.length > 0 && (
        <Section title="Earlier problems">
          <DataTable
            label="Earlier problems"
            rows={closed}
            rowKey={(alert) => String(alert.id)}
            columns={[
              { label: 'From', value: (alert) => formatTime(alert.timestamp) },
              { label: 'To', value: (alert) => (alert.closed ? formatTime(alert.closed) : '-') },
              { label: 'Problem', longText: true, value: (alert) => alert.message },
              {
                label: 'End',
                value: (alert) =>
                  [STATUS[alert.status], alert.username && `by ${alert.username}`]
                    .filter(Boolean)
                    .join(' '),
              },
            ]}
          />
        </Section>
      )}
    </Box>
  )
}

export default Monitoring
