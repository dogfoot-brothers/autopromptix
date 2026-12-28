import { useCallback, useState } from 'react'
import {
  Alert,
  Box,
  Button,
  Checkbox,
  FormControlLabel,
  MenuItem,
  TextField,
  Typography,
} from '@mui/material'
import {
  compareVersions,
  Comparison,
  ComparisonRequest,
  getComparison,
  getComparisons,
  getPrompts,
} from '../services/api'
import { formatScore, formatTime, formatValue } from '../format'
import { useAttempt, useLoad } from '../hooks'
import { useSession } from '../session'
import { formatMoney } from '../usageFormat'
import { Column, DataTable, ErrorAlert, Section } from './ui'

type Scenario = Comparison['scenarios'][number]
type Case = NonNullable<Comparison['cases']>[number]

const verdict = ({ best, clear }: Scenario, variants: Comparison['variants']) => {
  if (best === null) return 'No difference'
  return clear ? variants[best].label : `${variants[best].label}, but that can be chance`
}

const ComparisonView: React.FC<{ comparison: Comparison }> = ({ comparison }) => {
  const { variants, scenarios, cases = [], notes } = comparison
  return (
    <Box sx={{ mt: 2, display: 'flex', flexDirection: 'column', gap: 2 }}>
      {notes.map((note) => (
        <Alert key={note} severity={comparison.is_mock ? 'warning' : 'info'}>
          {note}
        </Alert>
      ))}
      <DataTable
        label="Scores per scenario"
        rows={scenarios}
        rowKey={(scenario) => scenario.name}
        columns={[
          { label: 'Scenario', value: (scenario) => scenario.name },
          { label: 'Cases', align: 'right', value: (scenario) => scenario.cases },
          ...variants.map(
            (variant, index): Column<Scenario> => ({
              label: variant.label,
              align: 'right',
              value: ({ scores, best }) => {
                const { score, passed_cases } = scores[index]
                return (
                  <Box component="span" sx={{ fontWeight: best === index ? 700 : undefined }}>
                    {score === null ? '-' : formatScore(score)} ({passed_cases} passed)
                  </Box>
                )
              },
            }),
          ),
          { label: 'Best', value: (scenario) => verdict(scenario, variants) },
        ]}
      />
      <Typography variant="body2" color="text.secondary">
        Seconds per call:{' '}
        {variants.map((v) => `${v.label} ${v.average_seconds.toFixed(1)}`).join('; ')}
      </Typography>
      {variants.some((v) => v.cost != null) && (
        <Typography variant="body2" color="text.secondary">
          Cost of all cases:{' '}
          {variants
            .map((v) => `${v.label} ${v.cost == null ? 'unknown' : formatMoney(v.cost)}`)
            .join('; ')}
        </Typography>
      )}
      {cases.length > 0 && (
        <Box component="details">
          <Box component="summary" sx={{ cursor: 'pointer', mb: 1 }}>
            All answers side by side
          </Box>
          <DataTable
            label="Answers side by side"
            rows={cases}
            rowKey={(item) => item.test_name}
            columns={[
              { label: 'Input', longText: true, value: (item) => formatValue(item.input) },
              {
                label: 'Expected',
                longText: true,
                value: (item) => formatValue(item.expected_output),
              },
              ...variants.map(
                (variant, index): Column<Case> => ({
                  label: variant.label,
                  longText: true,
                  value: ({ answers }) => {
                    const { error, actual_output, score, diagnosis } = answers[index]
                    return (
                      <>
                        {formatValue(error ?? actual_output)}
                        <Typography variant="caption" component="div" color="text.secondary">
                          {[formatScore(score), diagnosis].filter(Boolean).join(', ')}
                        </Typography>
                      </>
                    )
                  },
                }),
              ),
            ]}
          />
        </Box>
      )}
    </Box>
  )
}

/** Measures saved prompts, and models, on the same cases and compares them per scenario. */
const CompareVersions: React.FC<{ functionId: string }> = ({ functionId }) => {
  const load = useCallback(async () => {
    const [prompts, comparisons] = await Promise.all([
      getPrompts(functionId),
      getComparisons(functionId),
    ])
    return { prompts, comparisons }
  }, [functionId])
  const { data, error: loadError, reload } = useLoad(load)
  const { error, attempt } = useAttempt()
  const { can } = useSession()
  const [versions, setVersions] = useState<number[]>([])
  const [models, setModels] = useState('')
  const [groupBy, setGroupBy] = useState<ComparisonRequest['group_by']>('tag')
  const [repeat, setRepeat] = useState(1)
  const [comparison, setComparison] = useState<Comparison | null>(null)
  const [busy, setBusy] = useState(false)

  const names = models.split(',').map((name) => name.trim()).filter(Boolean)

  const compare = async (event: React.FormEvent) => {
    event.preventDefault()
    setBusy(true)
    await attempt(async () => {
      const request = { versions, models: names, group_by: groupBy, repeat }
      setComparison(await compareVersions(functionId, request))
      await reload()
    })
    setBusy(false)
  }

  const toggle = (version: number) =>
    setVersions((chosen) =>
      chosen.includes(version) ? chosen.filter((v) => v !== version) : [...chosen, version],
    )

  return (
    <Section title="Compare prompts">
      <ErrorAlert message={error ?? loadError} />
      <Typography variant="body2" color="text.secondary" gutterBottom>
        Runs all test cases with the prompt in the code and with each one chosen here. The result
        is not counted as a test run.
      </Typography>
      {can('member') && (
        <Box component="form" onSubmit={compare} sx={{ display: 'grid', gap: 2 }}>
          <Box role="group" aria-label="Prompts to compare">
            {data?.prompts?.map(({ version, score }) => (
              <FormControlLabel
                key={version}
                control={
                  <Checkbox
                    checked={versions.includes(version)}
                    onChange={() => toggle(version)}
                    size="small"
                  />
                }
                label={`v${version}${score === null ? '' : ` (${formatScore(score)})`}`}
              />
            ))}
          </Box>
          <Box sx={{ display: 'flex', gap: 2, flexWrap: 'wrap' }}>
            <TextField
              size="small"
              label="Models (optional)"
              value={models}
              onChange={(event) => setModels(event.target.value)}
              helperText="For example: openai:gpt-4o, anthropic"
              sx={{ flexGrow: 1, minWidth: 220 }}
            />
            <TextField
              select
              size="small"
              label="Scenarios"
              value={groupBy}
              onChange={(event) => setGroupBy(event.target.value as typeof groupBy)}
              sx={{ minWidth: 140 }}
            >
              <MenuItem value="tag">By tag</MenuItem>
              <MenuItem value="type">By case type</MenuItem>
            </TextField>
            <TextField
              size="small"
              type="number"
              label="Runs per case"
              value={repeat}
              onChange={(event) => setRepeat(Number(event.target.value))}
              inputProps={{ min: 1, max: 20 }}
              sx={{ width: 120 }}
            />
          </Box>
          <Box>
            <Button
              type="submit"
              variant="outlined"
              disabled={busy || (versions.length === 0 && names.length < 2)}
            >
              {busy ? 'Comparing...' : 'Compare'}
            </Button>
          </Box>
        </Box>
      )}
      {comparison && <ComparisonView comparison={comparison} />}
      {data?.comparisons && data.comparisons.length > 0 && (
        <Box sx={{ mt: 2 }}>
          <Typography variant="subtitle2" gutterBottom>
            Earlier comparisons
          </Typography>
          {data.comparisons.map((item) => (
            <Button
              key={item.comparison_id}
              size="small"
              sx={{ display: 'block', textAlign: 'left', whiteSpace: 'normal' }}
              onClick={() =>
                attempt(async () => setComparison(await getComparison(item.comparison_id)))
              }
            >
              {formatTime(item.timestamp)}: {item.variants.map((v) => v.label).join(' / ')}
            </Button>
          ))}
        </Box>
      )}
    </Section>
  )
}

export default CompareVersions
