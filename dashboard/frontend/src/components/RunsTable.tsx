import { RunSummary } from '../services/api'
import { formatScore, formatTime } from '../format'
import { Column, DataTable } from './ui'

const TIME: Column<RunSummary> = { label: 'Time', value: (run) => formatTime(run.timestamp) }
const score = (run: RunSummary) =>
  `${formatScore(run.initial_score)}${run.incomplete ? ' (stopped early)' : ''}`
const SCORES: Column<RunSummary>[] = [
  { label: 'Score', align: 'right', value: score },
  { label: 'Target', align: 'right', value: (run) => formatScore(run.target_score) },
  { label: 'Best found', align: 'right', value: (run) => formatScore(run.best_score) },
]

interface Props {
  label: string
  runs: RunSummary[]
  /** Columns before and after the time and the scores. */
  before?: Column<RunSummary>[]
  after?: Column<RunSummary>[]
}

const RunsTable: React.FC<Props> = ({ label, runs, before = [], after = [] }) => (
  <DataTable
    label={label}
    rows={runs}
    rowKey={(run) => run.run_id}
    columns={[...before, TIME, ...SCORES, ...after]}
  />
)

export default RunsTable
