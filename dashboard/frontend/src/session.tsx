/** Who is using the dashboard. Shows the login page first if the server wants one. */
import { Box } from '@mui/material'
import { createContext, lazy, Suspense, useCallback, useContext, useEffect, useMemo } from 'react'
import { getMe, logout, onSessionEnd, Role, User } from './services/api'
import { useLoad } from './hooks'
import { ErrorAlert, Loading } from './components/ui'

// Most visits start with a session that is still valid.
const Login = lazy(() => import('./components/Login'))

const ROLES: Role[] = ['viewer', 'member', 'admin']

interface Session {
  /** null: the server has no login, and everybody may do everything. */
  user: User | null
  can: (role: Role) => boolean
  logOut: () => Promise<void>
}

const SessionContext = createContext<Session>({
  user: null,
  can: () => true,
  logOut: async () => {},
})

export const useSession = () => useContext(SessionContext)

export const SessionProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { data: me, error, reload } = useLoad(getMe)

  useEffect(() => onSessionEnd(reload), [reload])

  const logOut = useCallback(async () => {
    await logout()
    await reload()
  }, [reload])

  const session = useMemo<Session>(() => {
    const user = me?.user ?? null
    return {
      user,
      can: (role) => !user || ROLES.indexOf(user.role) >= ROLES.indexOf(role),
      logOut,
    }
  }, [me, logOut])

  if (!me) {
    return (
      <Box sx={{ p: 2, maxWidth: 600, mx: 'auto' }}>
        {error ? <ErrorAlert message={error} onRetry={reload} /> : <Loading />}
      </Box>
    )
  }
  if (me.login_required && !me.user) return (
    <Suspense fallback={<Loading />}>
      <Login onLogin={reload} />
    </Suspense>
  )
  return <SessionContext.Provider value={session}>{children}</SessionContext.Provider>
}
