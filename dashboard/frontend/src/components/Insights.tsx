import { useState } from 'react'
import { Box, Button, MenuItem, TextField, Typography } from '@mui/material'
import DownloadIcon from '@mui/icons-material/Download'
import { getInsights, getTimeline, periodReportUrl, reportUrl } from '../services/api'
import { formatPercent, formatScore } from '../format'
import { useLoad } from '../hooks'
import FailurePatterns from './FailurePatterns'
import InsightList from './InsightList'
import { LineChart } from './ScoreChart'
import { useShowMore } from './ShowMore'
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

const Insights: React.FC = () => {
  const [days, setDays] = useState(30)
  const { data, error, loading, reload } = useLoad(LOADERS[days])
  const { shown, button } = useShowMore(data?.insights ?? [], 8, 'findings')
  const newest = useShowMore([...(data?.timeline ?? [])].reverse(), 10, 'days')

  if (!data) return error ? <ErrorAlert message={error} onRetry={reload} /> : <Loading />

  return (
    <Box>
      <PageHeader
        title="Insights"
        subtitle="What the test runs show over time"
        action={
          <Button href={reportUrl()} variant="outlined" startIcon={<DownloadIcon />}>
            Download report
          </Button>
        }
      />
      <ErrorAlert message={error} onRetry={reload} />

      <Section title="What stands out">
        {data.insights.length === 0 && (
          <Typography color="text.secondary">
            Nothing yet. Most findings need at least three earlier runs of the same cases.
          </Typography>
        )}
        <InsightList insights={shown} withFunction />
        {button}
      </Section>

      <FailurePatterns />

      <Section
        title="Average score per day"
        action={
          <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1, alignItems: 'center' }}>
            <TextField
              select
              size="small"
              label="Period"
              value={days}
              onChange={(event) => setDays(Number(event.target.value))}
              sx={{ minWidth: 140 }}
            >
              {PERIODS.map((period) => (
                <MenuItem key={period} value={period}>
                  Last {period} days
                </MenuItem>
              ))}
            </TextField>
            <Button href={periodReportUrl(days)} startIcon={<DownloadIcon />}>
              Report of the period
            </Button>
          </Box>
        }
      >
        {data.timeline.length === 0 ? (
          <Typography color="text.secondary">No test runs in this period.</Typography>
        ) : (
          // The old period stays visible until the new one is there.
          <Box sx={{ opacity: loading ? 0.5 : 1 }} aria-busy={loading}>
            <Box sx={{ mb: 2 }}>
              <LineChart
                label={`Average score on ${data.timeline.length} days`}
                points={data.timeline.map((day) => ({
                  key: day.date,
                  score: day.average_score,
                  name: day.date,
                  details: `${day.runs} runs, ${formatPercent(day.success_rate)} reached the target`,
                }))}
              />
            </Box>
            <DataTable
              label="Scores per day"
              phone="table"
              rows={newest.shown}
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
                  value: (day) => formatPercent(day.success_rate),
                },
              ]}
            />
            {newest.button}
          </Box>
        )}
      </Section>
    </Box>
  )
}

export default Insights
