import { useCallback, useState } from 'react'
import { useParams } from 'react-router-dom'
import { Alert, Box, Button, Card, CardContent, Chip, Tab, Tabs } from '@mui/material'
import EditIcon from '@mui/icons-material/Edit'
import StorageIcon from '@mui/icons-material/Storage'
import UploadIcon from '@mui/icons-material/UploadFile'
import { getPoolDetails } from '../services/api'
import { useLoad } from '../hooks'
import { useSession } from '../session'
import PoolCases from './PoolCases'
import { ExportButton, ImportDialog, PoolDetailsForm } from './PoolFileDialogs'
import {
  CasesFromCalls,
  ClassifyCases,
  GenerateCases,
  PrioritizeCases,
} from './PoolProposals'
import PoolQuality from './PoolQuality'
import PoolVersions from './PoolVersions'
import { ErrorAlert, Loading, PageHeader } from './ui'

/** One test data pool: its cases, their quality, proposals for more, and its versions. */
const PoolPage: React.FC = () => {
  const { name = '' } = useParams()
  const load = useCallback(() => getPoolDetails(name), [name])
  const { data: pool, error, reload } = useLoad(load)
  const { can } = useSession()
  const [tab, setTab] = useState('cases')
  const [dialog, setDialog] = useState<'details' | 'import' | null>(null)

  if (!pool) return error ? <ErrorAlert message={error} onRetry={reload} /> : <Loading />

  const editable = can('member')
  const close = () => setDialog(null)

  return (
    <Box>
      <PageHeader title={pool.name} subtitle={pool.description} icon={StorageIcon} />
      <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1, alignItems: 'center', mb: 2 }}>
        <Chip label={pool.category} size="small" color="primary" variant="outlined" />
        <Chip label={`Version ${pool.version}`} size="small" />
        <Box sx={{ flexGrow: 1 }} />
        {editable && (
          <>
            <Button startIcon={<EditIcon />} onClick={() => setDialog('details')}>
              Edit details
            </Button>
            <Button startIcon={<UploadIcon />} onClick={() => setDialog('import')}>
              Import
            </Button>
          </>
        )}
        <ExportButton name={pool.name} />
      </Box>
      <ErrorAlert message={error} />
      {pool.modified && (
        <Alert severity="info" sx={{ mb: 2 }}>
          The file of this pool was edited outside AutoPromptix since version {pool.version}. The
          next change here also keeps that state as a version.
        </Alert>
      )}

      <Card>
        <Tabs
          value={tab}
          onChange={(_, value) => setTab(value)}
          variant="scrollable"
          allowScrollButtonsMobile
          aria-label="Parts of the pool"
          sx={{ borderBottom: 1, borderColor: 'divider' }}
        >
          <Tab value="cases" label="Cases" />
          <Tab value="quality" label="Quality" />
          {editable && <Tab value="generate" label="Generate" />}
          {editable && <Tab value="calls" label="From calls" />}
          {editable && <Tab value="classify" label="Classify" />}
          {editable && <Tab value="priorities" label="Priorities" />}
          <Tab value="versions" label="Versions" />
        </Tabs>
        <CardContent sx={{ p: { xs: 2, sm: 3 } }}>
          {tab === 'cases' && <PoolCases pool={pool} editable={editable} reload={reload} />}
          {/* The key makes them load again for every version. */}
          {tab === 'quality' && (
            <PoolQuality key={pool.version} pool={pool} editable={editable} />
          )}
          {tab === 'generate' && <GenerateCases pool={pool} reload={reload} />}
          {tab === 'calls' && <CasesFromCalls pool={pool} reload={reload} />}
          {tab === 'classify' && <ClassifyCases pool={pool} reload={reload} />}
          {tab === 'priorities' && <PrioritizeCases pool={pool} reload={reload} />}
          {tab === 'versions' && (
            <PoolVersions key={pool.version} pool={pool} editable={editable} reload={reload} />
          )}
        </CardContent>
      </Card>

      {dialog === 'details' && <PoolDetailsForm pool={pool} onClose={close} reload={reload} />}
      {dialog === 'import' && <ImportDialog pool={pool} onClose={close} reload={reload} />}
    </Box>
  )
}

export default PoolPage
