import { Box, Chip, Link, Typography } from '@mui/material'
import FunctionsIcon from '@mui/icons-material/Functions'
import SearchOffIcon from '@mui/icons-material/SearchOff'
import { Link as RouterLink } from 'react-router-dom'
import { FunctionInfo, getFunctions } from '../services/api'
import { functionPath } from '../format'
import { useLoad, useUrlState } from '../hooks'
import { functionStatus, gap } from '../status'
import ListToolbar from './ListToolbar'
import ScoreBar from './ScoreBar'
import StatusChip from './StatusChip'
import Time from './Time'
import { DataTable, EmptyState, ErrorAlert, Loading, PageHeader, Section } from './ui'

const FILTERS = [
  { value: 'all', label: 'All' },
  { value: 'below', label: 'Below target' },
  { value: 'passed', label: 'On target' },
  { value: 'untested', label: 'Not tested' },
  { value: 'unloaded', label: 'Not loaded' },
]

const byName = (a: FunctionInfo, b: FunctionInfo) => a.name.localeCompare(b.name)
const lastRun = (func: FunctionInfo) => func.stats.latest_run?.timestamp ?? ''
// What can be worked on comes first: loaded functions, those furthest below their target on top.
const urgency = (func: FunctionInfo) =>
  !func.registered ? -2 : functionStatus(func) === 'untested' ? 0 : gap(func) || -1

const ORDERS: Record<string, { label: string; compare: typeof byName }> = {
  attention: {
    label: 'Needs attention first',
    compare: (a, b) => urgency(b) - urgency(a) || byName(a, b),
  },
  name: { label: 'Name', compare: byName },
  score: {
    label: 'Lowest score first',
    compare: (a, b) =>
      (a.stats.latest_run?.initial_score ?? 2) - (b.stats.latest_run?.initial_score ?? 2) ||
      byName(a, b),
  },
  recent: {
    label: 'Last tested first',
    compare: (a, b) => lastRun(b).localeCompare(lastRun(a)) || byName(a, b),
  },
}

const Functions: React.FC = () => {
  const { data: functions, error, reload } = useLoad(getFunctions)
  const [search, setSearch] = useUrlState('q')
  const [filter, setFilter] = useUrlState('show', 'all')
  const [order, setOrder] = useUrlState('sort', 'attention')

  if (!functions) return error ? <ErrorAlert message={error} onRetry={reload} /> : <Loading />

  const words = search.toLowerCase().split(/\s+/)
  const shown = functions
    .filter((func) => {
      const text = `${func.id} ${func.metadata.description ?? ''}`.toLowerCase()
      return words.every((word) => text.includes(word))
    })
    .filter(
      (func) =>
        filter === 'all' ||
        (filter === 'unloaded' ? !func.registered : functionStatus(func) === filter),
    )
    .sort((ORDERS[order] ?? ORDERS.attention).compare)

  return (
    <Box>
      <PageHeader title="Functions" subtitle="The AI functions that AutoPromptix can test" />

      {functions.length === 0 ? (
        <EmptyState icon={FunctionsIcon} title="No functions yet">
          Mark a function with <code>@autopromptix.test</code> and start the server with{' '}
          <code>autopromptix serve --load your_module.py</code>. The{' '}
          <Link component={RouterLink} to="/">
            dashboard
          </Link>{' '}
          shows an example.
        </EmptyState>
      ) : (
        <>
          <ListToolbar
            label="Search functions"
            search={search}
            onSearch={setSearch}
            choices={[
              { label: 'Show', value: filter, onChange: setFilter, options: FILTERS },
              {
                label: 'Order',
                value: order in ORDERS ? order : 'attention',
                onChange: setOrder,
                options: Object.entries(ORDERS).map(([value, { label }]) => ({ value, label })),
              },
            ]}
            shown={shown.length}
            total={functions.length}
          />
          {shown.length === 0 ? (
            <EmptyState icon={SearchOffIcon} title="No function matches">
              Try another word or show all functions.
            </EmptyState>
          ) : (
            <Section title="Results of the last test">
              <DataTable
                label="Functions"
                rows={shown}
                rowKey={(func) => func.id}
                columns={[
                  {
                    label: 'Function',
                    longText: true,
                    value: (func) => (
                      <>
                        <Link
                          component={RouterLink}
                          to={functionPath(func.id)}
                          sx={{ fontWeight: 600 }}
                        >
                          {func.name}
                        </Link>
                        <Typography variant="caption" color="text.secondary" component="div">
                          {func.module}
                        </Typography>
                        {func.metadata.description && (
                          <Typography variant="body2" color="text.secondary">
                            {func.metadata.description}
                          </Typography>
                        )}
                      </>
                    ),
                  },
                  {
                    label: 'Status',
                    value: (func) => (
                      <Box sx={{ display: 'inline-flex', flexWrap: 'wrap', gap: 0.5 }}>
                        <StatusChip status={functionStatus(func)} />
                        {!func.registered && (
                          <Chip label="Not loaded" size="small" variant="outlined" />
                        )}
                      </Box>
                    ),
                  },
                  {
                    label: 'Score',
                    value: ({ stats: { latest_run: run } }) =>
                      run && <ScoreBar score={run.initial_score} target={run.target_score} />,
                  },
                  {
                    label: 'Last test',
                    value: ({ stats: { latest_run: run } }) =>
                      run && <Time value={run.timestamp} />,
                  },
                  {
                    label: 'Test pool',
                    value: ({ test_pool_info: pool }) => pool && `${pool.total_cases} cases`,
                  },
                ]}
              />
            </Section>
          )}
        </>
      )}
    </Box>
  )
}

export default Functions
