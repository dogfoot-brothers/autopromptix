import { Chip } from '@mui/material'
import PassedIcon from '@mui/icons-material/CheckCircleOutline'
import BelowIcon from '@mui/icons-material/ErrorOutline'
import StoppedIcon from '@mui/icons-material/PauseCircleOutline'
import UntestedIcon from '@mui/icons-material/HelpOutline'
import { Status } from '../status'

const LOOKS = {
  passed: { label: 'On target', color: 'success', icon: <PassedIcon /> },
  below: { label: 'Below target', color: 'error', icon: <BelowIcon /> },
  stopped: { label: 'Stopped early', color: 'warning', icon: <StoppedIcon /> },
  untested: { label: 'Not tested', color: 'default', icon: <UntestedIcon /> },
} as const

/** Says it with a word, an icon and a colour. `label` replaces the word. */
const StatusChip: React.FC<{ status: Status; label?: string }> = ({ status, label }) => {
  const look = LOOKS[status]
  return (
    <Chip
      size="small"
      variant="outlined"
      color={look.color}
      icon={look.icon}
      label={label ?? look.label}
    />
  )
}

export default StatusChip
