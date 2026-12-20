import { useCallback, useEffect, useState } from 'react'
import { useParams } from 'react-router-dom'
import {
  Alert,
  Box,
  Button,
  Card,
  CardContent,
  CircularProgress,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Typography,
} from '@mui/material'
import RunIcon from '@mui/icons-material/PlayArrow'
import ImproveIcon from '@mui/icons-material/AutoFixHigh'
import {
  errorMessage,
  FunctionDetails,
  getFunction,
  getRun,
  RunReport,
  runTest,
} from '../services/api'
import { formatScore, formatTime } from '../format'
import RunReportView, { PromptText } from './RunReportView'
import ScoreChart from './ScoreChart'

const Section: React.FC<{ title: string; children: React.ReactNode }> = ({ title, children }) => (
  <Card sx={{ mb: 3 }}>
    <CardContent sx={{ p: 3 }}>
      <Typography variant="h6" component="h2" gutterBottom>
        {title}
      </Typography>
      {children}
    </CardContent>
  </Card>
)

const FunctionDetail: React.FC = () => {
  const { id = '' } = useParams()
  const [details, setDetails] = useState<FunctionDetails | null>(null)
  const [report, setReport] = useState<RunReport | null>(null)
  const [running, setRunning] = useState<'test' | 'improve' | null>(null)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(async () => {
    try {
      setDetails(await getFunction(id))
    } catch (err) {
      setError(errorMessage(err))
    }
  }, [id])

  useEffect(() => {
    load()
  }, [load])

  const run = async (improve: boolean) => {
    setRunning(improve ? 'improve' : 'test')
    setError(null)
    setReport(null)
    try {
      setReport(await runTest(id, improve))
      await load()
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setRunning(null)
    }
  }

  const openRun = async (runId: string) => {
    setError(null)
    try {
      setReport(await getRun(runId))
      window.scrollTo({ top: 0 })
    } catch (err) {
      setError(errorMessage(err))
    }
  }

  if (!details) {
    return error ? <Alert severity="error">{error}</Alert> : <CircularProgress />
  }

  return (
    <Box>
      <Typography variant="h4" component="h1" sx={{ fontWeight: 600, overflowWrap: 'anywhere' }}>
        {details.name}
      </Typography>
      <Typography color="text.secondary" sx={{ mb: 2 }}>
        {details.module}
      </Typography>
      {details.metadata.description && (
        <Typography sx={{ mb: 2 }}>{details.metadata.description}</Typography>
      )}

      {details.registered ? (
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
      ) : (
        <Alert severity="info" sx={{ mb: 3 }}>
          This function is known from earlier activity but is not loaded, so it cannot be tested
          here. Start the server with <code>autopromptix serve --load your_module.py</code>.
        </Alert>
      )}
      {error && (
        <Alert severity="error" sx={{ mb: 3 }}>
          {error}
        </Alert>
      )}

      {report && (
        <Section title="Test run">
          <RunReportView report={report} />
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
            <ScoreChart runs={details.runs} />
            <TableContainer sx={{ mt: 2 }}>
              <Table size="small" aria-label="Test runs">
                <TableHead>
                  <TableRow>
                    <TableCell>Time</TableCell>
                    <TableCell align="right">Score</TableCell>
                    <TableCell align="right">Target</TableCell>
                    <TableCell align="right">Best found</TableCell>
                    <TableCell align="right">Cases</TableCell>
                    <TableCell />
                  </TableRow>
                </TableHead>
                <TableBody>
                  {details.runs.map((item) => (
                    <TableRow key={item.run_id}>
                      <TableCell>{formatTime(item.timestamp)}</TableCell>
                      <TableCell align="right">{formatScore(item.initial_score)}</TableCell>
                      <TableCell align="right">{formatScore(item.target_score)}</TableCell>
                      <TableCell align="right">{formatScore(item.best_score)}</TableCell>
                      <TableCell align="right">{item.case_count}</TableCell>
                      <TableCell align="right">
                        <Button
                          size="small"
                          onClick={() => openRun(item.run_id)}
                          aria-label={`Open the run of ${formatTime(item.timestamp)}`}
                        >
                          Open
                        </Button>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </TableContainer>
          </>
        )}
      </Section>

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
