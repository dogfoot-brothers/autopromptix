import { useState } from 'react'
import { Alert, Box, Button, Link, MenuItem, TextField, Typography } from '@mui/material'
import InsightsIcon from '@mui/icons-material/Insights'
import { Link as RouterLink } from 'react-router-dom'
import { getInsights, getTimeline, reportUrl } from '../services/api'
import { formatScore, functionPath } from '../format'
import { useLoad } from '../hooks'
import FailurePatterns from './FailurePatterns'
import { LineChart } from './ScoreChart'
import { DataTable, ErrorAlert, Loading, PageHeader, Section } from './ui'

const PERIODS = [7, 30, 90, 365]
// One stable function per period, as useLoad needs it.
const LOADERS = Object.fromEntries(
  PERIODS.map((days) => [
    days,
    async () => {
      const [insights, timeline] = await Promise.all([getInsights(), getTimeline(days)])
      return { insights, timeline }
    },
  ]),
)

const percent = (share: number) => `${Math.round(share * 100)}%`

const Insights: React.FC = () => {
  const [days, setDays] = useState(30)
  const { data, error } = useLoad(LOADERS[days])

  if (!data) return error ? <ErrorAlert message={error} /> : <Loading />

  return (
    <Box>
      <PageHeader
        title="Insights"
        icon={InsightsIcon}
        action={
          <Button href={reportUrl()} variant="outlined">
            Download report
          </Button>
        }
      />
      <ErrorAlert message={error} />

      <Section title="What stands out">
        {data.insights.length === 0 && (
          <Typography color="text.secondary">
            Nothing yet. Most findings need at least three earlier runs of the same cases.
          </Typography>
        )}
        {data.insights.map((insight) => (
          <Alert
            key={`${insight.kind} ${insight.function_id} ${insight.message}`}
            severity={insight.severity}
            sx={{ mb: 1 }}
          >
            {insight.function_id && (
              <>
                <Link component={RouterLink} to={functionPath(insight.function_id)}>
                  {insight.function_id}
                </Link>
                {': '}
              </>
            )}
            {insight.message}
          </Alert>
        ))}
      </Section>

      <FailurePatterns />

      <Section title="Average score per day">
        <TextField
          select
          size="small"
          label="Period"
          value={days}
          onChange={(event) => setDays(Number(event.target.value))}
          sx={{ mb: 2, minWidth: 140 }}
        >
          {PERIODS.map((period) => (
            <MenuItem key={period} value={period}>
              {period} days
            </MenuItem>
          ))}
        </TextField>
        {data.timeline.length === 0 ? (
          <Typography color="text.secondary">No test runs in this period.</Typography>
        ) : (
          <>
            <Box sx={{ mb: 2 }}>
              <LineChart
                label={`Average score on ${data.timeline.length} days`}
                points={data.timeline.map((day) => ({
                  key: day.date,
                  score: day.average_score,
                  name: day.date,
                  details: `${day.runs} runs, ${percent(day.success_rate)} reached the target`,
                }))}
              />
            </Box>
            <DataTable
              label="Scores per day"
              rows={[...data.timeline].reverse()}
              rowKey={(day) => day.date}
              columns={[
                { label: 'Day (UTC)', value: (day) => day.date },
                { label: 'Runs', align: 'right', value: (day) => day.runs },
                { label: 'Score', align: 'right', value: (day) => formatScore(day.average_score) },
                {
                  label: 'Best found',
                  align: 'right',
                  value: (day) => formatScore(day.average_best_score),
                },
                {
                  label: 'Reached target',
                  align: 'right',
                  value: (day) => percent(day.success_rate),
                },
              ]}
            />
          </>
        )}
      </Section>
    </Box>
  )
}

export default Insights
