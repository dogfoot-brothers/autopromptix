import React, { useEffect, useRef, useState } from 'react'
import {
  AppBar,
  BottomNavigation,
  BottomNavigationAction,
  Box,
  Button,
  Drawer,
  IconButton,
  Link as TextLink,
  List,
  ListItem,
  ListItemButton,
  ListItemIcon,
  ListItemText,
  Paper,
  Toolbar,
  Tooltip,
  Typography,
  useMediaQuery,
  useTheme,
} from '@mui/material'
import DashboardIcon from '@mui/icons-material/Dashboard'
import FunctionsIcon from '@mui/icons-material/Functions'
import StorageIcon from '@mui/icons-material/Storage'
import OptimizeIcon from '@mui/icons-material/AutoFixHigh'
import InsightsIcon from '@mui/icons-material/Insights'
import MonitoringIcon from '@mui/icons-material/MonitorHeart'
import UsageIcon from '@mui/icons-material/DataUsage'
import TeamIcon from '@mui/icons-material/Group'
import SettingsIcon from '@mui/icons-material/Settings'
import BellIcon from '@mui/icons-material/Notifications'
import BellOffIcon from '@mui/icons-material/NotificationsOff'
import LogoutIcon from '@mui/icons-material/Logout'
import MoreIcon from '@mui/icons-material/MoreHoriz'
import RocketIcon from '@mui/icons-material/RocketLaunch'
import { Link, useLocation } from 'react-router-dom'
import { notificationsSupported, useNotifications } from '../notifications'
import { useSession } from '../session'
import ColorModeMenu from './ColorModeMenu'

const drawerWidth = 232
const barHeight = 56
const bottomBarHeight = 60

interface MenuEntry {
  text: string
  icon: React.ReactElement
  path: string
  /** In the bar at the bottom of phones. There is room for four; "More" leads to the others. */
  onPhoneBar?: boolean
}

const menuItems: MenuEntry[] = [
  { text: 'Dashboard', icon: <DashboardIcon />, path: '/', onPhoneBar: true },
  { text: 'Functions', icon: <FunctionsIcon />, path: '/functions', onPhoneBar: true },
  { text: 'Test Pools', icon: <StorageIcon />, path: '/test-pools', onPhoneBar: true },
  { text: 'Optimize', icon: <OptimizeIcon />, path: '/optimize' },
  { text: 'Insights', icon: <InsightsIcon />, path: '/insights', onPhoneBar: true },
  { text: 'Monitoring', icon: <MonitoringIcon />, path: '/monitoring' },
  { text: 'Usage', icon: <UsageIcon />, path: '/usage' },
  { text: 'Team', icon: <TeamIcon />, path: '/team' },
  { text: 'Settings', icon: <SettingsIcon />, path: '/settings' },
]

const Brand: React.FC = () => (
  <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
    <RocketIcon sx={{ color: 'primary.main' }} />
    <Typography component="span" sx={{ fontWeight: 700 }}>
      AutoPromptix
    </Typography>
  </Box>
)

/** After going to another page, starts at its top, also for the keyboard and screen readers. */
const usePageStart = (pathname: string) => {
  const main = useRef<HTMLElement>(null)
  const last = useRef(pathname)
  useEffect(() => {
    if (last.current === pathname) return
    last.current = pathname
    window.scrollTo({ top: 0 })
    main.current?.focus({ preventScroll: true })
  }, [pathname])
  return main
}

interface LayoutProps {
  children: React.ReactNode
}

const Layout: React.FC<LayoutProps> = ({ children }) => {
  const [mobileOpen, setMobileOpen] = useState(false)
  const { pathname } = useLocation()
  const { user, logOut } = useSession()
  const notifications = useNotifications()
  const main = usePageStart(pathname)
  const phone = useMediaQuery(useTheme().breakpoints.down('md'), { noSsr: true })

  const toggleNotifications = async () => {
    if (!(await notifications.toggle())) {
      window.alert('This browser does not allow notifications for this page.')
    }
  }

  const isCurrent = ({ path }: MenuEntry) =>
    pathname === path || (path !== '/' && pathname.startsWith(`${path}/`))

  const phoneItems = menuItems.filter((item) => item.onPhoneBar)
  const currentOnPhone = phoneItems.findIndex(isCurrent)

  const drawer = (
    <>
      <Toolbar variant="dense" sx={{ minHeight: barHeight }}>
        <Brand />
      </Toolbar>
      <List component="ul" sx={{ px: 1.5 }}>
        {menuItems.map((item) => (
          <ListItem key={item.text} disablePadding>
            <ListItemButton
              component={Link}
              to={item.path}
              onClick={() => setMobileOpen(false)}
              selected={isCurrent(item)}
              aria-current={isCurrent(item) ? 'page' : undefined}
              sx={{
                borderRadius: 1,
                mb: 0.25,
                py: 0.75,
                '&.Mui-selected, &.Mui-selected .MuiListItemIcon-root': { color: 'primary.main' },
                '&.Mui-selected .MuiListItemText-primary': { fontWeight: 600 },
              }}
            >
              <ListItemIcon sx={{ minWidth: 36, '& svg': { fontSize: 20 } }}>
                {item.icon}
              </ListItemIcon>
              <ListItemText primary={item.text} />
            </ListItemButton>
          </ListItem>
        ))}
      </List>
    </>
  )

  return (
    <Box sx={{ display: 'flex', minHeight: '100vh' }}>
      <TextLink
        href="#content"
        onClick={(event: React.MouseEvent) => {
          event.preventDefault()
          main.current?.focus()
        }}
        sx={{
          position: 'fixed',
          top: 8,
          left: 8,
          zIndex: 'tooltip',
          px: 2,
          py: 1,
          borderRadius: 1,
          bgcolor: 'background.paper',
          '&:not(:focus)': { transform: 'translateY(-200%)' },
        }}
      >
        Skip to the content
      </TextLink>

      <AppBar
        position="fixed"
        color="inherit"
        elevation={0}
        sx={{
          width: { md: `calc(100% - ${drawerWidth}px)` },
          bgcolor: 'background.paper',
          borderBottom: '1px solid',
          borderColor: 'divider',
        }}
      >
        <Toolbar variant="dense" sx={{ minHeight: barHeight, gap: 0.5 }}>
          <Box sx={{ flexGrow: 1 }}>{phone && <Brand />}</Box>
          {notificationsSupported() && (
            <Tooltip
              title={
                notifications.enabled
                  ? 'Stop notifications about test runs'
                  : 'Notify me about test runs'
              }
            >
              <IconButton color="inherit" onClick={toggleNotifications}>
                {notifications.enabled ? (
                  <BellIcon fontSize="small" />
                ) : (
                  <BellOffIcon fontSize="small" />
                )}
              </IconButton>
            </Tooltip>
          )}
          <ColorModeMenu />
          {user && !phone && (
            <Typography variant="body2" color="text.secondary" noWrap sx={{ ml: 1, maxWidth: 240 }}>
              {user.username} ({user.role})
            </Typography>
          )}
          {user && (
            <Tooltip title={`Log out ${user.username}`}>
              <IconButton color="inherit" onClick={logOut}>
                <LogoutIcon fontSize="small" />
              </IconButton>
            </Tooltip>
          )}
        </Toolbar>
      </AppBar>

      <Box component="nav" aria-label="Pages" sx={{ width: { md: drawerWidth }, flexShrink: 0 }}>
        <Drawer
          variant={phone ? 'temporary' : 'permanent'}
          open={!phone || mobileOpen}
          onClose={() => setMobileOpen(false)}
          PaperProps={{ sx: { width: drawerWidth, boxSizing: 'border-box' } }}
        >
          {drawer}
          {phone && (
            <Button onClick={() => setMobileOpen(false)} sx={{ m: 1.5, mt: 'auto' }}>
              Close menu
            </Button>
          )}
        </Drawer>
      </Box>

      <Box
        component="main"
        id="content"
        ref={main}
        tabIndex={-1}
        sx={{
          flexGrow: 1,
          minWidth: 0,
          px: { xs: 2, sm: 3 },
          pt: `${barHeight + 24}px`,
          pb: phone ? `calc(${bottomBarHeight + 24}px + env(safe-area-inset-bottom))` : 4,
          '&:focus-visible': { outline: 'none' },
        }}
      >
        <Box sx={{ maxWidth: 1200, mx: 'auto' }}>{children}</Box>
      </Box>

      {phone && (
        <Paper
          component="nav"
          aria-label="Main pages"
          square
          elevation={0}
          sx={{
            position: 'fixed',
            bottom: 0,
            left: 0,
            right: 0,
            zIndex: 'appBar',
            borderTop: '1px solid',
            borderColor: 'divider',
            pb: 'env(safe-area-inset-bottom)',
          }}
        >
          <BottomNavigation
            showLabels
            value={currentOnPhone < 0 ? phoneItems.length : currentOnPhone}
            sx={{
              height: bottomBarHeight,
              bgcolor: 'transparent',
              '& .MuiBottomNavigationAction-root': { minWidth: 0, px: 0.5 },
              '& .MuiBottomNavigationAction-label, & .MuiBottomNavigationAction-label.Mui-selected':
                { fontSize: '0.75rem', whiteSpace: 'nowrap' },
              '& .Mui-selected .MuiBottomNavigationAction-label': { fontWeight: 700 },
            }}
          >
            {phoneItems.map((item) => (
              <BottomNavigationAction
                key={item.text}
                component={Link}
                to={item.path}
                label={item.text}
                icon={item.icon}
                aria-current={isCurrent(item) ? 'page' : undefined}
              />
            ))}
            <BottomNavigationAction
              label="More"
              icon={<MoreIcon />}
              aria-haspopup="dialog"
              aria-expanded={mobileOpen}
              onClick={() => setMobileOpen(true)}
            />
          </BottomNavigation>
        </Paper>
      )}
    </Box>
  )
}

export default Layout
