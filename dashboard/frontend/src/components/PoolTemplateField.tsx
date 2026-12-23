import { useEffect, useState } from 'react'
import { MenuItem, TextField } from '@mui/material'
import { getPoolTemplates, PoolTemplate } from '../services/api'

interface Props {
  value: string
  onChange: (template: string) => void
}

/** Chooses ready-made cases for a new pool. */
const PoolTemplateField: React.FC<Props> = ({ value, onChange }) => {
  const [templates, setTemplates] = useState<PoolTemplate[]>([])

  useEffect(() => {
    // Without the list a pool can still be created.
    getPoolTemplates().then(
      (found) => setTemplates(found ?? []),
      () => {},
    )
  }, [])

  const chosen = templates.find(({ name }) => name === value)
  return (
    <TextField
      select
      fullWidth
      margin="dense"
      label="Start with example cases"
      value={chosen ? value : ''}
      onChange={(event) => onChange(event.target.value)}
      helperText={
        chosen
          ? `${chosen.total_cases} cases: ${chosen.description}. ${chosen.advice}`
          : 'Adapt them to your function afterwards'
      }
      sx={{ mb: 2 }}
    >
      <MenuItem value="">None</MenuItem>
      {templates.map(({ name, title }) => (
        <MenuItem key={name} value={name}>
          {title}
        </MenuItem>
      ))}
    </TextField>
  )
}

export default PoolTemplateField
