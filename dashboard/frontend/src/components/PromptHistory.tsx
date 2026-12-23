import { useCallback, useState } from 'react'
import { Box, Button, Chip, TextField, Typography } from '@mui/material'
import { comparePrompts, getPrompts, PromptVersion, RunReport, savePrompt, testPrompt } from '../services/api'
import { formatScore, formatTime } from '../format'
import { useAttempt, useLoad } from '../hooks'
import { useSession } from '../session'
import { ErrorAlert, PromptText, Section } from './ui'

const SOURCES: Record<string, string> = {
  code: 'from the code',
  run: 'found by a test',
  user: 'saved by hand',
}

interface Props {
  functionId: string
  /** Whether the server can run the function. */
  runnable: boolean
  onTested: (report: RunReport) => Promise<void>
  onSaved: () => void
}

/** Every prompt the function had or could have, newest first. */
const PromptHistory: React.FC<Props> = ({ functionId, runnable, onTested, onSaved }) => {
  const load = useCallback(() => getPrompts(functionId), [functionId])
  const { data: versions, error: loadError, reload } = useLoad(load)
  const { error, attempt } = useAttempt()
  const { can } = useSession()
  const [open, setOpen] = useState<{ version: number; text: string } | null>(null)
  const [draft, setDraft] = useState('')
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)

  const work = async (action: () => Promise<void>) => {
    setBusy(true)
    await attempt(action)
    setBusy(false)
  }

  const show = (item: PromptVersion) => setOpen({ version: item.version, text: item.prompt })

  const compare = (item: PromptVersion) =>
    attempt(async () => {
      const { diff } = await comparePrompts(functionId, item.version - 1, item.version)
      setOpen({ version: item.version, text: diff || 'No difference' })
    })

  const test = (item: PromptVersion) =>
    work(async () => {
      await onTested(await testPrompt(functionId, item.version))
      await reload()
    })

  const save = (event: React.FormEvent) => {
    event.preventDefault()
    work(async () => {
      await savePrompt(functionId, draft, note)
      setDraft('')
      setNote('')
      onSaved()
      await reload()
    })
  }

  return (
    <Section title="Prompt history">
      <ErrorAlert message={error ?? loadError} />
      {versions?.length === 0 && (
        <Typography color="text.secondary">Test runs add their prompts here.</Typography>
      )}
      {versions?.map((item) => (
        <Box key={item.version} sx={{ py: 1.5, borderBottom: '1px solid', borderColor: 'divider' }}>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
            <Typography sx={{ fontWeight: 600 }}>Version {item.version}</Typography>
            <Chip
              size="small"
              label={item.score === null ? 'Not measured' : `Score ${formatScore(item.score)}`}
            />
            <Typography variant="body2" color="text.secondary" sx={{ flexGrow: 1 }}>
              {[
                formatTime(item.timestamp),
                SOURCES[item.source] ?? item.source,
                item.username,
                item.note,
              ]
                .filter(Boolean)
                .join(', ')}
            </Typography>
            <Button size="small" onClick={() => show(item)}>
              Show
            </Button>
            {item.version > 1 && (
              <Button size="small" onClick={() => compare(item)}>
                Changes
              </Button>
            )}
            {runnable && can('member') && (
              <Button size="small" onClick={() => test(item)} disabled={busy}>
                Test
              </Button>
            )}
          </Box>
          {open?.version === item.version && (
            <Box sx={{ mt: 1 }}>
              <PromptText>{open.text}</PromptText>
            </Box>
          )}
        </Box>
      ))}
      {can('member') && (
        <Box component="form" onSubmit={save} sx={{ mt: 2, display: 'grid', gap: 2 }}>
          <TextField
            label="New prompt"
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            multiline
            minRows={2}
            helperText="It is saved here and can be tested. Your code stays as it is."
          />
          <TextField
            label="Note"
            value={note}
            onChange={(event) => setNote(event.target.value)}
            size="small"
          />
          <Box>
            <Button type="submit" variant="outlined" disabled={busy || !draft.trim()}>
              Save prompt
            </Button>
          </Box>
        </Box>
      )}
    </Section>
  )
}

export default PromptHistory
