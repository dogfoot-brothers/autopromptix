import { useCallback, useState } from 'react'
import { Alert, Box, Button, Typography } from '@mui/material'
import { getRefactoring, RefactoringResult, testRefactoring } from '../services/api'
import { formatScore } from '../format'
import { useAttempt, useLoad } from '../hooks'
import { useSession } from '../session'
import { ErrorAlert, PromptText, Section } from './ui'

interface Props {
  functionId: string
  onAdopted: () => Promise<void>
}

/** What could be tidied up in the prompt of the code. Only what does no harm is adopted. */
const PromptRefactoring: React.FC<Props> = ({ functionId, onAdopted }) => {
  const load = useCallback(() => getRefactoring(functionId), [functionId])
  const { data, error: loadError } = useLoad(load)
  const { error, attempt } = useAttempt()
  const { can } = useSession()
  const [result, setResult] = useState<RefactoringResult | null>(null)
  const [busy, setBusy] = useState(false)

  if (!data) return <ErrorAlert message={loadError} />
  if (data.prompt === null) return null

  const test = async () => {
    setBusy(true)
    await attempt(async () => {
      const tested = await testRefactoring(functionId)
      setResult(tested)
      if (tested.changed) await onAdopted()
    })
    setBusy(false)
  }

  return (
    <Section title="Tidy up the prompt">
      <ErrorAlert message={error} />
      {data.suggestions.length === 0 && (
        <Typography color="text.secondary">
          No repetition, contradiction, unused placeholder or excess length was found.
        </Typography>
      )}
      {data.suggestions.map((suggestion) => (
        <Box key={suggestion.kind} sx={{ mb: 2 }}>
          <Typography>{suggestion.message}</Typography>
          <Box component="ul" sx={{ m: 0, pl: 3, color: 'text.secondary' }}>
            {suggestion.details.map((detail) => (
              <li key={detail}>{detail}</li>
            ))}
          </Box>
        </Box>
      ))}
      {data.suggestions.length > 0 && can('member') && (
        <>
          <Button variant="outlined" onClick={test} disabled={busy}>
            {busy ? 'Measuring...' : 'Measure the suggestions'}
          </Button>
          <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>
            Runs all test cases with each new prompt. One is saved in the history if it scores at
            least as well. Your code stays as it is.
          </Typography>
        </>
      )}
      {result && (
        <Box sx={{ mt: 2, display: 'flex', flexDirection: 'column', gap: 1 }}>
          <Alert severity={result.changed ? 'success' : 'info'}>
            {result.changed
              ? `Saved as version ${result.saved_version}: ${result.words_after} instead of ${result.words_before} words, score ${formatScore(result.score)} after ${formatScore(result.original_score)}.`
              : 'The prompt stays as it is.'}
          </Alert>
          {result.steps.map((step) => (
            <Typography key={step.kind} variant="body2">
              {step.adopted ? 'Adopted' : 'Not adopted'}: {step.message} Score{' '}
              {formatScore(step.score)}, before {formatScore(step.score_before)}.
            </Typography>
          ))}
          {result.notes.map((note) => (
            <Typography key={note} variant="body2" color="text.secondary">
              {note}
            </Typography>
          ))}
          {result.changed && <PromptText>{result.prompt}</PromptText>}
        </Box>
      )}
    </Section>
  )
}

export default PromptRefactoring
