import { Alert, Box, Button, Grid, Link, List, ListItem, Typography } from '@mui/material'
import AllGoodIcon from '@mui/icons-material/CheckCircleOutline'
import { Link as RouterLink } from 'react-router-dom'
import {
  FunctionInfo,
  getFunctions,
  getInsights,
  getRecentRuns,
  getStats,
  Insight,
} from '../services/api'
import { formatPercent, functionPath } from '../format'
import { useLoad } from '../hooks'
import { functionStatus, gap } from '../status'
import GettingStarted from './GettingStarted'
import InsightList from './InsightList'
import RunsTable from './RunsTable'
import ScoreBar from './ScoreBar'
import { useShowMore } from './ShowMore'
import StatTile from './StatTile'
import StatusChip from './StatusChip'
import Time from './Time'
import { ErrorAlert, Loading, PageHeader, Section } from './ui'

const loadOverview = async () => {
  const [stats, runs, functions] = await Promise.all([getStats(), getRecentRuns(), getFunctions()])
  return { stats, runs, functions }
}

/** What to do about a function, by what is known about it. */
const nextStep = (func: FunctionInfo, insights: Insight[]) => {
  if (functionStatus(func) === 'untested') return { label: 'Run the first test', section: '' }
  if (insights.some((insight) => insight.kind === 'better_prompt')) {
    return { label: 'Take over the better prompt', section: '#results' }
  }
  return { label: 'Look at the results', section: '#results' }
}

const AttentionItem: React.FC<{ func: FunctionInfo; insights: Insight[] }> = ({
  func,
  insights,
}) => {
  const step = nextStep(func, insights)
  const run = func.stats.latest_run
  return (
    <ListItem
      disableGutters
      divider
      sx={{ display: 'flex', flexWrap: 'wrap', gap: 1.5, py: 1.5, '&:last-of-type': { border: 0 } }}
    >
      <Box sx={{ flex: '1 1 320px', minWidth: 0 }}>
        <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 1 }}>
          <Link
            component={RouterLink}
            to={functionPath(func.id)}
            sx={{ fontWeight: 600, overflowWrap: 'anywhere' }}
          >
            {func.name}
          </Link>
          <StatusChip status={functionStatus(func)} />
          {run && <ScoreBar score={run.initial_score} target={run.target_score} />}
        </Box>
        <InsightList insights={insights} />
      </Box>
      <Button
        component={RouterLink}
        to={functionPath(func.id) + step.section}
        variant="outlined"
        size="small"
        aria-label={`${step.label}: ${func.name}`}
      >
        {step.label}
      </Button>
    </ListItem>
  )
}

const Dashboard: React.FC = () => {
  const { data, error, reload } = useLoad(loadOverview)
  // They take longer, and the page is useful without them.
  const { data: insights, error: insightsError } = useLoad(getInsights)

  // A function that is no longer loaded cannot be worked on here.
  const functions = (data?.functions ?? []).filter((func) => func.registered)
  const about = (func: FunctionInfo) =>
    (insights ?? []).filter((insight) => insight.function_id === func.id)
  const urgent = (func: FunctionInfo) =>
    functionStatus(func) !== 'passed' || about(func).some(({ severity }) => severity === 'warning')
  const attention = functions
    .filter(urgent)
    .sort((a, b) => gap(b) - gap(a) || a.name.localeCompare(b.name))
  const { shown, button } = useShowMore(attention, 5, 'functions')
  const recent = useShowMore(data?.runs ?? [], 8, 'runs')

  if (!data) return error ? <ErrorAlert message={error} onRetry={reload} /> : <Loading />

  const { stats, runs } = data
  const tested = functions.filter((func) => functionStatus(func) !== 'untested')
  const passed = tested.filter((func) => functionStatus(func) === 'passed')
  const tips = (insights ?? []).filter((insight) => !insight.function_id)

  return (
    <Box>
      <PageHeader title="Dashboard" subtitle="How your functions are doing, and what to do next" />
      <ErrorAlert message={error} onRetry={reload} />

      {runs.length === 0 ? (
        <GettingStarted hasFunctions={functions.length > 0} />
      ) : (
        <>
          <Grid container spacing={2} sx={{ mb: 3 }}>
            {[
              {
                label: 'Functions on target',
                value: `${passed.length} of ${functions.length}`,
                note: 'In their last test',
              },
              {
                label: 'Results that passed',
                value: stats.total_results
                  ? formatPercent(stats.passed_results / stats.total_results)
                  : '-',
                note: `${stats.passed_results} of ${stats.total_results}, all prompts tried`,
              },
              { label: 'Test runs', value: stats.total_runs, note: 'Since the beginning' },
              {
                label: 'Test cases in pools',
                value: stats.total_test_cases,
                note: `In ${stats.total_test_pools} pools`,
              },
            ].map((tile) => (
              <Grid item xs={6} md={3} key={tile.label}>
                <StatTile {...tile} />
              </Grid>
            ))}
          </Grid>

          <Section title="Needs attention">
            <ErrorAlert message={insightsError && `Insights are missing: ${insightsError}`} />
            {attention.length === 0 ? (
              <Box sx={{ display: 'flex', gap: 1 }}>
                <AllGoodIcon sx={{ color: 'success.main' }} />
                <Typography>
                  {functions.length
                    ? 'Every loaded function reached its target in its last test.'
                    : 'No function is loaded. Start the server with --load to test some.'}
                </Typography>
              </Box>
            ) : (
              <List disablePadding>
                {shown.map((func) => (
                  <AttentionItem key={func.id} func={func} insights={about(func)} />
                ))}
              </List>
            )}
            {button}
          </Section>

          <Section title="Recent test runs">
            <RunsTable
              label="Recent test runs"
              runs={recent.shown}
              all={runs}
              before={[
                {
                  label: 'Function',
                  value: (run) => (
                    <>
                      <Link
                        component={RouterLink}
                        to={`${functionPath(run.function_id)}?run=${run.run_id}`}
                        sx={{ overflowWrap: 'anywhere' }}
                      >
                        {run.function_id}
                      </Link>
                      <Typography
                        variant="caption"
                        component="div"
                        color="text.secondary"
                        sx={{ display: { sm: 'none' } }}
                      >
                        <Time value={run.timestamp} />
                      </Typography>
                    </>
                  ),
                },
              ]}
            />
            {recent.button}
          </Section>

          {tips.length > 0 && (
            <Section title="What tends to help">
              <InsightList insights={tips} />
            </Section>
          )}
        </>
      )}

      {stats.is_mock && (
        <Alert severity="info">
          No LLM API key is set. A mock model stands in, and prompts are improved with built-in
          rules only. Set OPENAI_API_KEY, ANTHROPIC_API_KEY or GEMINI_API_KEY and restart the server.
        </Alert>
      )}
    </Box>
  )
}

export default Dashboard
