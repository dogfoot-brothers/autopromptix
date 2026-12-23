import { useState } from 'react'
import {
  Accordion,
  AccordionDetails,
  AccordionSummary,
  Box,
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  IconButton,
  TextField,
  Typography,
  useMediaQuery,
  useTheme,
} from '@mui/material'
import AddIcon from '@mui/icons-material/Add'
import DeleteIcon from '@mui/icons-material/Delete'
import ExpandMoreIcon from '@mui/icons-material/ExpandMore'
import { addPoolCase, createPool, getPoolDetails, NewTestCase, PoolDetails } from '../services/api'
import { formatValue } from '../format'
import { useAttempt } from '../hooks'
import { useSession } from '../session'
import { ErrorAlert, PromptText } from './ui'

const EMPTY_CASE: NewTestCase = { input: '', expected_output: '', description: '' }
const EMPTY_POOL = {
  name: '',
  description: '',
  category: 'general',
  test_cases: [] as NewTestCase[],
}

const CASE_FIELDS = [
  ['input', 'Input'],
  ['expected_output', 'Expected Output'],
  ['description', 'Description'],
] as const

/** Dialogs with long forms need the whole screen of a phone. */
const usePhone = () => useMediaQuery(useTheme().breakpoints.down('sm'))

const CaseFields: React.FC<{ value: NewTestCase; onChange: (value: NewTestCase) => void }> = ({
  value,
  onChange,
}) => (
  <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
    {CASE_FIELDS.map(([field, label]) => (
      <TextField
        key={field}
        label={label}
        multiline
        value={value[field]}
        onChange={(event) => onChange({ ...value, [field]: event.target.value })}
      />
    ))}
  </Box>
)

interface CreatePoolProps {
  open: boolean
  onClose: () => void
  /** Called after the pool was saved. */
  onSaved: () => void
}

export const CreatePoolDialog: React.FC<CreatePoolProps> = ({ open, onClose, onSaved }) => {
  const [pool, setPool] = useState(EMPTY_POOL)
  const { error, attempt } = useAttempt()
  const phone = usePhone()

  const setCases = (change: (cases: NewTestCase[]) => NewTestCase[]) =>
    setPool((current) => ({ ...current, test_cases: change(current.test_cases) }))

  const field = (name: 'name' | 'description' | 'category') => ({
    margin: 'dense' as const,
    fullWidth: true,
    value: pool[name],
    onChange: (event: React.ChangeEvent<HTMLInputElement>) =>
      setPool({ ...pool, [name]: event.target.value }),
    sx: { mb: 2 },
  })

  const create = () =>
    attempt(async () => {
      await createPool(pool)
      setPool(EMPTY_POOL)
      onClose()
      onSaved()
    })

  return (
    <Dialog open={open} onClose={onClose} maxWidth="md" fullWidth fullScreen={phone}>
      <DialogTitle>Create New Test Pool</DialogTitle>
      <DialogContent>
        <TextField
          autoFocus
          label="Pool Name"
          helperText="Used by the function with the same name, or by test_data_pool"
          {...field('name')}
        />
        <TextField label="Description" multiline rows={2} {...field('description')} />
        <TextField label="Category" {...field('category')} />

        <Box display="flex" alignItems="center" justifyContent="space-between" mb={2}>
          <Typography variant="h6" component="h3">
            Test Cases
          </Typography>
          <Button
            startIcon={<AddIcon />}
            onClick={() => setCases((cases) => [...cases, EMPTY_CASE])}
          >
            Add Test Case
          </Button>
        </Box>

        {pool.test_cases.map((testCase, index) => (
          <Accordion key={index} defaultExpanded>
            <AccordionSummary expandIcon={<ExpandMoreIcon />}>
              <Box display="flex" alignItems="center" justifyContent="space-between" width="100%">
                <Typography>{testCase.input || `Test Case ${index + 1}`}</Typography>
                <IconButton
                  size="small"
                  aria-label={`Remove test case ${index + 1}`}
                  onClick={(event) => {
                    event.stopPropagation()
                    setCases((cases) => cases.filter((_, i) => i !== index))
                  }}
                  color="error"
                >
                  <DeleteIcon />
                </IconButton>
              </Box>
            </AccordionSummary>
            <AccordionDetails>
              <CaseFields
                value={testCase}
                onChange={(value) =>
                  setCases((cases) => cases.map((old, i) => (i === index ? value : old)))
                }
              />
            </AccordionDetails>
          </Accordion>
        ))}
        <ErrorAlert message={error} />
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cancel</Button>
        <Button onClick={create} variant="contained" disabled={!pool.name.trim()}>
          Create Pool
        </Button>
      </DialogActions>
    </Dialog>
  )
}

interface PoolDetailsProps {
  pool: PoolDetails
  onClose: () => void
  /** Called with the new state of the pool after a case was added. */
  onChanged: (pool: PoolDetails) => void
}

export const PoolDetailsDialog: React.FC<PoolDetailsProps> = ({ pool, onClose, onChanged }) => {
  const [newCase, setNewCase] = useState(EMPTY_CASE)
  const { error, attempt } = useAttempt()
  const { can } = useSession()
  const phone = usePhone()

  const addCase = () =>
    attempt(async () => {
      await addPoolCase(pool.name, newCase)
      setNewCase(EMPTY_CASE)
      onChanged(await getPoolDetails(pool.name))
    })

  return (
    <Dialog open onClose={onClose} maxWidth="md" fullWidth fullScreen={phone}>
      <DialogTitle>{pool.name} - Test Cases</DialogTitle>
      <DialogContent>
        <Typography color="text.secondary" paragraph>
          {pool.description}
        </Typography>

        {pool.test_cases.length === 0 && (
          <Typography color="text.secondary">This pool has no cases yet.</Typography>
        )}
        {pool.test_cases.map((testCase) => (
          <Accordion key={testCase.id}>
            <AccordionSummary expandIcon={<ExpandMoreIcon />}>
              <Typography sx={{ overflowWrap: 'anywhere' }}>
                {testCase.description || `Test Case ${testCase.id}`}
              </Typography>
            </AccordionSummary>
            <AccordionDetails>
              <Typography variant="subtitle2" gutterBottom>
                Input
              </Typography>
              <PromptText>{formatValue(testCase.input)}</PromptText>
              <Typography variant="subtitle2" gutterBottom sx={{ mt: 2 }}>
                Expected Output
              </Typography>
              <PromptText>{formatValue(testCase.expected_output)}</PromptText>
            </AccordionDetails>
          </Accordion>
        ))}

        {can('member') && (
          <>
            <Typography variant="h6" component="h3" sx={{ mt: 3, mb: 2 }}>
              Add a test case
            </Typography>
            <CaseFields value={newCase} onChange={setNewCase} />
            <Box sx={{ my: 2 }}>
              <Button
                variant="outlined"
                startIcon={<AddIcon />}
                onClick={addCase}
                disabled={!newCase.input.trim()}
              >
                Add
              </Button>
            </Box>
          </>
        )}
        <ErrorAlert message={error} />
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Close</Button>
      </DialogActions>
    </Dialog>
  )
}
