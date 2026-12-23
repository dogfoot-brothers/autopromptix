import { useCallback, useState } from 'react'
import { Box, Button, TextField, Typography } from '@mui/material'
import { addComment, getComments } from '../services/api'
import { useAttempt, useLoad } from '../hooks'
import { useSession } from '../session'
import Time from './Time'
import { ErrorAlert } from './ui'

/** What the team says about a test run. */
const RunComments: React.FC<{ runId: string }> = ({ runId }) => {
  const load = useCallback(() => getComments(runId), [runId])
  const { data: comments, error: loadError, reload } = useLoad(load)
  const { error, attempt } = useAttempt()
  const { can } = useSession()
  const [text, setText] = useState('')

  const send = (event: React.FormEvent) => {
    event.preventDefault()
    attempt(async () => {
      await addComment(runId, text)
      setText('')
      await reload()
    })
  }

  return (
    <Box sx={{ mt: 3 }}>
      <Typography variant="subtitle2" component="h3" gutterBottom>
        Comments
      </Typography>
      <ErrorAlert message={error ?? loadError} />
      {comments?.map((comment) => (
        <Box key={comment.id} sx={{ mb: 1.5 }}>
          <Typography variant="caption" color="text.secondary">
            {comment.username ?? 'Without login'}, <Time value={comment.timestamp} />
          </Typography>
          <Typography sx={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>
            {comment.text}
          </Typography>
        </Box>
      ))}
      {comments?.length === 0 && (
        <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
          None yet.{can('member') && ' Note here what you found out about this run.'}
        </Typography>
      )}
      {can('member') && (
        <Box component="form" onSubmit={send} sx={{ display: 'flex', gap: 1 }}>
          <TextField
            label="Comment"
            value={text}
            onChange={(event) => setText(event.target.value)}
            size="small"
            multiline
            fullWidth
          />
          <Button type="submit" disabled={!text.trim()}>
            Send
          </Button>
        </Box>
      )}
    </Box>
  )
}

export default RunComments
