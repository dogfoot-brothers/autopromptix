import { useState } from 'react'
import { Alert, Box, Chip, ToggleButton, ToggleButtonGroup, Typography } from '@mui/material'
import PassIcon from '@mui/icons-material/Check'
import FailIcon from '@mui/icons-material/Close'
import ErrorIcon from '@mui/icons-material/WarningAmber'
import { RunReport, TestResult } from '../services/api'
import { formatScore, formatValue } from '../format'
import { formatTokens } from '../usageFormat'
import PoolOfRun from './PoolOfRun'
import PromptComparison from './PromptComparison'
import { RunUsage } from './RunUsage'
import { useShowMore } from './ShowMore'
import { DataTable } from './ui'

/** Version name of the function exactly as it is. */
const BASELINE = 'v0'

const ResultChip: React.FC<{ result: TestResult }> = ({ result }) => {
  const [label, icon] = result.error
    ? ['Error', <ErrorIcon key="icon" />]
    : result.passed
      ? ['Pass', <PassIcon key="icon" />]
      : ['Fail', <FailIcon key="icon" />]
  return (
    <Chip
      size="small"
      label={label}
      icon={icon}
      color={result.passed ? 'success' : 'error'}
      variant="outlined"
    />
  )
}

type Filter = 'all' | 'failed' | 'passed'

const Cases: React.FC<{ results: TestResult[] }> = ({ results }) => {
  const [filter, setFilter] = useState<Filter>('all')
  const failed = results.filter((result) => !result.passed)
  const passed = results.filter((result) => result.passed)
  // Failed cases first: they are the reason to look.
  const { shown, button } = useShowMore(
    { all: [...failed, ...passed], failed, passed }[filter],
    10,
    'cases',
  )

  return (
    <Box>
      <Box
        sx={{
          mb: 1,
          display: 'flex',
          flexWrap: 'wrap',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 1,
        }}
      >
        <Typography variant="subtitle2" component="h3">
          {passed.length} of {results.length} cases passed
        </Typography>
        {failed.length > 0 && passed.length > 0 && (
          <ToggleButtonGroup
            exclusive
            size="small"
            aria-label="Cases to show"
            value={filter}
            onChange={(_, next: Filter | null) => next && setFilter(next)}
          >
            <ToggleButton value="all">All</ToggleButton>
            <ToggleButton value="failed">Failed ({failed.length})</ToggleButton>
            <ToggleButton value="passed">Passed ({passed.length})</ToggleButton>
          </ToggleButtonGroup>
        )}
      </Box>
      <DataTable
        label="Test cases"
        rows={shown}
        rowKey={(result) => result.test_name}
        columns={[
          { label: 'Result', value: (result) => <ResultChip result={result} /> },
          { label: 'Score', align: 'right', value: (result) => formatScore(result.score) },
          { label: 'Case', value: (result) => result.test_name },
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
      {button}
    </Box>
  )
}

const versionTokens = ({ input_tokens, output_tokens }: RunReport['versions'][number]) =>
  typeof input_tokens === 'number' && typeof output_tokens === 'number'
    ? formatTokens(input_tokens + output_tokens)
    : 'unknown'

interface Props {
  report: RunReport
  /** The prompt that the code has now, if it is known: it may have changed since the run. */
  currentPrompt?: string | null
}

/** The outcome of one test run: scores, the best prompt found, and every case. */
const RunReportView: React.FC<Props> = ({ report, currentPrompt }) => {
  const better =
    report.improved && report.best_prompt !== report.initial_prompt ? report.best_prompt : null
  const parameters = report.improved ? Object.entries(report.best_parameters) : []
  const tried = report.versions.length - 1
  const best = report.versions
    .filter(
      (version) => !version.incomplete && version.confirmed !== false && !version.overfitted,
    )
    .reduce<RunReport['versions'][number] | null>(
      (top, version) => (!top || version.score > top.score ? version : top),
      null,
    )

  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2.5 }}>
      <Alert severity={report.passed ? 'success' : 'warning'}>
        {report.incomplete ? 'Stopped early' : report.passed ? 'Passed' : 'Below target'}: score{' '}
        {formatScore(report.initial_score)}, target {formatScore(report.target_score)}.
        {report.improved && ` Best version found: ${formatScore(report.best_score)}.`}
        {!report.improved &&
          tried > 0 &&
          ` ${tried} other ${tried === 1 ? 'version was' : 'versions were'} tried, none was better.`}
        <PoolOfRun report={report} />
      </Alert>
      {report.notes.map((note) => (
        <Alert key={note} severity="info">
          {note}
        </Alert>
      ))}

      <RunUsage usage={report.usage} />

      {better && currentPrompt === better && (
        <Alert severity="success">Your code already has the better prompt of this run.</Alert>
      )}
      {better && currentPrompt !== better && (
        <PromptComparison
          current={report.initial_prompt ?? ''}
          better={better}
          currentScore={report.initial_score}
          betterScore={report.best_score}
          functionName={report.function_id.split('.').pop()!}
          outdated={!!currentPrompt && currentPrompt !== report.initial_prompt}
        />
      )}
      {report.improved && report.held_out && (
        <Typography variant="body2">
          On the {report.held_out.cases.length}{' '}
          {report.held_out.cases.length === 1 ? 'case' : 'cases'} that the LLM did not see: score{' '}
          {formatScore(report.held_out.initial_score)} before,{' '}
          {formatScore(report.held_out.best_score)} now.
        </Typography>
      )}
      {parameters.length > 0 && (
        <Typography variant="body2">
          Better settings: {parameters.map(([name, value]) => `${name} = ${value}`).join(', ')}
        </Typography>
      )}

      <Cases
        key={report.run_id}
        results={report.results.filter((result) => result.prompt_version === BASELINE)}
      />

      {tried > 0 && (
        <Box>
          <Typography variant="subtitle2" component="h3" sx={{ mb: 1 }}>
            Versions tried
          </Typography>
          <DataTable
            label="Versions tried"
            phone="table"
            rows={report.versions}
            rowKey={({ version }) => version}
            columns={[
              {
                label: 'Version',
                value: (version) => (
                  <>
                    {version.version === BASELINE ? `${BASELINE} (unchanged)` : version.version}
                    {version.incomplete && ' (stopped early)'}
                    {version.confirmed === false && ' (no clear lead)'}
                    {version.overfitted && ' (no clear gain on unseen cases)'}{' '}
                    {version === best && <Chip size="small" label="Best" color="success" />}
                  </>
                ),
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
        </Box>
      )}
    </Box>
  )
}

export default RunReportView
