import { useId, useState } from 'react'
import { Box, Button, CardContent, Chip, Grid, IconButton, Typography } from '@mui/material'
import StorageIcon from '@mui/icons-material/Storage'
import AddIcon from '@mui/icons-material/Add'
import DeleteIcon from '@mui/icons-material/Delete'
import SearchOffIcon from '@mui/icons-material/SearchOff'
import { deletePool, getPoolDetails, getTestPools, PoolDetails, TestPool } from '../services/api'
import { useAttempt, useLoad, useUrlState } from '../hooks'
import { useSession } from '../session'
import ListToolbar from './ListToolbar'
import { CreatePoolDialog, PoolDetailsDialog } from './PoolDialogs'
import { CardDescription, EmptyState, ErrorAlert, HoverCard, Loading, PageHeader } from './ui'

const ORDERS: Record<string, { label: string; compare: (a: TestPool, b: TestPool) => number }> = {
  name: { label: 'Name', compare: (a, b) => a.name.localeCompare(b.name) },
  cases: { label: 'Most cases', compare: (a, b) => b.stats.total_cases - a.stats.total_cases },
}

const PoolCard: React.FC<{ pool: TestPool; onOpen: () => void; onDelete?: () => void }> = ({
  pool,
  onOpen,
  onDelete,
}) => {
  const id = useId()
  return (
    <HoverCard>
      <CardContent sx={{ display: 'flex', flexDirection: 'column', flexGrow: 1 }}>
        <Box display="flex" alignItems="flex-start" justifyContent="space-between" mb={1}>
          <Box flex={1} minWidth={0}>
            <Typography variant="h6" component="h2" id={id} sx={{ mb: 0.5, overflowWrap: 'anywhere' }}>
              {pool.name}
            </Typography>
            <Chip label={pool.category} size="small" variant="outlined" />
          </Box>
          {onDelete && (
            <IconButton size="small" aria-label={`Delete ${pool.name}`} onClick={onDelete}>
              <DeleteIcon fontSize="small" />
            </IconButton>
          )}
        </Box>

        <CardDescription>{pool.description}</CardDescription>

        <Box
          sx={{ mt: 'auto', display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}
        >
          <Typography variant="body2" sx={{ fontWeight: 600 }}>
            {pool.stats.total_cases} test cases
          </Typography>
          <Button
            variant="outlined"
            size="small"
            onClick={onOpen}
            aria-describedby={id}
          >
            View Details
          </Button>
        </Box>
      </CardContent>
    </HoverCard>
  )
}

const TestPools: React.FC = () => {
  const { data: pools, error: loadError, reload } = useLoad(getTestPools)
  const { error, attempt } = useAttempt()
  const [creating, setCreating] = useState(false)
  const [selected, setSelected] = useState<PoolDetails | null>(null)
  const { can } = useSession()
  const [search, setSearch] = useUrlState('q')
  const [category, setCategory] = useUrlState('category', 'all')
  const [order, setOrder] = useUrlState('sort', 'name')

  const open = (name: string) => attempt(async () => setSelected(await getPoolDetails(name)))

  const remove = (name: string) => {
    if (!window.confirm(`Are you sure you want to delete pool "${name}"?`)) return
    attempt(async () => {
      await deletePool(name)
      await reload()
    })
  }

  const createButton = (label: string) =>
    can('member') && (
      <Button variant="contained" startIcon={<AddIcon />} onClick={() => setCreating(true)}>
        {label}
      </Button>
    )

  if (!pools && !loadError) return <Loading />

  const all = pools ?? []
  const categories = [...new Set(all.map((pool) => pool.category))].sort()
  const chosen = categories.includes(category) ? category : 'all'
  const words = search.toLowerCase().split(/\s+/)
  const shown = all
    .filter((pool) => chosen === 'all' || pool.category === chosen)
    .filter((pool) => {
      const text = `${pool.name} ${pool.description} ${pool.category}`.toLowerCase()
      return words.every((word) => text.includes(word))
    })
    .sort((ORDERS[order] ?? ORDERS.name).compare)

  return (
    <Box>
      <PageHeader
        title="Test Data Pools"
        subtitle="Test cases that several functions can share"
        action={createButton('Create Pool')}
      />
      <ErrorAlert message={error ?? loadError} onRetry={error ? undefined : reload} />

      {pools?.length === 0 && (
        <EmptyState
          icon={StorageIcon}
          title="No test pools yet"
          action={createButton('Create Your First Pool')}
        >
          A pool with the name of a function is used for its tests. Others can be named in the code
          with <code>test_data_pool</code>.
        </EmptyState>
      )}
      {all.length > 0 && (
        <ListToolbar
          label="Search pools"
          search={search}
          onSearch={setSearch}
          choices={[
            {
              label: 'Category',
              value: chosen,
              onChange: setCategory,
              options: ['all', ...categories].map((value) => ({
                value,
                label: value === 'all' ? 'All' : value,
              })),
            },
            {
              label: 'Order',
              value: order in ORDERS ? order : 'name',
              onChange: setOrder,
              options: Object.entries(ORDERS).map(([value, { label }]) => ({ value, label })),
            },
          ]}
          shown={shown.length}
          total={all.length}
        />
      )}
      {all.length > 0 && shown.length === 0 && (
        <EmptyState icon={SearchOffIcon} title="No pool matches">
          Try another word or show all categories.
        </EmptyState>
      )}
      <Grid container spacing={2}>
        {shown.map((pool) => (
          <Grid item xs={12} sm={6} lg={4} key={pool.name}>
            <PoolCard
              pool={pool}
              onOpen={() => open(pool.name)}
              onDelete={can('member') ? () => remove(pool.name) : undefined}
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
