import { useEffect, useRef, useState } from 'react'
import { io, Socket } from 'socket.io-client'
import {
  Accordion,
  AccordionDetails,
  AccordionSummary,
  Alert,
  Box,
  Button,
  Card,
  CardContent,
  Chip,
  LinearProgress,
  TextField,
  Typography,
} from '@mui/material'
import ExpandMoreIcon from '@mui/icons-material/ExpandMore'
import {
  getExamples,
  OptimizationExample,
  OptimizationRequest,
  OptimizationResult,
  Trial,
} from '../services/api'
import { formatScore } from '../format'
import { PromptText } from './RunReportView'

interface Update {
  type: string
  data: { message: string; trial?: Trial } & Partial<OptimizationResult>
}

const lines = (text: string) =>
  text
    .split('\n')
    .map((line) => line.trim())
    .filter(Boolean)

const EMPTY = { request: '', expected: '', product: '', excluded: '', requirements: '' }

const toForm = (data: OptimizationRequest): typeof EMPTY => ({
  request: data.user_input,
  expected: data.expected_output,
  product: data.product_name,
  excluded: data.exclude_keywords.join('\n'),
  requirements: data.custom_mutators.join('\n'),
})

const Optimize: React.FC = () => {
  const [form, setForm] = useState(EMPTY)
  const [examples, setExamples] = useState<OptimizationExample[]>([])
  const [running, setRunning] = useState(false)
  const [message, setMessage] = useState('')
  const [trials, setTrials] = useState<Trial[]>([])
  const [result, setResult] = useState<OptimizationResult | null>(null)
  const [error, setError] = useState<string | null>(null)
  const socketRef = useRef<Socket | null>(null)

  useEffect(() => {
    // The examples are a convenience; the form works without them.
    getExamples().then(setExamples, () => undefined)
    return () => {
      socketRef.current?.disconnect()
    }
  }, [])

  const finish = () => {
    socketRef.current?.disconnect()
    socketRef.current = null
    setRunning(false)
  }

  const start = () => {
    setRunning(true)
    setMessage('Connecting...')
    setTrials([])
    setResult(null)
    setError(null)

    const socket = io({ reconnection: false })
    socketRef.current = socket
    socket.on('connect', () => {
      const request: OptimizationRequest = {
        user_input: form.request,
        expected_output: form.expected,
        product_name: form.product,
        exclude_keywords: lines(form.excluded),
        custom_mutators: lines(form.requirements),
      }
      socket.emit('start_optimization', request)
    })
    socket.on('optimization_update', (update: Update) => {
      setMessage(update.data.message)
      const { trial } = update.data
      if (update.type === 'evaluation_result' && trial) setTrials((all) => [...all, trial])
      if (update.type === 'final_results') setResult(update.data as OptimizationResult)
    })
    socket.on('optimization_complete', finish)
    socket.on('optimization_stopped', () => {
      setMessage('Stopped')
      finish()
    })
    socket.on('optimization_error', (data: { error: string }) => {
      setError(data.error)
      finish()
    })
    socket.on('connect_error', () => {
      setError('The AutoPromptix server cannot be reached.')
      finish()
    })
    socket.on('disconnect', (reason) => {
      if (reason === 'io client disconnect') return
      setError('The connection was lost before the optimization finished.')
      finish()
    })
  }

  const field = (name: keyof typeof EMPTY) => ({
    value: form[name],
    onChange: (event: React.ChangeEvent<HTMLInputElement>) =>
      setForm({ ...form, [name]: event.target.value }),
    fullWidth: true,
    disabled: running,
  })

  return (
    <Box>
      <Typography variant="h4" component="h1" sx={{ fontWeight: 600, mb: 1 }}>
        Optimize a prompt
      </Typography>
      <Typography color="text.secondary" sx={{ mb: 3 }}>
        Describe a task. AutoPromptix tries several prompts for it and scores their output.
      </Typography>

      <Card sx={{ mb: 3 }}>
        <CardContent
          component="form"
          onSubmit={(event: React.FormEvent) => {
            event.preventDefault()
            start()
          }}
          sx={{ p: 3, display: 'flex', flexDirection: 'column', gap: 2 }}
        >
          {examples.length > 0 && (
            <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center' }}>
              <Typography variant="body2" color="text.secondary">
                Examples:
              </Typography>
              {examples.map((example) => (
                <Chip
                  key={example.title}
                  label={example.title}
                  onClick={() => setForm(toForm(example.data))}
                  disabled={running}
                />
              ))}
            </Box>
          )}
          <TextField label="Request" required multiline minRows={2} {...field('request')} />
          <TextField
            label="What a good result looks like"
            multiline
            minRows={2}
            {...field('expected')}
          />
          <TextField label="Product or service name to mention" {...field('product')} />
          <TextField
            label="Requirements"
            helperText="One per line"
            multiline
            minRows={2}
            {...field('requirements')}
          />
          <TextField
            label="Words to avoid"
            helperText="One per line"
            multiline
            minRows={2}
            {...field('excluded')}
          />
          <Box>
            {running ? (
              <Button
                variant="outlined"
                color="error"
                onClick={() => {
                  setMessage('Stopping after the current step...')
                  socketRef.current?.emit('stop_optimization')
                }}
              >
                Stop
              </Button>
            ) : (
              <Button type="submit" variant="contained" disabled={!form.request.trim()}>
                Optimize
              </Button>
            )}
          </Box>
        </CardContent>
      </Card>

      {error && (
        <Alert severity="error" sx={{ mb: 3 }}>
          {error}
        </Alert>
      )}
      {message && (
        <Box sx={{ mb: 3 }} role="status">
          <Typography variant="body2" gutterBottom>
            {message}
          </Typography>
          {running && <LinearProgress />}
        </Box>
      )}

      {result && (
        <Card sx={{ mb: 3 }}>
          <CardContent sx={{ p: 3, display: 'flex', flexDirection: 'column', gap: 2 }}>
            <Typography variant="h6" component="h2">
              Best prompt: {result.best_variant}, score {formatScore(result.best_score)}
            </Typography>
            {result.is_mock && (
              <Alert severity="warning">
                No API key is set, so a mock model answered. It ignores the prompt: these scores
                do not show which prompt is better.
              </Alert>
            )}
            <PromptText>{result.best_prompt}</PromptText>
            <Typography variant="subtitle2">Its output</Typography>
            <PromptText>{result.best_output}</PromptText>
          </CardContent>
        </Card>
      )}

      {trials.length > 0 && (
        <Box>
          <Typography variant="h6" component="h2" gutterBottom>
            Variations tried
          </Typography>
          {trials.map((trial) => (
            <Accordion key={trial.name}>
              <AccordionSummary expandIcon={<ExpandMoreIcon />}>
                <Typography sx={{ flexGrow: 1 }}>{trial.name}</Typography>
                <Typography sx={{ mr: 2 }}>{formatScore(trial.score)}</Typography>
              </AccordionSummary>
              <AccordionDetails sx={{ display: 'flex', flexDirection: 'column', gap: 1.5 }}>
                <Typography variant="body2">
                  {Object.entries(trial.breakdown)
                    .map(([name, score]) => `${name.replace(/_/g, ' ')} ${formatScore(score)}`)
                    .join(', ')}
                </Typography>
                {trial.reasoning && <Typography variant="body2">{trial.reasoning}</Typography>}
                <PromptText>{trial.prompt}</PromptText>
                <Typography variant="subtitle2">Output</Typography>
                <PromptText>{trial.output}</PromptText>
              </AccordionDetails>
            </Accordion>
          ))}
        </Box>
      )}
    </Box>
  )
}

export default Optimize
