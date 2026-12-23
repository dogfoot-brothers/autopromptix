import { useCallback, useState } from 'react'
import { Alert, Box, Button, Typography } from '@mui/material'
import { Diagnosis, explainRun, getRunAnalysis, RunReport } from '../services/api'
import { formatScore, formatValue } from '../format'
import { useAttempt, useLoad } from '../hooks'
import { useSession } from '../session'
import { DataTable, ErrorAlert } from './ui'

const LEVELS = {
  high: { severity: 'success', text: 'can be trusted' },
  medium: { severity: 'info', text: 'can be trusted in part' },
  low: { severity: 'warning', text: 'can hardly be trusted' },
  none: { severity: 'warning', text: 'cannot be trusted' },
} as const

/** How far the score of a run can be trusted, and why its cases failed. */
const RunAnalysis: React.FC<{ report: RunReport }> = ({ report }) => {
  const runId = report.run_id
  const load = useCallback(() => getRunAnalysis(runId), [runId])
  const { data, error: loadError } = useLoad(load)
  const { error, attempt } = useAttempt()
  const { can } = useSession()
  const [explained, setExplained] = useState<{ diagnoses: Diagnosis[]; note: string | null }>()
  const [busy, setBusy] = useState(false)

  if (!data) return <ErrorAlert message={loadError} />

  const { quality } = data
  const diagnoses = explained?.diagnoses ?? data.diagnoses
  const inputOf = (name: string) =>
    report.results.find((result) => result.test_name === name)?.input ?? name
  const { severity, text } = LEVELS[quality.level]

  const explain = async () => {
    setBusy(true)
    await attempt(async () => setExplained(await explainRun(runId)))
    setBusy(false)
  }

  return (
    <Box sx={{ mt: 2, display: 'flex', flexDirection: 'column', gap: 2 }}>
      <Alert severity={severity}>
        This score {text} ({formatScore(quality.trust)} of 1).
        <Box component="ul" sx={{ m: 0, pl: 2.5 }}>
          {quality.reasons.map((reason) => (
            <li key={reason.kind}>{reason.message}</li>
          ))}
        </Box>
      </Alert>
      {diagnoses.length > 0 && (
        <Box>
          <Typography variant="subtitle2" gutterBottom>
            Why cases failed
          </Typography>
          <DataTable
            label="Why cases failed"
            rows={diagnoses}
            rowKey={(item) => item.test_name}
            columns={[
              {
                label: 'Input',
                longText: true,
                value: (item) => formatValue(inputOf(item.test_name)),
              },
              { label: 'Diagnosis', value: (item) => item.label },
              { label: 'What happened', longText: true, value: (item) => item.explanation },
              { label: 'What to do', longText: true, value: (item) => item.suggestion },
            ]}
          />
          {explained?.note && (
            <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>
              {explained.note}
            </Typography>
          )}
          <ErrorAlert message={error} />
          {can('member') && !explained && (
            <Button size="small" onClick={explain} disabled={busy} sx={{ mt: 1 }}>
              {busy ? 'Asking the LLM...' : 'Ask the LLM for the reasons'}
            </Button>
          )}
        </Box>
      )}
    </Box>
  )
}

export default RunAnalysis
