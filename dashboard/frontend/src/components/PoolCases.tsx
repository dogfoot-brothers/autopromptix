import { useState } from 'react'
import { Box, Button, Chip, IconButton, MenuItem, TextField, Typography } from '@mui/material'
import AddIcon from '@mui/icons-material/Add'
import DeleteIcon from '@mui/icons-material/Delete'
import EditIcon from '@mui/icons-material/Edit'
import VisibilityIcon from '@mui/icons-material/Visibility'
import { CaseFields, changePoolCases, PoolDetails, TestCase } from '../services/api'
import { formatValue, shortValue } from '../format'
import { useAttempt } from '../hooks'
import PoolCaseDialog from './PoolCaseDialog'
import { CASE_TYPES, PRIORITIES } from './poolLabels'
import { Column, DataTable, ErrorAlert } from './ui'

/** More rows appear on demand, since long tables are slow. */
const PAGE = 50

/** The properties of a case that are not its input or output. */
export const CaseLabels: React.FC<{ value: Partial<CaseFields> }> = ({ value }) => (
  <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.5, minWidth: 130 }}>
    {value.type && <Chip size="small" label={CASE_TYPES[value.type]} />}
    {value.priority !== 'normal' && value.priority && (
      <Chip
        size="small"
        label={`${value.priority} priority`}
        color={value.priority === 'high' ? 'primary' : 'default'}
        variant="outlined"
      />
    )}
    {value.weight !== undefined && value.weight !== 1 && (
      <Chip size="small" label={`weight ${value.weight}`} variant="outlined" />
    )}
    {value.category && <Chip size="small" label={value.category} color="secondary" />}
    {value.tags?.map((tag) => <Chip key={tag} size="small" label={`#${tag}`} variant="outlined" />)}
  </Box>
)

export const CASE_COLUMNS: Column<Partial<CaseFields>>[] = [
  { label: 'Input', longText: true, value: (item) => shortValue(item.input) },
  { label: 'Expected', longText: true, value: (item) => shortValue(item.expected_output) },
  { label: 'Tests', value: (item) => item.description || '-' },
  { label: 'Properties', value: (item) => <CaseLabels value={item} /> },
]

interface Props {
  pool: PoolDetails
  editable: boolean
  /** Loads the pool again. */
  reload: () => Promise<void>
}

/** The cases of a pool: search, add, edit, delete. */
const PoolCases: React.FC<Props> = ({ pool, editable, reload }) => {
  const [search, setSearch] = useState('')
  const [priority, setPriority] = useState('')
  const [shown, setShown] = useState(PAGE)
  // The version belongs to the case on the screen: the pool can be loaded again meanwhile.
  const [open, setOpen] = useState<{ item: TestCase | null; version: number } | null>(null)
  const { error, attempt } = useAttempt()

  const wanted = search.trim().toLowerCase()
  const cases = pool.test_cases.filter(
    (item) =>
      (!priority || item.priority === priority) &&
      [item.id, item.input, item.expected_output, item.description, item.category, item.tags]
        .map(formatValue)
        .join('\n')
        .toLowerCase()
        .includes(wanted),
  )

  const save = async (fields: CaseFields) => {
    if (!open) return
    const { item, version } = open
    try {
      await changePoolCases(pool.name, {
        base_version: version,
        ...(item
          ? { update: [{ id: item.id, ...fields }], note: `Changed ${item.id}` }
          : { add: [fields] }),
      })
    } finally {
      // Also after a conflict, so that the newer state is there when the dialog is closed.
      await reload()
    }
  }

  const remove = (item: TestCase) => {
    if (!window.confirm(`Delete the test case "${item.id}"? An older version can be restored.`))
      return
    attempt(async () => {
      try {
        await changePoolCases(pool.name, { remove: [item.id], base_version: pool.version })
      } finally {
        await reload()
      }
    })
  }

  return (
    <Box>
      <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 2, mb: 2, alignItems: 'center' }}>
        <TextField
          size="small"
          label="Search"
          value={search}
          onChange={(event) => setSearch(event.target.value)}
          sx={{ flexGrow: 1, maxWidth: 360 }}
        />
        <TextField
          select
          size="small"
          label="Priority"
          value={priority}
          onChange={(event) => setPriority(event.target.value)}
          sx={{ minWidth: 120 }}
        >
          <MenuItem value="">All</MenuItem>
          {PRIORITIES.map((value) => (
            <MenuItem key={value} value={value}>
              {value}
            </MenuItem>
          ))}
        </TextField>
        <Typography variant="body2" color="text.secondary" sx={{ flexGrow: 1 }}>
          {cases.length} of {pool.test_cases.length} cases
        </Typography>
        {editable && (
          <Button
            variant="contained"
            startIcon={<AddIcon />}
            onClick={() => setOpen({ item: null, version: pool.version })}
          >
            Add case
          </Button>
        )}
      </Box>
      <ErrorAlert message={error} />

      {cases.length === 0 ? (
        <Typography color="text.secondary" sx={{ py: 3 }}>
          {pool.test_cases.length ? 'No case matches.' : 'This pool has no cases yet.'}
        </Typography>
      ) : (
        <DataTable<TestCase>
          label="Test cases"
          rows={cases.slice(0, shown)}
          rowKey={(item) => item.id}
          columns={[
            // The quality check and test reports name cases by their id.
            { label: 'Case', longText: true, value: (item) => item.id },
            ...CASE_COLUMNS,
            {
              label: 'Actions',
              value: (item) => (
                <Box sx={{ display: 'flex' }}>
                  <IconButton
                    size="small"
                    aria-label={`${editable ? 'Edit' : 'Show'} ${item.id}`}
                    onClick={() => setOpen({ item, version: pool.version })}
                  >
                    {editable ? (
                      <EditIcon fontSize="small" />
                    ) : (
                      <VisibilityIcon fontSize="small" />
                    )}
                  </IconButton>
                  {editable && (
                    <IconButton
                      size="small"
                      color="error"
                      aria-label={`Delete ${item.id}`}
                      onClick={() => remove(item)}
                    >
                      <DeleteIcon fontSize="small" />
                    </IconButton>
                  )}
                </Box>
              ),
            },
          ]}
        />
      )}
      {cases.length > shown && (
        <Button onClick={() => setShown(shown + PAGE)} sx={{ mt: 1 }}>
          Show more
        </Button>
      )}

      {open && (
        <PoolCaseDialog
          title={open.item ? `Test case ${open.item.id}` : 'New test case'}
          initial={open.item ?? {}}
          readOnly={!editable}
          onClose={() => setOpen(null)}
          onSave={save}
        />
      )}
    </Box>
  )
}

export default PoolCases
