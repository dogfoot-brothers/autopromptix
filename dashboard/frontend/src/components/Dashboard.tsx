import { Alert, Box, Card, CardContent, Grid, Link, Typography } from '@mui/material'
import { Link as RouterLink } from 'react-router-dom'
import { getRecentRuns, getStats } from '../services/api'
import { functionPath } from '../format'
import { useLoad } from '../hooks'
import RunsTable from './RunsTable'
import { ErrorAlert, Loading, PageHeader, Section } from './ui'

const loadOverview = async () => {
  const [stats, runs] = await Promise.all([getStats(), getRecentRuns()])
  return { stats, runs }
}

const Dashboard: React.FC = () => {
  const { data, error } = useLoad(loadOverview)

  if (error) return <ErrorAlert message={error} />
  if (!data) return <Loading />

  const { stats, runs } = data
  const passRate = stats.total_results
    ? `${Math.round((stats.passed_results / stats.total_results) * 100)}%`
    : '-'
  const cards = [
    { title: 'Functions', value: stats.total_functions },
    { title: 'Test cases in pools', value: stats.total_test_cases },
    { title: 'Test runs', value: stats.total_runs },
    { title: 'Results that passed', value: passRate },
  ]

  return (
    <Box>
      <PageHeader title="Dashboard" />

      {stats.is_mock && (
        <Alert severity="info" sx={{ mb: 3 }}>
          No LLM API key is set. A mock model stands in, and prompts are improved with built-in
          rules only. Set OPENAI_API_KEY, ANTHROPIC_API_KEY or GEMINI_API_KEY and restart the server.
        </Alert>
      )}

      <Grid container spacing={3} sx={{ mb: 4 }}>
        {cards.map((card) => (
          <Grid item xs={12} sm={6} md={3} key={card.title}>
            <Card sx={{ height: '100%' }}>
              <CardContent sx={{ p: 3 }}>
                <Typography color="text.secondary" gutterBottom>
                  {card.title}
                </Typography>
                <Typography variant="h4" component="div" sx={{ fontWeight: 600 }}>
                  {card.value}
                </Typography>
              </CardContent>
            </Card>
          </Grid>
        ))}
      </Grid>

      <Section title="Recent test runs">
        {runs.length === 0 ? (
          <Typography color="text.secondary">
            No test runs yet. Open a function and run its test, or use{' '}
            <code>autopromptix test your_module.py</code>.
          </Typography>
        ) : (
          <RunsTable
            label="Recent test runs"
            runs={runs}
            before={[
              {
                label: 'Function',
                value: (run) => (
                  <Link component={RouterLink} to={functionPath(run.function_id)}>
                    {run.function_id}
                  </Link>
                ),
              },
            ]}
          />
        )}
      </Section>
    </Box>
  )
}

export default Dashboard
