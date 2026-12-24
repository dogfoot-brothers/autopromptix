import { useState } from 'react'
import {
  Alert,
  Box,
  Button,
  Checkbox,
  FormControlLabel,
  FormGroup,
  TextField,
  Typography,
} from '@mui/material'
import {
  addWebhook,
  changePassword,
  createToken,
  deleteToken,
  deleteWebhook,
  getTokens,
  getWebhooks,
  testWebhook,
} from '../services/api'
import { formatTime } from '../format'
import { useAttempt, useLoad } from '../hooks'
import { useSession } from '../session'
import CopyButton from './CopyButton'
import { DataTable, ErrorAlert, PageHeader, PromptText, Section } from './ui'

/** A secret that the server shows only once. */
const Secret: React.FC<{ value: string | null; children: string }> = ({ value, children }) =>
  value && (
    <Alert severity="success" sx={{ my: 2 }}>
      {children}
      <PromptText>{value}</PromptText>
      <CopyButton text={value} color="inherit" sx={{ mt: 0.5 }} />
    </Alert>
  )

const Password: React.FC = () => {
  const { logOut } = useSession()
  const { error, attempt } = useAttempt()
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')

  const submit = (event: React.FormEvent) => {
    event.preventDefault()
    attempt(async () => {
      await changePassword(current, next)
      await logOut()
    })
  }

  return (
    <Section title="Password">
      <ErrorAlert message={error} />
      <Box
        component="form"
        onSubmit={submit}
        sx={{ display: 'flex', gap: 2, flexWrap: 'wrap', alignItems: 'flex-start' }}
      >
        <TextField
          size="small"
          type="password"
          label="Current password"
          value={current}
          onChange={(event) => setCurrent(event.target.value)}
          autoComplete="current-password"
          required
        />
        <TextField
          size="small"
          type="password"
          label="New password"
          value={next}
          onChange={(event) => setNext(event.target.value)}
          autoComplete="new-password"
          helperText="At least 10 characters. You log in again afterwards."
          required
        />
        <Button type="submit" variant="outlined">
          Change password
        </Button>
      </Box>
    </Section>
  )
}

const Tokens: React.FC = () => {
  const { data: tokens, error: loadError, reload } = useLoad(getTokens)
  const { error, attempt } = useAttempt()
  const [name, setName] = useState('')
  const [created, setCreated] = useState<string | null>(null)

  const create = (event: React.FormEvent) => {
    event.preventDefault()
    attempt(async () => {
      setCreated((await createToken(name)).token)
      setName('')
      await reload()
    })
  }

  return (
    <Section title="API tokens">
      <Typography variant="body2" color="text.secondary" gutterBottom>
        Scripts send one as <code>Authorization: Bearer ...</code> and can then do what you can.
      </Typography>
      <ErrorAlert message={error ?? loadError} />
      <DataTable
        label="API tokens"
        rows={tokens ?? []}
        empty={tokens ? 'You have no tokens.' : undefined}
        rowKey={(token) => String(token.id)}
        columns={[
          { label: 'Name', value: (token) => token.name },
          { label: 'Created', value: (token) => formatTime(token.created) },
          {
            label: '',
            align: 'right',
            value: (token) => (
              <Button
                size="small"
                color="error"
                aria-label={`Delete the token ${token.name}`}
                onClick={() => {
                  if (!window.confirm(`Delete ${token.name}? Scripts that use it stop working.`)) {
                    return
                  }
                  attempt(async () => {
                    await deleteToken(token.id)
                    await reload()
                  })
                }}
              >
                Delete
              </Button>
            ),
          },
        ]}
      />
      <Secret value={created}>Copy the token now. It is not shown again.</Secret>
      <Box
        component="form"
        onSubmit={create}
        sx={{ mt: 2, display: 'flex', flexWrap: 'wrap', gap: 2 }}
      >
        <TextField
          size="small"
          label="Name of the new token"
          sx={{ minWidth: 260 }}
          value={name}
          onChange={(event) => setName(event.target.value)}
          required
        />
        <Button type="submit" variant="outlined">
          Create token
        </Button>
      </Box>
    </Section>
  )
}

const Webhooks: React.FC = () => {
  const { data, error: loadError, reload } = useLoad(getWebhooks)
  const { error, attempt } = useAttempt()
  const [url, setUrl] = useState('')
  const [skipped, setSkipped] = useState<string[]>([])
  const [secret, setSecret] = useState<string | null>(null)

  const events = data?.events ?? []
  const chosen = events.filter((event) => !skipped.includes(event))
  const change = (action: () => Promise<unknown>) =>
    attempt(async () => {
      await action()
      await reload()
    })

  const add = (event: React.FormEvent) => {
    event.preventDefault()
    change(async () => {
      setSecret((await addWebhook(url, chosen)).secret)
      setUrl('')
    })
  }

  return (
    <Section title="Webhooks">
      <Typography variant="body2" color="text.secondary" gutterBottom>
        AutoPromptix sends events to these addresses, for example to a chat or an automation.
      </Typography>
      <ErrorAlert message={error ?? loadError} />
      <DataTable
        label="Webhooks"
        rows={data?.webhooks ?? []}
        empty={data ? 'There are no webhooks.' : undefined}
        rowKey={(hook) => String(hook.id)}
        columns={[
          { label: 'Address', longText: true, value: (hook) => hook.url },
          { label: 'Events', longText: true, value: (hook) => hook.events.join(', ') },
          { label: 'Last answer', value: (hook) => hook.last_status ?? 'none yet' },
          {
            label: '',
            align: 'right',
            value: (hook) => (
              <>
                <Button
                  size="small"
                  onClick={() => change(() => testWebhook(hook.id))}
                  aria-label={`Send test to ${hook.url}`}
                >
                  Send test
                </Button>
                <Button
                  size="small"
                  color="error"
                  aria-label={`Delete ${hook.url}`}
                  onClick={() => {
                    if (window.confirm(`Send no more events to ${hook.url}?`)) {
                      change(() => deleteWebhook(hook.id))
                    }
                  }}
                >
                  Delete
                </Button>
              </>
            ),
          },
        ]}
      />
      <Secret value={secret}>
        This secret signs the requests. Copy it now, it is not shown again.
      </Secret>
      <Box component="form" onSubmit={add} sx={{ mt: 2 }}>
        <TextField
          size="small"
          type="url"
          label="Address of the new webhook"
          value={url}
          onChange={(event) => setUrl(event.target.value)}
          fullWidth
          required
        />
        <FormGroup row sx={{ my: 1 }}>
          {events.map((event) => (
            <FormControlLabel
              key={event}
              label={event}
              control={
                <Checkbox
                  checked={chosen.includes(event)}
                  onChange={() =>
                    setSkipped((current) =>
                      current.includes(event)
                        ? current.filter((name) => name !== event)
                        : [...current, event],
                    )
                  }
                />
              }
            />
          ))}
        </FormGroup>
        <Button type="submit" variant="outlined" disabled={chosen.length === 0}>
          Add webhook
        </Button>
      </Box>
    </Section>
  )
}

const Settings: React.FC = () => {
  const { user, can } = useSession()
  return (
    <Box>
      <PageHeader title="Settings" subtitle="Your access, and what is connected to this server" />
      {user && <Password />}
      {user && <Tokens />}
      {can('admin') && <Webhooks />}
      {!user && (
        <Typography color="text.secondary">
          Passwords and API tokens appear here once the server has users.
        </Typography>
      )}
      {user && !can('admin') && (
        <Typography color="text.secondary">Webhooks are managed by an admin.</Typography>
      )}
    </Box>
  )
}

export default Settings
