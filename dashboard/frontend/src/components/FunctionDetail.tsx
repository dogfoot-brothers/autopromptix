import { useCallback, useState } from 'react'
import { useParams } from 'react-router-dom'
import { Alert, Box, Button, Typography } from '@mui/material'
import RunIcon from '@mui/icons-material/PlayArrow'
import ImproveIcon from '@mui/icons-material/AutoFixHigh'
import { getFunction, getRun, runReportUrl, RunReport, runTest } from '../services/api'
import { formatScore, formatTime } from '../format'
import { useAttempt, useLoad } from '../hooks'
import { useSession } from '../session'
import FailurePatterns from './FailurePatterns'
import PromptComparison from './PromptComparison'
import PromptHistory from './PromptHistory'
import PromptRefactoring from './PromptRefactoring'
import RunAnalysis from './RunAnalysis'
import RunComments from './RunComments'
import RunReportView from './RunReportView'
import RunsTable from './RunsTable'
import ScoreChart from './ScoreChart'
import { ErrorAlert, Loading, PageHeader, PromptText, Section } from './ui'

const FunctionDetail: React.FC = () => {
  const { id = '' } = useParams()
  const load = useCallback(() => getFunction(id), [id])
  const { data: details, error: loadError, reload } = useLoad(load)
  const { error, attempt } = useAttempt()
  const { can } = useSession()
  const [report, setReport] = useState<RunReport | null>(null)
  const [running, setRunning] = useState<'test' | 'improve' | null>(null)
  // Count new prompt versions, so that the other sections load them.
  const [adopted, setAdopted] = useState(0)
  const [saved, setSaved] = useState(0)

  const run = async (improve: boolean) => {
    setRunning(improve ? 'improve' : 'test')
    setReport(null)
    await attempt(async () => {
      setReport(await runTest(id, improve))
      await reload()
    })
    setRunning(null)
  }

  const openRun = (runId: string) =>
    attempt(async () => {
      setReport(await getRun(runId))
      window.scrollTo({ top: 0 })
    })

  const showTested = async (tested: RunReport) => {
    setReport(tested)
    window.scrollTo({ top: 0 })
    await reload()
  }

  if (!details) return loadError ? <ErrorAlert message={loadError} /> : <Loading />

  return (
    <Box>
      <PageHeader title={details.name} subtitle={details.module} />
      {details.metadata.description && (
        <Typography sx={{ mb: 2 }}>{details.metadata.description}</Typography>
      )}

      {details.registered && can('member') && (
        <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mb: 3 }}>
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
      )}
      {!details.registered && (
        <Alert severity="info" sx={{ mb: 3 }}>
          This function is known from earlier activity but is not loaded, so it cannot be tested
          here. Start the server with <code>autopromptix serve --load your_module.py</code>.
        </Alert>
      )}
      <ErrorAlert message={error ?? loadError} />

      {report && (
        <Section title="Test run">
          <RunReportView report={report} />
          <RunAnalysis key={report.run_id} report={report} />
          <Button href={runReportUrl(report.run_id)} size="small" sx={{ mt: 2 }}>
            Download report
          </Button>
          <RunComments runId={report.run_id} />
        </Section>
      )}

      {details.current_prompt && (
        <Section title="Current prompt">
          <PromptText>{details.current_prompt}</PromptText>
        </Section>
      )}

      <Section title="Score over time">
        {details.runs.length === 0 ? (
          <Typography color="text.secondary">No test runs yet.</Typography>
        ) : (
          <>
            <Box sx={{ mb: 2 }}>
              <ScoreChart runs={details.runs} />
            </Box>
            <RunsTable
              label="Test runs"
              runs={details.runs}
              after={[
                { label: 'Cases', align: 'right', value: (item) => item.case_count },
                {
                  label: '',
                  align: 'right',
                  value: (item) => (
                    <Button
                      size="small"
                      onClick={() => openRun(item.run_id)}
                      aria-label={`Open the run of ${formatTime(item.timestamp)}`}
                    >
                      Open
                    </Button>
                  ),
                },
              ]}
            />
          </>
        )}
      </Section>

      <PromptHistory
        key={`${details.runs[0]?.run_id} ${adopted}`}
        functionId={id}
        runnable={details.registered}
        onTested={showTested}
        onSaved={() => setSaved((count) => count + 1)}
      />
      {details.registered && (
        <>
          <PromptRefactoring functionId={id} onAdopted={() => setAdopted((count) => count + 1)} />
          <PromptComparison
            key={`compare ${details.runs[0]?.run_id} ${adopted} ${saved}`}
            functionId={id}
          />
        </>
      )}
      <FailurePatterns key={`failures ${details.runs[0]?.run_id}`} functionId={id} />

      {details.improvements.length > 0 && (
        <Section title="Prompt improvements">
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
        </Section>
      )}
    </Box>
  )
}

export default FunctionDetail
