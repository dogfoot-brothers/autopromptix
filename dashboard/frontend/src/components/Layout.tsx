import React, { useState } from 'react'
import {
  AppBar,
  Box,
  Button,
  Drawer,
  IconButton,
  List,
  ListItem,
  ListItemButton,
  ListItemIcon,
  ListItemText,
  Toolbar,
  Tooltip,
  Typography,
} from '@mui/material'
import MenuIcon from '@mui/icons-material/Menu'
import DashboardIcon from '@mui/icons-material/Dashboard'
import FunctionsIcon from '@mui/icons-material/Functions'
import StorageIcon from '@mui/icons-material/Storage'
import OptimizeIcon from '@mui/icons-material/AutoFixHigh'
import InsightsIcon from '@mui/icons-material/Insights'
import MonitoringIcon from '@mui/icons-material/MonitorHeart'
import TeamIcon from '@mui/icons-material/Group'
import SettingsIcon from '@mui/icons-material/Settings'
import BellIcon from '@mui/icons-material/Notifications'
import BellOffIcon from '@mui/icons-material/NotificationsOff'
import RocketIcon from '@mui/icons-material/RocketLaunch'
import { Link, useLocation } from 'react-router-dom'
import { notificationsSupported, useNotifications } from '../notifications'
import { useSession } from '../session'

const drawerWidth = 280

interface LayoutProps {
  children: React.ReactNode
}

const Layout: React.FC<LayoutProps> = ({ children }) => {
  const [mobileOpen, setMobileOpen] = useState(false)
  const location = useLocation()
  const { user, logOut } = useSession()
  const notifications = useNotifications()

  const toggleNotifications = async () => {
    if (!(await notifications.toggle())) {
      window.alert('This browser does not allow notifications for this page.')
    }
  }

  const handleDrawerToggle = () => {
    setMobileOpen(!mobileOpen)
  }

  const menuItems = [
    { text: 'Dashboard', icon: <DashboardIcon />, path: '/' },
    { text: 'Functions', icon: <FunctionsIcon />, path: '/functions' },
    { text: 'Test Pools', icon: <StorageIcon />, path: '/test-pools' },
    { text: 'Optimize', icon: <OptimizeIcon />, path: '/optimize' },
    { text: 'Insights', icon: <InsightsIcon />, path: '/insights' },
    { text: 'Monitoring', icon: <MonitoringIcon />, path: '/monitoring' },
    { text: 'Team', icon: <TeamIcon />, path: '/team' },
    { text: 'Settings', icon: <SettingsIcon />, path: '/settings' },
  ]

  const drawer = (
    <Box>
      <Toolbar>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
          <RocketIcon sx={{ color: 'primary.main', fontSize: 32 }} />
          <Typography variant="h6" noWrap component="div" sx={{ fontWeight: 600 }}>
            AutoPromptix
          </Typography>
        </Box>
      </Toolbar>
      <List sx={{ px: 2 }}>
        {menuItems.map((item) => (
          <ListItem key={item.text} disablePadding>
            <ListItemButton
              component={Link}
              to={item.path}
              onClick={() => setMobileOpen(false)}
              selected={
                location.pathname === item.path ||
                (item.path !== '/' && location.pathname.startsWith(`${item.path}/`))
              }
              sx={{
                borderRadius: 2,
                mb: 0.5,
                '&.Mui-selected': {
                  backgroundColor: 'primary.main',
                  color: 'white',
                  '&:hover': {
                    backgroundColor: 'primary.dark',
                  },
                  '& .MuiListItemIcon-root': {
                    color: 'white',
                  },
                },
              }}
            >
              <ListItemIcon sx={{ minWidth: 40 }}>
                {item.icon}
              </ListItemIcon>
              <ListItemText primary={item.text} />
            </ListItemButton>
          </ListItem>
        ))}
      </List>
    </Box>
  )

  return (
    <Box sx={{ display: 'flex', width: '100%' }}>
      <AppBar
        position="fixed"
        sx={{
          width: { md: `calc(100% - ${drawerWidth}px)` },
          ml: { md: `${drawerWidth}px` },
          bgcolor: 'white',
          color: 'text.primary',
          boxShadow: '0 1px 3px rgba(0,0,0,0.12)',
        }}
      >
        <Toolbar>
          <IconButton
            color="inherit"
            aria-label="open drawer"
            edge="start"
            onClick={handleDrawerToggle}
            sx={{ mr: 2, display: { md: 'none' } }}
          >
            <MenuIcon />
          </IconButton>
          <Typography variant="h6" noWrap component="div" sx={{ flexGrow: 1, fontWeight: 500 }}>
            AI Function Testing & Improvement
          </Typography>
          {notificationsSupported() && (
            <Tooltip
              title={
                notifications.enabled
                  ? 'Stop notifications about test runs'
                  : 'Notify me about test runs'
              }
            >
              <IconButton color="inherit" onClick={toggleNotifications}>
                {notifications.enabled ? <BellIcon /> : <BellOffIcon />}
              </IconButton>
            </Tooltip>
          )}
          {user && (
            <Button color="inherit" onClick={logOut} sx={{ textTransform: 'none' }}>
              Log out {user.username}
            </Button>
          )}
        </Toolbar>
      </AppBar>

      <Box
        component="nav"
        sx={{ width: { md: drawerWidth }, flexShrink: { md: 0 } }}
      >
        <Drawer
          variant="temporary"
          open={mobileOpen}
          onClose={handleDrawerToggle}
          ModalProps={{
            keepMounted: true,
          }}
          sx={{
            display: { xs: 'block', md: 'none' },
            '& .MuiDrawer-paper': { boxSizing: 'border-box', width: drawerWidth },
          }}
        >
          {drawer}
        </Drawer>
        <Drawer
          variant="permanent"
          sx={{
            display: { xs: 'none', md: 'block' },
            '& .MuiDrawer-paper': {
              boxSizing: 'border-box',
              width: drawerWidth,
              borderRight: '1px solid rgba(0,0,0,0.08)',
            },
          }}
          open
        >
          {drawer}
        </Drawer>
      </Box>

      <Box
        component="main"
        sx={{
          flexGrow: 1,
          minWidth: 0,
          p: 3,
          width: { md: `calc(100% - ${drawerWidth}px)` },
          mt: 8,
          backgroundColor: 'background.default',
          minHeight: 'calc(100vh - 64px)',
        }}
      >
        {children}
      </Box>
    </Box>
  )
}

export default Layout
