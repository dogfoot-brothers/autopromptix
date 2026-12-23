import { Box } from '@mui/material'
import UpIcon from '@mui/icons-material/ArrowUpward'
import DownIcon from '@mui/icons-material/ArrowDownward'
import { RunSummary } from '../services/api'
import { formatChange, formatScore } from '../format'
import { runStatus } from '../status'
import StatusChip from './StatusChip'
import Time from './Time'
import { Column, DataTable } from './ui'

/** How a score changed. Says nothing about changes too small to be shown. */
export const Change: React.FC<{ value: number | null }> = ({ value }) => {
  if (value === null || Math.abs(value) < 0.005) return null
  const Icon = value > 0 ? UpIcon : DownIcon
  return (
    <Box
      component="span"
      sx={{
        display: 'inline-flex',
        alignItems: 'center',
        color: value > 0 ? 'success.main' : 'error.main',
        whiteSpace: 'nowrap',
      }}
    >
      <Icon sx={{ fontSize: 14 }} />
      {formatChange(value)}
    </Box>
  )
}

/** The change of every run since the same function's run before it. `runs` come newest first. */
export const scoreChanges = (runs: RunSummary[]) =>
  new Map(
    runs.map((run, index) => {
      const before = runs.slice(index + 1).find((other) => other.function_id === run.function_id)
      return [run.run_id, before ? run.initial_score - before.initial_score : null]
    }),
  )

interface Props {
  label: string
  runs: RunSummary[]
  /** All runs, if `runs` are only the first of them: for the change of the last one shown. */
  all?: RunSummary[]
  /** Columns before and after the time and the scores. */
  before?: Column<RunSummary>[]
  after?: Column<RunSummary>[]
}

const RunsTable: React.FC<Props> = ({ label, runs, all = runs, before = [], after = [] }) => {
  const changes = scoreChanges(all)
  const time: Column<RunSummary> = {
    label: 'Time',
    value: (run) => <Time value={run.timestamp} />,
  }
  const [first, ...others] = [...before, time]
  return (
    <DataTable
      label={label}
      rows={runs}
      rowKey={(run) => run.run_id}
      phone="table"
      columns={[
        {
          ...first,
          // There is no room for more columns on a phone. The first one takes them in.
          value: (run) => (
            <>
              {first.value(run)}
              <Box
                sx={{
                  display: { xs: 'flex', sm: 'none' },
                  flexWrap: 'wrap',
                  alignItems: 'center',
                  gap: 1,
                  mt: 0.5,
                  color: 'text.secondary',
                }}
              >
                <StatusChip status={runStatus(run)} />
                {first !== time && time.value(run)}
              </Box>
            </>
          ),
        },
        ...others.map((column) => ({ ...column, hideOnPhone: true })),
        {
          label: 'Result',
          hideOnPhone: true,
          value: (run) => <StatusChip status={runStatus(run)} />,
        },
        { label: 'Score', align: 'right', value: (run) => formatScore(run.initial_score) },
        {
          label: 'Change',
          align: 'right',
          hideOnPhone: true,
          value: (run) => <Change value={changes.get(run.run_id) ?? null} />,
        },
        {
          label: 'Target',
          align: 'right',
          hideOnPhone: true,
          value: (run) => formatScore(run.target_score),
        },
        {
          label: 'Best found',
          align: 'right',
          hideOnPhone: true,
          value: (run) => formatScore(run.best_score),
        },
        ...after,
      ]}
    />
  )
}

export default RunsTable
