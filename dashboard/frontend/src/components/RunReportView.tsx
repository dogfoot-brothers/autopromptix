import {
  Alert,
  Box,
  Chip,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Typography,
} from '@mui/material'
import { RunReport } from '../services/api'
import { formatScore, formatValue } from '../format'

export const PromptText: React.FC<{ children: string }> = ({ children }) => (
  <Box
    component="pre"
    sx={{
      m: 0,
      p: 1.5,
      bgcolor: 'grey.100',
      borderRadius: 1,
      fontFamily: 'inherit',
      fontSize: 14,
      whiteSpace: 'pre-wrap',
      overflowWrap: 'anywhere',
    }}
  >
    {children}
  </Box>
)

/** The outcome of one test run: scores, the best prompt found, and every case. */
const RunReportView: React.FC<{ report: RunReport }> = ({ report }) => {
  const current = report.results.filter((result) => result.prompt_version === 'v0')
  const newPrompt = report.best_prompt !== report.initial_prompt ? report.best_prompt : null
  const parameters = Object.entries(report.best_parameters)

  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
      <Alert severity={report.passed ? 'success' : 'warning'}>
        {report.passed ? 'Passed' : 'Below target'}: score {formatScore(report.initial_score)},
        target {formatScore(report.target_score)}.
        {report.improved && ` Best version found: ${formatScore(report.best_score)}.`}
      </Alert>
      {report.notes.map((note) => (
        <Alert key={note} severity="info">
          {note}
        </Alert>
      ))}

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

      <TableContainer>
        <Table size="small" aria-label="Test cases">
          <TableHead>
            <TableRow>
              <TableCell>Result</TableCell>
              <TableCell align="right">Score</TableCell>
              <TableCell>Input</TableCell>
              <TableCell>Expected</TableCell>
              <TableCell>Actual</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {current.map((result) => (
              <TableRow key={result.test_name} sx={{ verticalAlign: 'top' }}>
                <TableCell>
                  <Chip
                    size="small"
                    label={result.error ? 'Error' : result.passed ? 'Pass' : 'Fail'}
                    color={result.passed ? 'success' : 'error'}
                    variant="outlined"
                  />
                </TableCell>
                <TableCell align="right">{formatScore(result.score)}</TableCell>
                {[result.input, result.expected_output, result.error ?? result.actual_output].map(
                  (value, index) => (
                    <TableCell
                      key={index}
                      sx={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', minWidth: 140 }}
                    >
                      {formatValue(value)}
                    </TableCell>
                  ),
                )}
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </TableContainer>

      {report.versions.length > 1 && (
        <TableContainer>
          <Table size="small" aria-label="Versions tried">
            <TableHead>
              <TableRow>
                <TableCell>Version</TableCell>
                <TableCell align="right">Score</TableCell>
                <TableCell align="right">Passed cases</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {report.versions.map((version) => (
                <TableRow key={version.version}>
                  <TableCell>
                    {version.version === 'v0' ? 'v0 (unchanged)' : version.version}
                  </TableCell>
                  <TableCell align="right">{formatScore(version.score)}</TableCell>
                  <TableCell align="right">
                    {version.passed_cases} / {report.case_count}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </TableContainer>
      )}
    </Box>
  )
}

export default RunReportView
