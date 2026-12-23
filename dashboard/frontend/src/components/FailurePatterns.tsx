import { useCallback } from 'react'
import { Alert, Box, Typography } from '@mui/material'
import { getFailurePatterns } from '../services/api'
import { useLoad } from '../hooks'
import { DataTable, ErrorAlert, Section } from './ui'

const share = (failed: number, cases: number) =>
  cases === 0 ? '-' : `${failed} of ${cases} (${Math.round((failed / cases) * 100)}%)`

/** What the failed cases of the newest runs have in common, of one function or of all. */
const FailurePatterns: React.FC<{ functionId?: string }> = ({ functionId }) => {
  const load = useCallback(() => getFailurePatterns(functionId), [functionId])
  const { data, error } = useLoad(load)

  if (!data) return <ErrorAlert message={error} />

  return (
    <Section title="Failure patterns">
      {data.failed_cases === 0 ? (
        <Typography color="text.secondary">
          {data.runs === 0 ? 'No test runs yet.' : 'No case fails in the newest runs.'}
        </Typography>
      ) : (
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
          <Typography variant="body2">
            {data.failed_cases} of {data.cases} cases fail in the newest {data.runs} runs. A case
            counts once, however often it ran.
          </Typography>
          {data.concentrations.map((text) => (
            <Alert key={text} severity="warning">
              {text}
            </Alert>
          ))}
          {data.concentrations.length === 0 && (
            <Typography variant="body2" color="text.secondary">
              The failures do not clearly concentrate anywhere. With few cases, that cannot be told.
            </Typography>
          )}
          <DataTable
            label="Failures by diagnosis"
            rows={data.diagnoses}
            rowKey={(item) => item.kind}
            columns={[
              { label: 'Diagnosis', value: (item) => item.label },
              { label: 'Cases', align: 'right', value: (item) => item.cases },
              { label: 'For example', longText: true, value: (item) => item.examples.join(', ') },
            ]}
          />
          {data.groups.length > 0 && (
            <DataTable
              label="Failures by group"
              rows={data.groups}
              rowKey={(group) => `${group.dimension} ${group.value}`}
              columns={[
                {
                  label: 'Group',
                  longText: true,
                  value: (group) => `${group.dimension}: ${group.value}`,
                },
                { label: 'Failed', align: 'right', value: (g) => share(g.failed, g.cases) },
                {
                  label: 'Failed elsewhere',
                  align: 'right',
                  value: (g) => share(g.other_failed, g.other_cases),
                },
              ]}
            />
          )}
        </Box>
      )}
    </Section>
  )
}

export default FailurePatterns
