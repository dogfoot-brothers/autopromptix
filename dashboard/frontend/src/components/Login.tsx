import { useEffect, useState } from 'react'
import { Box, Button, Card, CardContent, TextField, Typography } from '@mui/material'
import RocketIcon from '@mui/icons-material/RocketLaunch'
import { login } from '../services/api'
import { useAttempt } from '../hooks'
import { ErrorAlert } from './ui'

const Login: React.FC<{ onLogin: () => Promise<void> }> = ({ onLogin }) => {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const { error, attempt } = useAttempt()

  // Otherwise the tab still names the page that was open before.
  useEffect(() => {
    document.title = 'Log in - AutoPromptix'
  }, [])

  const submit = async (event: React.FormEvent) => {
    event.preventDefault()
    setBusy(true)
    await attempt(async () => {
      await login(username, password)
      await onLogin()
    })
    setBusy(false)
  }

  return (
    <Box sx={{ width: '100%', display: 'grid', placeItems: 'center', minHeight: '100vh', p: 2 }}>
      <Card sx={{ width: '100%', maxWidth: 400 }}>
        <CardContent component="form" onSubmit={submit} sx={{ p: 4 }}>
          <RocketIcon sx={{ color: 'primary.main', fontSize: 32 }} />
          <Typography variant="h4" component="h1">
            AutoPromptix
          </Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mb: 3 }}>
            Log in to see how your AI functions are doing. An admin of this server creates the users.
          </Typography>
          <ErrorAlert message={error} />
          <TextField
            label="User name"
            value={username}
            onChange={(event) => setUsername(event.target.value)}
            autoComplete="username"
            autoFocus
            required
            fullWidth
            sx={{ mb: 2 }}
          />
          <TextField
            label="Password"
            type="password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            autoComplete="current-password"
            required
            fullWidth
            sx={{ mb: 3 }}
          />
          <Button type="submit" variant="contained" fullWidth size="large" disabled={busy}>
            Log in
          </Button>
        </CardContent>
      </Card>
    </Box>
  )
}

export default Login
