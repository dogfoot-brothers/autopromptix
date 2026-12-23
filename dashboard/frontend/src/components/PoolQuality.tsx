import { useCallback, useEffect } from 'react'
import { Alert, Box, Typography } from '@mui/material'
import { getPoolQuality, PoolDetails } from '../services/api'
import { useLoad } from '../hooks'
import { ErrorAlert, Loading } from './ui'

/** What is wrong with the cases, found by fixed rules. */
const PoolQuality: React.FC<{ pool: PoolDetails }> = ({ pool }) => {
  const load = useCallback(() => getPoolQuality(pool.name), [pool.name])
  const { data: issues, error, reload } = useLoad(load)

  useEffect(() => {
    reload()
  }, [reload, pool.version])

  if (error) return <ErrorAlert message={error} />
  if (!issues) return <Loading />
  return (
    <Box sx={{ display: 'grid', gap: 1.5 }}>
      <Typography variant="body2" color="text.secondary">
        Fixed rules look for repeated and contradictory cases, missing outputs and one-sided
        choices. They cannot tell whether an expected output is right.
      </Typography>
      {issues.length === 0 && <Alert severity="success">Nothing stands out.</Alert>}
      {issues.map((issue) => (
        <Alert key={issue.kind + issue.case_ids.join()} severity={issue.severity}>
          {issue.message}
        </Alert>
      ))}
    </Box>
  )
}

export default PoolQuality
