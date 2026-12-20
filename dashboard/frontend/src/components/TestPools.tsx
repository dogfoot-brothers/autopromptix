import { useState } from 'react'
import { Box, Button, CardContent, Chip, Grid, IconButton, Typography } from '@mui/material'
import StorageIcon from '@mui/icons-material/Storage'
import AddIcon from '@mui/icons-material/Add'
import DeleteIcon from '@mui/icons-material/Delete'
import AssignmentIcon from '@mui/icons-material/Assignment'
import { deletePool, getPoolDetails, getTestPools, PoolDetails, TestPool } from '../services/api'
import { useAttempt, useLoad } from '../hooks'
import { CreatePoolDialog, PoolDetailsDialog } from './PoolDialogs'
import { CardDescription, EmptyState, ErrorAlert, HoverCard, Loading, PageHeader } from './ui'

const PoolCard: React.FC<{ pool: TestPool; onOpen: () => void; onDelete: () => void }> = ({
  pool,
  onOpen,
  onDelete,
}) => (
  <HoverCard>
    <CardContent sx={{ p: 3 }}>
      <Box display="flex" alignItems="flex-start" justifyContent="space-between" mb={2}>
        <Box flex={1}>
          <Typography variant="h6" sx={{ fontWeight: 600, mb: 0.5 }}>
            {pool.name}
          </Typography>
          <Chip label={pool.category} size="small" color="primary" variant="outlined" />
        </Box>
        <IconButton
          size="small"
          aria-label={`Delete ${pool.name}`}
          onClick={onDelete}
          color="error"
        >
          <DeleteIcon />
        </IconButton>
      </Box>

      <CardDescription>{pool.description}</CardDescription>

      <Box
        sx={{
          display: 'flex',
          alignItems: 'center',
          gap: 1,
          p: 2,
          mb: 2,
          backgroundColor: 'primary.50',
          borderRadius: 1,
          border: '1px solid',
          borderColor: 'primary.200',
        }}
      >
        <AssignmentIcon sx={{ fontSize: 18, color: 'primary.main' }} />
        <Typography variant="body2" sx={{ fontWeight: 600 }}>
          {pool.stats.total_cases} test cases
        </Typography>
      </Box>

      <Button variant="outlined" fullWidth onClick={onOpen}>
        View Details
      </Button>
    </CardContent>
  </HoverCard>
)

const TestPools: React.FC = () => {
  const { data: pools, error: loadError, reload } = useLoad(getTestPools)
  const { error, attempt } = useAttempt()
  const [creating, setCreating] = useState(false)
  const [selected, setSelected] = useState<PoolDetails | null>(null)

  const open = (name: string) => attempt(async () => setSelected(await getPoolDetails(name)))

  const remove = (name: string) => {
    if (!window.confirm(`Are you sure you want to delete pool "${name}"?`)) return
    attempt(async () => {
      await deletePool(name)
      await reload()
    })
  }

  const createButton = (label: string) => (
    <Button variant="contained" startIcon={<AddIcon />} onClick={() => setCreating(true)}>
      {label}
    </Button>
  )

  if (!pools && !loadError) return <Loading />

  return (
    <Box>
      <PageHeader
        title="Test Data Pools"
        subtitle="Manage test data pools for validating your AI functions"
        icon={StorageIcon}
        action={createButton('Create Pool')}
      />
      <ErrorAlert message={error ?? loadError} />

      {pools?.length === 0 && (
        <EmptyState
          icon={StorageIcon}
          title="No Test Pools Found"
          action={createButton('Create Your First Pool')}
        >
          Create test data pools to validate your AI functions
        </EmptyState>
      )}
      <Grid container spacing={3}>
        {pools?.map((pool) => (
          <Grid item xs={12} md={6} lg={4} key={pool.name}>
            <PoolCard
              pool={pool}
              onOpen={() => open(pool.name)}
              onDelete={() => remove(pool.name)}
            />
          </Grid>
        ))}
      </Grid>

      <CreatePoolDialog open={creating} onClose={() => setCreating(false)} onSaved={reload} />
      {selected && (
        <PoolDetailsDialog
          pool={selected}
          onClose={() => setSelected(null)}
          onChanged={(pool) => {
            setSelected(pool)
            reload()
          }}
        />
      )}
    </Box>
  )
}

export default TestPools
