import { useState } from 'react'
import { IconButton, ListItemIcon, ListItemText, Menu, MenuItem, Tooltip } from '@mui/material'
import SystemIcon from '@mui/icons-material/SettingsBrightness'
import LightIcon from '@mui/icons-material/LightMode'
import DarkIcon from '@mui/icons-material/DarkMode'
import { ColorChoice, useColorMode } from '../colorMode'

const CHOICES: { choice: ColorChoice; label: string; icon: React.ReactNode }[] = [
  { choice: 'system', label: 'Like the system', icon: <SystemIcon fontSize="small" /> },
  { choice: 'light', label: 'Light', icon: <LightIcon fontSize="small" /> },
  { choice: 'dark', label: 'Dark', icon: <DarkIcon fontSize="small" /> },
]

const ColorModeMenu: React.FC = () => {
  const { choice, choose } = useColorMode()
  const [anchor, setAnchor] = useState<HTMLElement | null>(null)
  const current = CHOICES.find((item) => item.choice === choice)!

  return (
    <>
      <Tooltip title="Light or dark">
        <IconButton
          color="inherit"
          aria-haspopup="menu"
          onClick={(event) => setAnchor(event.currentTarget)}
        >
          {current.icon}
        </IconButton>
      </Tooltip>
      <Menu anchorEl={anchor} open={anchor !== null} onClose={() => setAnchor(null)}>
        {CHOICES.map((item) => (
          <MenuItem
            key={item.choice}
            role="menuitemradio"
            aria-checked={item.choice === choice}
            selected={item.choice === choice}
            onClick={() => {
              choose(item.choice)
              setAnchor(null)
            }}
          >
            <ListItemIcon>{item.icon}</ListItemIcon>
            <ListItemText>{item.label}</ListItemText>
          </MenuItem>
        ))}
      </Menu>
    </>
  )
}

export default ColorModeMenu
