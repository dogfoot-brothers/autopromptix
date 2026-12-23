/** How a function or a run is doing compared with its target. */
import { FunctionInfo, RunSummary } from './services/api'

export type Status = 'passed' | 'below' | 'stopped' | 'untested'

type Outcome = Pick<RunSummary, 'initial_score' | 'target_score' | 'incomplete'>

/**
 * The rule of the server: the score of the unchanged function has to reach the target. A run that a
 * budget stopped before it was measured says nothing about that.
 */
export const runStatus = (run: Outcome): Status => {
  if (run.incomplete) return 'stopped'
  return run.initial_score >= run.target_score ? 'passed' : 'below'
}

export const functionStatus = ({ stats }: FunctionInfo): Status =>
  stats.latest_run ? runStatus(stats.latest_run) : 'untested'

/** How far the last run stayed below the target; 0 if it reached it. */
export const gap = ({ stats: { latest_run: run } }: FunctionInfo) =>
  run ? Math.max(0, run.target_score - run.initial_score) : 0
