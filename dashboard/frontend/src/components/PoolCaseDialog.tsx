import { useState } from 'react'
import {
  Box,
  Button,
  Checkbox,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  FormControlLabel,
  MenuItem,
  TextField,
} from '@mui/material'
import { CaseFields, CaseType, Priority } from '../services/api'
import { useAttempt } from '../hooks'
import { CASE_TYPES, PRIORITIES } from './poolLabels'
import { ErrorAlert } from './ui'

/** Text as it is, everything else as JSON. */
interface Value {
  text: string
  json: boolean
}

const toValue = (value: unknown): Value =>
  value === null || value === undefined
    ? { text: '', json: false }
    : typeof value === 'string'
      ? { text: value, json: false }
      : { text: JSON.stringify(value, null, 2), json: true }

const fromValue = ({ text, json }: Value, label: string): unknown => {
  if (!json) return text
  try {
    return JSON.parse(text)
  } catch (error) {
    throw new Error(`${label} is not valid JSON: ${(error as Error).message}`)
  }
}

const ValueField: React.FC<{
  label: string
  helperText?: string
  value: Value
  onChange: (value: Value) => void
}> = ({ label, helperText, value, onChange }) => (
  <Box>
    <TextField
      label={label}
      helperText={helperText}
      multiline
      fullWidth
      minRows={2}
      maxRows={14}
      value={value.text}
      onChange={(event) => onChange({ ...value, text: event.target.value })}
    />
    <FormControlLabel
      control={
        <Checkbox
          size="small"
          checked={value.json}
          onChange={(event) => onChange({ ...value, json: event.target.checked })}
        />
      }
      label={`${label} is JSON, for example a number or an object`}
      slotProps={{ typography: { variant: 'body2' } }}
    />
  </Box>
)

interface Props {
  title: string
  /** The case to start from. Missing fields are empty. */
  initial: Partial<CaseFields>
  readOnly?: boolean
  onClose: () => void
  /** Saves the case. If that fails, the dialog stays open and shows why. */
  onSave: (fields: CaseFields) => Promise<void>
}

const PoolCaseDialog: React.FC<Props> = ({ title, initial, readOnly, onClose, onSave }) => {
  const [input, setInput] = useState(() => toValue(initial.input))
  const [expected, setExpected] = useState(() => toValue(initial.expected_output))
  const [description, setDescription] = useState(initial.description ?? '')
  const [category, setCategory] = useState(initial.category ?? '')
  const [tags, setTags] = useState((initial.tags ?? []).join(', '))
  const [type, setType] = useState<CaseType>(initial.type ?? 'test_cases')
  const [priority, setPriority] = useState<Priority>(initial.priority ?? 'normal')
  const [weight, setWeight] = useState(String(initial.weight ?? 1))
  const [busy, setBusy] = useState(false)
  const { error, attempt } = useAttempt()

  const save = async (event: React.FormEvent) => {
    event.preventDefault()
    setBusy(true)
    await attempt(async () => {
      await onSave({
        input: fromValue(input, 'Input'),
        // Empty means that nothing is expected.
        expected_output: expected.text === '' ? null : fromValue(expected, 'Expected output'),
        description,
        category: category.trim(),
        tags: tags
          .split(',')
          .map((tag) => tag.trim())
          .filter(Boolean),
        type,
        priority,
        weight: Number(weight),
      })
      onClose()
    })
    setBusy(false)
  }

  return (
    <Dialog open onClose={onClose} maxWidth="md" fullWidth>
      <form onSubmit={save}>
        <DialogTitle sx={{ overflowWrap: 'anywhere' }}>{title}</DialogTitle>
        <DialogContent>
          <Box
            component="fieldset"
            disabled={readOnly}
            sx={{ display: 'grid', gap: 2, border: 0, m: 0, p: 0, pt: 1, minWidth: 0 }}
          >
            <ValueField label="Input" value={input} onChange={setInput} />
            <ValueField
              label="Expected output"
              helperText="Leave it empty if nothing is expected"
              value={expected}
              onChange={setExpected}
            />
            <TextField
              label="Description"
              value={description}
              onChange={(event) => setDescription(event.target.value)}
            />
            <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { sm: '1fr 1fr' } }}>
              <TextField
                select
                label="Kind"
                value={type}
                onChange={(event) => setType(event.target.value as CaseType)}
              >
                {Object.entries(CASE_TYPES).map(([value, label]) => (
                  <MenuItem key={value} value={value}>
                    {label}
                  </MenuItem>
                ))}
              </TextField>
              <TextField
                select
                label="Priority"
                helperText="High ones run first. It does not change the score."
                value={priority}
                onChange={(event) => setPriority(event.target.value as Priority)}
              >
                {PRIORITIES.map((value) => (
                  <MenuItem key={value} value={value}>
                    {value}
                  </MenuItem>
                ))}
              </TextField>
              <TextField
                label="Weight"
                type="number"
                helperText="2 counts twice as much in the score as 1"
                inputProps={{ min: 0, step: 'any' }}
                value={weight}
                onChange={(event) => setWeight(event.target.value)}
              />
              <TextField
                label="Category"
                value={category}
                onChange={(event) => setCategory(event.target.value)}
              />
            </Box>
            <TextField
              label="Tags"
              helperText="Separated by commas"
              value={tags}
              onChange={(event) => setTags(event.target.value)}
            />
          </Box>
          <Box sx={{ mt: 2 }}>
            <ErrorAlert message={error} />
          </Box>
        </DialogContent>
        <DialogActions>
          <Button onClick={onClose}>{readOnly ? 'Close' : 'Cancel'}</Button>
          {!readOnly && (
            <Button type="submit" variant="contained" disabled={busy || !input.text.trim()}>
              Save
            </Button>
          )}
        </DialogActions>
      </form>
    </Dialog>
  )
}

export default PoolCaseDialog
