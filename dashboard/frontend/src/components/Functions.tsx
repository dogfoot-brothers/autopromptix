import { Box, CardActionArea, CardContent, Chip, Grid, Typography } from '@mui/material'
import FunctionsIcon from '@mui/icons-material/Functions'
import StorageIcon from '@mui/icons-material/Storage'
import { Link } from 'react-router-dom'
import { FunctionInfo, getFunctions } from '../services/api'
import { formatScore, functionPath } from '../format'
import { useLoad } from '../hooks'
import { CardDescription, EmptyState, ErrorAlert, HoverCard, Loading, PageHeader } from './ui'

const FunctionCard: React.FC<{ func: FunctionInfo }> = ({ func }) => (
  <HoverCard>
    <CardActionArea component={Link} to={functionPath(func.id)} sx={{ height: '100%' }}>
      <CardContent sx={{ p: 3 }}>
        <Typography variant="h6" sx={{ fontWeight: 600, mb: 0.5 }}>
          {func.name}
        </Typography>
        <Typography variant="body2" color="primary.main" sx={{ fontWeight: 500, mb: 2 }}>
          {func.module}
        </Typography>
        <CardDescription>{func.metadata.description}</CardDescription>

        <Box display="flex" gap={1} mb={2} flexWrap="wrap">
          {func.stats.latest_run && (
            <Chip
              label={`Latest score ${formatScore(func.stats.latest_run.initial_score)}`}
              size="small"
              variant="outlined"
            />
          )}
          {!func.registered && <Chip label="Not loaded" size="small" variant="outlined" />}
          <Chip
            icon={<StorageIcon />}
            label={func.has_test_pool ? 'Has Test Pool' : 'No Test Pool'}
            size="small"
            color={func.has_test_pool ? 'success' : 'default'}
            variant={func.has_test_pool ? 'filled' : 'outlined'}
          />
        </Box>

        {func.test_pool_info && (
          <Box
            sx={{
              mt: 2,
              p: 2,
              backgroundColor: 'success.50',
              borderRadius: 1,
              border: '1px solid',
              borderColor: 'success.200',
            }}
          >
            <Typography variant="body2" sx={{ fontWeight: 600, mb: 0.5 }}>
              Test Pool: {func.test_pool_info.total_cases} cases
            </Typography>
            {func.test_pool_info.description && (
              <Typography variant="body2" color="text.secondary">
                {func.test_pool_info.description}
              </Typography>
            )}
          </Box>
        )}
      </CardContent>
    </CardActionArea>
  </HoverCard>
)

const Functions: React.FC = () => {
  const { data: functions, error } = useLoad(getFunctions)

  if (error) return <ErrorAlert message={error} />
  if (!functions) return <Loading />

  return (
    <Box>
      <PageHeader
        title="Registered Functions"
        subtitle="View and manage your AI functions registered with AutoPromptix"
        icon={FunctionsIcon}
      />

      {functions.length === 0 ? (
        <EmptyState icon={FunctionsIcon} title="No Functions Registered">
          Decorate functions with @autopromptix.test and start the server with{' '}
          <code>autopromptix serve --load your_module.py</code>
        </EmptyState>
      ) : (
        <Grid container spacing={3}>
          {functions.map((func) => (
            <Grid item xs={12} md={6} lg={4} key={func.id}>
              <FunctionCard func={func} />
            </Grid>
          ))}
        </Grid>
      )}
    </Box>
  )
}

export default Functions
