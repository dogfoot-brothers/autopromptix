import { useState } from 'react'
import { Alert, Box, Button, MenuItem, TextField, Typography } from '@mui/material'
import { addUser, changeUser, getActivity, getUsers, removeUser, Role } from '../services/api'
import { formatTime } from '../format'
import { useAttempt, useLoad } from '../hooks'
import { useSession } from '../session'
import { useShowMore } from './ShowMore'
import Time from './Time'
import { DataTable, ErrorAlert, Loading, PageHeader, Section } from './ui'

const ROLES: Role[] = ['viewer', 'member', 'admin']

const MEANINGS =
  'A viewer sees everything. A member also runs tests and changes prompts and pools. An admin ' +
  'also manages users and webhooks.'

interface RoleSelectProps {
  label: string
  /** In a table, whose heading already says it: the label is only for screen readers. */
  hideLabel?: boolean
  role: Role
  onChange: (role: Role) => void
}

const RoleSelect: React.FC<RoleSelectProps> = ({
  label,
  hideLabel,
  role,
  onChange,
}) => (
  <TextField
    select
    size="small"
    label={hideLabel ? undefined : label}
    hiddenLabel={hideLabel}
    SelectProps={hideLabel ? { SelectDisplayProps: { 'aria-label': label } } : undefined}
    value={role}
    onChange={(event) => onChange(event.target.value as Role)}
    sx={{ minWidth: 120 }}
  >
    {ROLES.map((name) => (
      <MenuItem key={name} value={name}>
        {name}
      </MenuItem>
    ))}
  </TextField>
)

const Users: React.FC = () => {
  const { data: users, error: loadError, reload } = useLoad(getUsers)
  const { error, attempt } = useAttempt()
  const { user: me } = useSession()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [role, setRole] = useState<Role>('member')

  const change = (action: () => Promise<unknown>) =>
    attempt(async () => {
      await action()
      await reload()
    })

  const add = (event: React.FormEvent) => {
    event.preventDefault()
    change(async () => {
      await addUser(username, password, role)
      setUsername('')
      setPassword('')
    })
  }

  const remove = (name: string) => {
    if (window.confirm(`Remove ${name}? Their API tokens stop working.`)) {
      change(() => removeUser(name))
    }
  }

  return (
    <Section title="Users">
      <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
        {MEANINGS}
      </Typography>
      <ErrorAlert message={error ?? loadError} onRetry={error ? undefined : reload} />
      <DataTable
        label="Users"
        rows={users ?? []}
        rowKey={(user) => user.username}
        columns={[
          { label: 'Name', value: (user) => user.username },
          {
            label: 'Role',
            value: (user) => (
              <RoleSelect
                label={`Role of ${user.username}`}
                hideLabel
                role={user.role}
                onChange={(next) => change(() => changeUser(user.username, { role: next }))}
              />
            ),
          },
          { label: 'Since', value: (user) => formatTime(user.created) },
          {
            label: '',
            align: 'right',
            value: (user) =>
              user.username !== me?.username && (
                <Button
                  size="small"
                  color="error"
                  onClick={() => remove(user.username)}
                  aria-label={`Remove ${user.username}`}
                >
                  Remove
                </Button>
              ),
          },
        ]}
      />
      <Box
        component="form"
        onSubmit={add}
        sx={{ mt: 3, display: 'flex', gap: 2, flexWrap: 'wrap', alignItems: 'flex-start' }}
      >
        <TextField
          size="small"
          label="New user"
          value={username}
          onChange={(event) => setUsername(event.target.value)}
          autoComplete="off"
          required
        />
        <TextField
          size="small"
          type="password"
          label="First password"
          value={password}
          onChange={(event) => setPassword(event.target.value)}
          autoComplete="new-password"
          helperText="At least 10 characters"
          required
        />
        <RoleSelect label="Role" role={role} onChange={setRole} />
        <Button type="submit" variant="outlined">
          Add user
        </Button>
      </Box>
    </Section>
  )
}

const Team: React.FC = () => {
  const { data: activity, error, reload } = useLoad(getActivity)
  const { shown, button } = useShowMore(activity ?? [], 15, 'entries')
  const { user, can } = useSession()

  return (
    <Box>
      <PageHeader title="Team" subtitle="Who uses this server, and who did what" />
      {!user && (
        <Alert severity="info" sx={{ mb: 3 }}>
          This server has no login: everybody who can reach it may do everything. Add the first user
          on the server with <code>autopromptix user add NAME --role admin</code>.
        </Alert>
      )}
      {user && can('admin') && <Users />}
      <Section title="Activity">
        <ErrorAlert message={error} onRetry={reload} />
        {!activity && !error && <Loading />}
        {activity?.length === 0 && (
          <Typography color="text.secondary">
            Nothing yet. Test runs and changes of prompts, pools and users appear here.
          </Typography>
        )}
        {shown.length > 0 && (        <DataTable
            label="Activity"
            rows={shown}
            rowKey={(item) => String(item.id)}
            columns={[
              { label: 'Time', value: (item) => <Time value={item.timestamp} /> },
              { label: 'Who', value: (item) => item.username ?? '-' },
              { label: 'What', value: (item) => item.action.replace('.', ' ') },
              { label: 'Where', longText: true, value: (item) => item.target },
              { label: 'Details', longText: true, value: (item) => item.detail },
            ]}
          />
        )}
        {button}
      </Section>
    </Box>
  )
}

export default Team
