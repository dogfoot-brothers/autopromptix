import React, { useState, useEffect } from 'react'
import {
  Alert,
  Box,
  Card,
  CardContent,
  CircularProgress,
  Grid,
  Link,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Typography,
} from '@mui/material'
import { Link as RouterLink } from 'react-router-dom'
import { errorMessage, getRecentRuns, getStats, RunSummary, SystemStats } from '../services/api'
import { formatScore, formatTime } from '../format'

const Dashboard: React.FC = () => {
  const [stats, setStats] = useState<SystemStats | null>(null)
  const [runs, setRuns] = useState<RunSummary[]>([])
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    Promise.all([getStats(), getRecentRuns()]).then(
      ([newStats, newRuns]) => {
        setStats(newStats)
        setRuns(newRuns)
      },
      (err) => setError(errorMessage(err)),
    )
  }, [])

  if (error) {
    return <Alert severity="error">{error}</Alert>
  }
  if (!stats) {
    return (
      <Box display="flex" justifyContent="center" alignItems="center" minHeight="400px">
        <CircularProgress size={60} />
      </Box>
    )
  }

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
      <Typography variant="h4" component="h1" sx={{ fontWeight: 600, mb: 3 }}>
        Dashboard
      </Typography>

      {stats.is_mock && (
        <Alert severity="info" sx={{ mb: 3 }}>
          No LLM API key is set. A mock model stands in, and prompts are improved with built-in
          rules only. Set OPENAI_API_KEY or ANTHROPIC_API_KEY and restart the server.
        </Alert>
      )}

      <Grid container spacing={3}>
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

      <Card sx={{ mt: 4 }}>
        <CardContent sx={{ p: 3 }}>
          <Typography variant="h6" component="h2" gutterBottom>
            Recent test runs
          </Typography>
          {runs.length === 0 ? (
            <Typography color="text.secondary">
              No test runs yet. Open a function and run its test, or use{' '}
              <code>autopromptix test your_module.py</code>.
            </Typography>
          ) : (
            <TableContainer>
              <Table size="small" aria-label="Recent test runs">
                <TableHead>
                  <TableRow>
                    <TableCell>Function</TableCell>
                    <TableCell>Time</TableCell>
                    <TableCell align="right">Score</TableCell>
                    <TableCell align="right">Target</TableCell>
                    <TableCell align="right">Best found</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {runs.map((run) => (
                    <TableRow key={run.run_id}>
                      <TableCell>
                        <Link
                          component={RouterLink}
                          to={`/functions/${encodeURIComponent(run.function_id)}`}
                        >
                          {run.function_id}
                        </Link>
                      </TableCell>
                      <TableCell>{formatTime(run.timestamp)}</TableCell>
                      <TableCell align="right">{formatScore(run.initial_score)}</TableCell>
                      <TableCell align="right">{formatScore(run.target_score)}</TableCell>
                      <TableCell align="right">{formatScore(run.best_score)}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </TableContainer>
          )}
        </CardContent>
      </Card>
    </Box>
  )
}

export default Dashboard
