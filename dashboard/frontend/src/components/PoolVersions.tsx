import { useCallback, useEffect, useState } from 'react'
import { Box, Button, Chip, Typography } from '@mui/material'
import {
  comparePoolVersions,
  getPoolVersions,
  PoolDetails,
  PoolDifference,
  restorePoolVersion,
} from '../services/api'
import { formatIsoTime, shortValue } from '../format'
import { useAttempt, useLoad } from '../hooks'
import { CASE_TYPES } from './poolLabels'
import { Column, DataTable, ErrorAlert, Loading } from './ui'

interface Change {
  key: string
  id: string
  what: string
  before: unknown
  after: unknown
}

const label = (field: string, value: unknown) =>
  field === 'type' ? CASE_TYPES[value as keyof typeof CASE_TYPES] : value

const toRows = (difference: PoolDifference): Change[] => [
  ...Object.entries(difference.details).map(([name, { before, after }]) => ({
    key: `pool ${name}`,
    id: 'Pool',
    what: name,
    before,
    after,
  })),
  ...difference.added.map((item) => ({
    key: `added ${item.id}`,
    id: item.id,
    what: 'added',
    before: null,
    after: item.input,
  })),
  ...difference.removed.map((item) => ({
    key: `removed ${item.id}`,
    id: item.id,
    what: 'deleted',
    before: item.input,
    after: null,
  })),
  ...difference.changed.flatMap(({ id, fields, before, after }) =>
    fields.map((field) => ({
      key: `changed ${id} ${field}`,
      id,
      what: field.replace('_', ' '),
      before: label(field, before[field]),
      after: label(field, after[field]),
    })),
  ),
]

const COLUMNS: Column<Change>[] = [
  { label: 'Case', value: (change) => change.id },
  { label: 'What', value: (change) => change.what },
  { label: 'Before', longText: true, value: (change) => shortValue(change.before) },
  { label: 'After', longText: true, value: (change) => shortValue(change.after) },
]

interface Props {
  pool: PoolDetails
  editable: boolean
  reload: () => Promise<void>
}

/** Every version of a pool, what changed in it, and the way back. */
const PoolVersions: React.FC<Props> = ({ pool, editable, reload }) => {
  const load = useCallback(() => getPoolVersions(pool.name), [pool.name])
  const { data, error: loadError, reload: reloadVersions } = useLoad(load)
  const { error, attempt } = useAttempt()
  const [open, setOpen] = useState<{ version: number; rows: Change[] } | null>(null)

  useEffect(() => {
    reloadVersions()
  }, [reloadVersions, pool.version])

  const compare = (from: number, to: number) =>
    attempt(async () => {
      const rows = toRows(await comparePoolVersions(pool.name, from, to))
      setOpen({ version: to, rows })
    })

  const restore = (version: number) => {
    if (!window.confirm(`Go back to version ${version}? The present state stays in this list.`))
      return
    attempt(async () => {
      try {
        await restorePoolVersion(pool.name, version, pool.version)
      } finally {
        await reload()
      }
    })
  }

  if (!data) return loadError ? <ErrorAlert message={loadError} /> : <Loading />
  return (
    <Box>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>
        Every change makes a version, and test runs record which one they used.
      </Typography>
      <ErrorAlert message={error ?? loadError} />
      {data.versions.map((item, index) => {
        const older = data.versions[index + 1]
        const current = item.version === data.current
        return (
          <Box
            key={item.version}
            sx={{ py: 1.5, borderBottom: '1px solid', borderColor: 'divider' }}
          >
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
              <Typography sx={{ fontWeight: 600 }}>Version {item.version}</Typography>
              {current && (
                <Chip
                  size="small"
                  color="primary"
                  label={data.modified ? 'Now, edited by hand since' : 'Now'}
                />
              )}
              <Typography
                variant="body2"
                color="text.secondary"
                sx={{ flexGrow: 1, overflowWrap: 'anywhere' }}
              >
                {[
                  formatIsoTime(item.created),
                  `${item.total_cases} cases`,
                  item.author,
                  item.note,
                ]
                  .filter(Boolean)
                  .join(', ')}
              </Typography>
              {older && (
                <Button size="small" onClick={() => compare(older.version, item.version)}>
                  Changes
                </Button>
              )}
              {editable && (!current || data.modified) && (
                <Button size="small" onClick={() => restore(item.version)}>
                  Restore
                </Button>
              )}
            </Box>
            {open?.version === item.version &&
              (open.rows.length ? (
                <DataTable
                  label={`Changes in version ${item.version}`}
                  rows={open.rows}
                  rowKey={({ key }) => key}
                  columns={COLUMNS}
                />
              ) : (
                <Typography variant="body2">No difference</Typography>
              ))}
          </Box>
        )
      })}
    </Box>
  )
}

export default PoolVersions
