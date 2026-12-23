import { Alert, Box, Chip, Typography } from '@mui/material'
import { RunReport } from '../services/api'
import { formatScore, formatValue } from '../format'
import { formatTokens } from '../usageFormat'
import { RunUsage } from './RunUsage'
import { DataTable, PromptText } from './ui'

/** Version name of the function exactly as it is. */
const BASELINE = 'v0'

const versionTokens = ({ input_tokens, output_tokens }: RunReport['versions'][number]) =>
  typeof input_tokens === 'number' && typeof output_tokens === 'number'
    ? formatTokens(input_tokens + output_tokens)
    : 'unknown'

/** The outcome of one test run: scores, the best prompt found, and every case. */
const RunReportView: React.FC<{ report: RunReport }> = ({ report }) => {
  const newPrompt = report.best_prompt !== report.initial_prompt ? report.best_prompt : null
  const parameters = Object.entries(report.best_parameters)

  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
      <Alert severity={report.passed ? 'success' : 'warning'}>
        {report.incomplete ? 'Stopped early' : report.passed ? 'Passed' : 'Below target'}: score {formatScore(report.initial_score)},
        target {formatScore(report.target_score)}.
        {report.improved && ` Best version found: ${formatScore(report.best_score)}.`}
      </Alert>
      {report.notes.map((note) => (
        <Alert key={note} severity="info">
          {note}
        </Alert>
      ))}

      <RunUsage usage={report.usage} />

      {newPrompt && (
        <Box>
          <Typography variant="subtitle2" gutterBottom>
            Better prompt ({formatScore(report.best_score)})
          </Typography>
          <PromptText>{newPrompt}</PromptText>
        </Box>
      )}
      {parameters.length > 0 && (
        <Typography variant="body2">
          Better settings: {parameters.map(([name, value]) => `${name} = ${value}`).join(', ')}
        </Typography>
      )}

      <DataTable
        label="Test cases"
        rows={report.results.filter((result) => result.prompt_version === BASELINE)}
        rowKey={(result) => result.test_name}
        columns={[
          {
            label: 'Result',
            value: (result) => (
              <Chip
                size="small"
                label={result.error ? 'Error' : result.passed ? 'Pass' : 'Fail'}
                color={result.passed ? 'success' : 'error'}
                variant="outlined"
              />
            ),
          },
          { label: 'Score', align: 'right', value: (result) => formatScore(result.score) },
          { label: 'Input', longText: true, value: (result) => formatValue(result.input) },
          {
            label: 'Expected',
            longText: true,
            value: (result) => formatValue(result.expected_output),
          },
          {
            label: 'Actual',
            longText: true,
            value: (result) => formatValue(result.error ?? result.actual_output),
          },
        ]}
      />

      {report.versions.length > 1 && (
        <DataTable
          label="Versions tried"
          rows={report.versions}
          rowKey={({ version }) => version}
          columns={[
            {
              label: 'Version',
              value: ({ version, incomplete }) =>
                (version === BASELINE ? `${BASELINE} (unchanged)` : version) +
                (incomplete ? ' (stopped early)' : ''),
            },
            { label: 'Score', align: 'right', value: ({ score }) => formatScore(score) },
            {
              label: 'Passed cases',
              align: 'right',
              value: (version) => `${version.passed_cases} / ${report.case_count}`,
            },
            { label: 'Tokens', align: 'right', value: versionTokens },
          ]}
        />
      )}
    </Box>
  )
}

export default RunReportView
