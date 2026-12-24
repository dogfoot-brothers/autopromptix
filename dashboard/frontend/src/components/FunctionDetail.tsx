import { useCallback, useEffect, useState } from 'react'
import { useLocation, useParams, useSearchParams } from 'react-router-dom'
import {
  Accordion,
  AccordionDetails,
  AccordionSummary,
  Alert,
  Box,
  Button,
  LinearProgress,
  Link,
  Typography,
} from '@mui/material'
import RunIcon from '@mui/icons-material/PlayArrow'
import ImproveIcon from '@mui/icons-material/AutoFixHigh'
import BackIcon from '@mui/icons-material/ArrowBack'
import ExpandMoreIcon from '@mui/icons-material/ExpandMore'
import { Link as RouterLink } from 'react-router-dom'
import {
  FunctionDetails,
  getFunction,
  getInsights,
  getRun,
  runReportUrl,
  RunReport,
  runTest,
} from '../services/api'
import { formatScore, formatTime } from '../format'
import { useAttempt, useLoad } from '../hooks'
import { useSession } from '../session'
import { functionStatus } from '../status'
import CompareVersions from './CompareVersions'
import CopyButton from './CopyButton'
import FailurePatterns from './FailurePatterns'
import InsightList from './InsightList'
import PromptHistory from './PromptHistory'
import PromptRefactoring from './PromptRefactoring'
import RunAnalysis from './RunAnalysis'
import RunComments from './RunComments'
import RunReportView from './RunReportView'
import RunsTable from './RunsTable'
import ScoreBar from './ScoreBar'
import ScoreChart from './ScoreChart'
import { useShowMore } from './ShowMore'
import StatusChip from './StatusChip'
import Time from './Time'
import { ErrorAlert, Loading, PageHeader, PromptText, Section } from './ui'

const scrollTo = (section: string) => document.getElementById(section)?.scrollIntoView?.()

/** The state in one line, and the way to each part of the page. */
const Summary: React.FC<{ details: FunctionDetails }> = ({ details }) => {
  const run = details.stats.latest_run
  const sections = [
    run && ['results', 'Results'],
    ['history', 'Score over time'],
    details.current_prompt && ['prompt', 'Current prompt'],
    ['prompts', 'Prompt history'],
  ].filter(Boolean) as [string, string][]

  return (
    <Box sx={{ mb: 3, display: 'flex', flexWrap: 'wrap', gap: 1.5, alignItems: 'center' }}>
      <StatusChip status={functionStatus(details)} />
      {run && <ScoreBar score={run.initial_score} target={run.target_score} />}
      {run && (
        <Typography variant="body2" color="text.secondary">
          Last test <Time value={run.timestamp} />
        </Typography>
      )}
      <Box
        component="nav"
        aria-label="On this page"
        sx={{ display: 'flex', flexWrap: 'wrap', columnGap: 2, rowGap: 0.5, ml: { md: 'auto' } }}
      >
        {sections.map(([id, title]) => (
          <Link
            key={id}
            href={`#${id}`}
            variant="body2"
            onClick={(event) => {
              event.preventDefault()
              scrollTo(id)
            }}
          >
            {title}
          </Link>
        ))}
      </Box>
    </Box>
  )
}

const FunctionPage: React.FC<{ id: string }> = ({ id }) => {
  const { hash } = useLocation()
  const [params, setParams] = useSearchParams()
  const load = useCallback(() => getFunction(id), [id])
  const { data: details, error: loadError, reload } = useLoad(load)
  const loadInsights = useCallback(() => getInsights(id), [id])
  const { data: insights, reload: reloadInsights } = useLoad(loadInsights)
  const { error, attempt } = useAttempt()
  const { can } = useSession()
  const [report, setReport] = useState<RunReport | null>(null)
  const [running, setRunning] = useState<'test' | 'improve' | null>(null)
  const [jumps, setJumps] = useState(0)
  const { shown: runs, button: moreRuns } = useShowMore(details?.runs ?? [], 5, 'runs')

  const latest = details?.runs[0]?.run_id
  // The address can name a run, so that it can be shared.
  const wanted = params.get('run') ?? latest
  const shown = report?.run_id === wanted ? report : null

  useEffect(() => {
    if (!wanted || report?.run_id === wanted) return
    let outdated = false
    attempt(async () => {
      const loaded = await getRun(wanted)
      if (!outdated) setReport(loaded)
    })
    return () => {
      outdated = true
    }
  }, [wanted, report, attempt])

  // The browser looked for the section before it was there.
  const ready = shown !== null
  useEffect(() => {
    if (ready && hash) scrollTo(hash.slice(1))
  }, [ready, hash])

  // After the page has changed, as that moves the results.
  useEffect(() => {
    if (jumps) scrollTo('results')
  }, [jumps])

  const show = async (next: RunReport) => {
    setReport(next)
    setParams({ run: next.run_id }, { replace: true })
    await Promise.all([reload(), reloadInsights()])
    setJumps((count) => count + 1)
  }
  // Count new prompt versions, so that the other sections load them.
  const [adopted, setAdopted] = useState(0)
  const [saved, setSaved] = useState(0)

  const run = async (improve: boolean) => {
    setRunning(improve ? 'improve' : 'test')
    await attempt(async () => {
      await show(await runTest(id, improve))
    })
    setRunning(null)
  }

  const openRun = (runId: string) => {
    setParams({ run: runId })
    setJumps((count) => count + 1)
  }

  if (!details) {
    return loadError ? <ErrorAlert message={loadError} onRetry={reload} /> : <Loading />
  }

  const shownRun = details.runs.find((item) => item.run_id === wanted)

  const completeRuns = details.runs.filter((run) => !run.incomplete)

  return (
    <Box>
      <Button
        component={RouterLink}
        to="/functions"
        size="small"
        startIcon={<BackIcon />}
        sx={{ mb: 1, ml: -0.5 }}
      >
        All functions
      </Button>
      <PageHeader
        title={details.name}
        subtitle={[details.module, details.metadata.description].filter(Boolean).join(': ')}
        action={
          details.registered &&
          can('member') && (
            <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
              <Button
                variant="contained"
                startIcon={<RunIcon />}
                onClick={() => run(false)}
                disabled={running !== null}
              >
                {running === 'test' ? 'Testing...' : 'Run test'}
              </Button>
              <Button
                variant="outlined"
                startIcon={<ImproveIcon />}
                onClick={() => run(true)}
                disabled={running !== null}
              >
                {running === 'improve' ? 'Improving...' : 'Test and improve'}
              </Button>
            </Box>
          )
        }
      />
      {running && (
        <Box role="status" sx={{ mb: 3 }}>
          <Typography variant="body2" gutterBottom>
            {running === 'test'
              ? 'Running every test case. This can take a while with a real model.'
              : 'Running every test case and trying other prompts. This can take minutes.'}
          </Typography>
          <LinearProgress aria-label="Test progress" />
        </Box>
      )}
      <Summary details={details} />
      {!details.registered && (
        <Alert severity="info" sx={{ mb: 3 }}>
          This function is known from earlier activity but is not loaded, so it cannot be tested
          here. Start the server with <code>autopromptix serve --load your_module.py</code>.
        </Alert>
      )}
      <ErrorAlert message={error ?? loadError} />

      {insights && insights.length > 0 && (
        <Section title="What stands out">
          <InsightList insights={insights} />
        </Section>
      )}

      {wanted && (
        <Section
          id="results"
          title="Test run"
          action={
            <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 1 }}>
              {shownRun && (
                <Typography variant="body2" color="text.secondary">
                  {formatTime(shownRun.timestamp)}
                  {wanted === latest && ' (latest)'}
                </Typography>
              )}
              {wanted !== latest && latest && (
                <Button size="small" onClick={() => openRun(latest)}>
                  Show the latest
                </Button>
              )}
              <Button href={runReportUrl(wanted)} size="small">
                Download report
              </Button>
            </Box>
          }
        >
          {shown ? (
            <>
              <RunReportView report={shown} currentPrompt={details.current_prompt} />
              <RunAnalysis key={`analysis ${shown.run_id}`} report={shown} />
              <RunComments key={shown.run_id} runId={shown.run_id} />
            </>
          ) : (
            !error && <Loading />
          )}
        </Section>
      )}

      <Section id="history" title="Score over time">
        {details.runs.length === 0 ? (
          <Typography color="text.secondary">
            No test runs yet.{' '}
            {details.registered && can('member') && 'Choose "Run test" to get the first score.'}
          </Typography>
        ) : (
          <>
            {completeRuns.length > 0 && (
              <Box sx={{ mb: 2 }}>
                <ScoreChart runs={completeRuns} />
              </Box>
            )}
            <RunsTable
              label="Test runs"
              runs={runs}
              all={details.runs}
              after={[
                {
                  label: 'Cases',
                  align: 'right',
                  hideOnPhone: true,
                  value: (item) => item.case_count,
                },
                {
                  label: '',
                  align: 'right',
                  value: (item) => (
                    <Button
                      size="small"
                      onClick={() => openRun(item.run_id)}
                      disabled={item.run_id === shown?.run_id}
                      aria-label={`Open the run of ${formatTime(item.timestamp)}`}
                    >
                      {item.run_id === shown?.run_id ? 'Shown' : 'Open'}
                    </Button>
                  ),
                },
              ]}
            />
            {moreRuns}
          </>
        )}
      </Section>

      {details.current_prompt && (
        <Section
          id="prompt"
          title="Current prompt"
          action={<CopyButton text={details.current_prompt} />}
        >
          <PromptText>{details.current_prompt}</PromptText>
        </Section>
      )}

      <Box id="prompts" sx={{ scrollMarginTop: 72 }}>
        <PromptHistory
          key={`${latest} ${adopted}`}
          functionId={id}
          currentPrompt={details.current_prompt}
          runnable={details.registered}
          onTested={show}
          onSaved={() => setSaved((count) => count + 1)}
        />
      </Box>
      {details.registered && (
        <>
          <PromptRefactoring functionId={id} onAdopted={() => setAdopted((count) => count + 1)} />
          <CompareVersions key={`compare ${latest} ${adopted} ${saved}`} functionId={id} />
        </>
      )}
      <FailurePatterns key={`failures ${latest}`} functionId={id} />

      {details.improvements.length > 0 && (
        <Accordion>
          <AccordionSummary expandIcon={<ExpandMoreIcon />}>
            <Typography component="h2" variant="h6">
              Prompt improvements ({details.improvements.length})
            </Typography>
          </AccordionSummary>
          <AccordionDetails>
            {details.improvements.map((item) => (
              <Box key={item.id} sx={{ mb: 2 }}>
                <Typography variant="body2" gutterBottom>
                  {formatTime(item.timestamp)}: {item.improvement_reason}{' '}
                  {item.baseline_score === null
                    ? '(not measured)'
                    : `(${formatScore(item.baseline_score)} to ${formatScore(item.performance_score)})`}
                </Typography>
                <PromptText>{item.improved_prompt}</PromptText>
              </Box>
            ))}
          </AccordionDetails>
        </Accordion>
      )}
    </Box>
  )
}

const FunctionDetail: React.FC = () => {
  const { id = '' } = useParams()
  return <FunctionPage key={id} id={id} />
}

export default FunctionDetail
