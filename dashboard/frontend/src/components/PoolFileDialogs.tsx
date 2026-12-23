import { useState } from 'react'
import {
  Alert,
  Box,
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  FormControlLabel,
  Checkbox,
  Menu,
  MenuItem,
  TextField,
  Typography,
} from '@mui/material'
import DownloadIcon from '@mui/icons-material/Download'
import UploadIcon from '@mui/icons-material/UploadFile'
import { changePool, importPool, PoolDetails, poolExportUrl } from '../services/api'
import { useAttempt } from '../hooks'
import { ErrorAlert } from './ui'

const FORMATS = [
  ['json', 'JSON, the complete pool'],
  ['csv', 'CSV, for spreadsheets'],
  ['jsonl', 'JSON Lines'],
  ['yaml', 'YAML'],
] as const

export const ExportButton: React.FC<{ name: string }> = ({ name }) => {
  const [anchor, setAnchor] = useState<HTMLElement | null>(null)
  return (
    <>
      <Button
        startIcon={<DownloadIcon />}
        aria-haspopup="menu"
        onClick={(event) => setAnchor(event.currentTarget)}
      >
        Export
      </Button>
      <Menu anchorEl={anchor} open={Boolean(anchor)} onClose={() => setAnchor(null)}>
        {FORMATS.map(([format, label]) => (
          <MenuItem
            key={format}
            component="a"
            href={poolExportUrl(name, format)}
            download
            onClick={() => setAnchor(null)}
          >
            {label}
          </MenuItem>
        ))}
      </Menu>
    </>
  )
}

interface DialogProps {
  pool: PoolDetails
  onClose: () => void
  reload: () => Promise<void>
}

export const ImportDialog: React.FC<DialogProps> = ({ pool, onClose, reload }) => {
  const [file, setFile] = useState<File | null>(null)
  const [replace, setReplace] = useState(false)
  const [result, setResult] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const { error, attempt } = useAttempt()

  const load = async (event: React.FormEvent) => {
    event.preventDefault()
    if (!file) return
    setBusy(true)
    setResult(null)
    await attempt(async () => {
      const format = file.name.split('.').pop()?.toLowerCase() ?? ''
      const { added, updated, unchanged } = await importPool(pool.name, {
        content: await file.text(),
        format,
        replace,
      })
      setResult(`${added} added, ${updated} updated, ${unchanged} unchanged.`)
      await reload()
    })
    setBusy(false)
  }

  return (
    <Dialog open onClose={onClose} maxWidth="sm" fullWidth>
      <form onSubmit={load}>
        <DialogTitle>Import test cases</DialogTitle>
        <DialogContent>
          <Typography variant="body2" sx={{ mb: 2 }}>
            A CSV, JSON, JSON Lines or YAML file. A case with the id of an existing one takes its
            place, the others are added.
          </Typography>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 2, flexWrap: 'wrap' }}>
            <Button component="label" variant="outlined" startIcon={<UploadIcon />}>
              Choose file
              <input
                type="file"
                hidden
                aria-label="File with test cases"
                accept=".csv,.json,.jsonl,.yaml,.yml"
                onChange={(event) => setFile(event.target.files?.[0] ?? null)}
              />
            </Button>
            <Typography sx={{ overflowWrap: 'anywhere' }}>{file?.name ?? 'No file'}</Typography>
          </Box>
          <FormControlLabel
            sx={{ my: 1 }}
            control={
              <Checkbox checked={replace} onChange={(event) => setReplace(event.target.checked)} />
            }
            label="Delete the cases that are not in the file"
          />
          <ErrorAlert message={error} />
          {result && <Alert severity="success">{result}</Alert>}
        </DialogContent>
        <DialogActions>
          <Button onClick={onClose}>Close</Button>
          <Button type="submit" variant="contained" disabled={!file || busy}>
            Import
          </Button>
        </DialogActions>
      </form>
    </Dialog>
  )
}

export const PoolDetailsForm: React.FC<DialogProps> = ({ pool, onClose, reload }) => {
  // The version on the screen when the dialog was opened.
  const [version] = useState(pool.version)
  const [description, setDescription] = useState(pool.description)
  const [category, setCategory] = useState(pool.category)
  const { error, attempt } = useAttempt()

  const save = (event: React.FormEvent) => {
    event.preventDefault()
    attempt(async () => {
      try {
        await changePool(pool.name, { description, category, base_version: version })
      } finally {
        await reload()
      }
      onClose()
    })
  }

  return (
    <Dialog open onClose={onClose} maxWidth="sm" fullWidth>
      <form onSubmit={save}>
        <DialogTitle>Edit details</DialogTitle>
        <DialogContent>
          <TextField
            label="Description"
            multiline
            fullWidth
            margin="dense"
            value={description}
            onChange={(event) => setDescription(event.target.value)}
          />
          <TextField
            label="Category"
            fullWidth
            margin="dense"
            value={category}
            onChange={(event) => setCategory(event.target.value)}
            sx={{ mb: 2 }}
          />
          <ErrorAlert message={error} />
        </DialogContent>
        <DialogActions>
          <Button onClick={onClose}>Cancel</Button>
          <Button type="submit" variant="contained">
            Save
          </Button>
        </DialogActions>
      </form>
    </Dialog>
  )
}
