import { Link as RouterLink } from 'react-router-dom'
import { Link } from '@mui/material'
import { RunReport } from '../services/api'
import { poolPagePath } from '../format'

/** Which cases a run used. Scores of different versions of a pool cannot be compared. */
const PoolOfRun: React.FC<{ report: RunReport }> = ({ report: { test_pool: pool } }) =>
  pool ? (
    <>
      {' '}
      Test data:{' '}
      <Link component={RouterLink} to={poolPagePath(pool.name)} color="inherit">
        {pool.name}
      </Link>
      , version {pool.version}
      {pool.modified && ', edited by hand since'}.
    </>
  ) : null

export default PoolOfRun
