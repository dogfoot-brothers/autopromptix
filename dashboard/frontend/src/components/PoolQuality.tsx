import { useCallback, useState } from 'react'
import { Alert, Box, Button, Typography } from '@mui/material'
import { checkOutputs, getPoolQuality, PoolDetails } from '../services/api'
import { useAttempt, useLoad } from '../hooks'
import { ErrorAlert, Loading } from './ui'

interface Props {
  pool: PoolDetails
  /** Whether the user may ask the LLM, which costs tokens. */
  editable: boolean
}

/** What is wrong with the cases, found by fixed rules and on demand by the LLM. */
const PoolQuality: React.FC<Props> = ({ pool, editable }) => {
  const load = useCallback(() => getPoolQuality(pool.name), [pool.name])
  const { data: issues, error } = useLoad(load)
  const [answer, setAnswer] = useState<Awaited<ReturnType<typeof checkOutputs>> | null>(null)
  const [busy, setBusy] = useState(false)
  const { error: refusal, attempt } = useAttempt()

  const ask = async () => {
    setBusy(true)
    await attempt(async () => setAnswer(await checkOutputs(pool.name)))
    setBusy(false)
  }

  if (error) return <ErrorAlert message={error} />
  if (!issues) return <Loading />
  const all = [...issues, ...(answer?.issues ?? [])]
  return (
    <Box sx={{ display: 'grid', gap: 1.5 }}>
      <Typography variant="body2" color="text.secondary">
        Fixed rules look for repeated and contradictory cases, missing outputs and one-sided
        choices. They cannot tell whether an expected output is right.
      </Typography>
      {all.length === 0 && <Alert severity="success">Nothing stands out.</Alert>}
      {all.map((issue, index) => (
        // The LLM can have several doubts about one case.
        <Alert key={index} severity={issue.severity}>
          {issue.message}
        </Alert>
      ))}
      {answer && <Alert severity={answer.is_mock ? 'warning' : 'info'}>{answer.message}</Alert>}
      <ErrorAlert message={refusal} />
      {editable && (
        <Box>
          <Button variant="outlined" onClick={ask} disabled={busy}>
            {busy ? 'Please wait' : 'Ask the LLM about the expected outputs'}
          </Button>
        </Box>
      )}
    </Box>
  )
}

export default PoolQuality
