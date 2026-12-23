import { Button } from '@mui/material'
import SearchOffIcon from '@mui/icons-material/SearchOff'
import { Link } from 'react-router-dom'
import { EmptyState, PageHeader } from './ui'

const NotFound: React.FC = () => (
  <>
    <PageHeader title="Page not found" />
    <EmptyState
      icon={SearchOffIcon}
      title="There is nothing at this address"
      action={
        <Button component={Link} to="/" variant="contained">
          Go to the dashboard
        </Button>
      }
    >
      The link may be old or incomplete.
    </EmptyState>
  </>
)

export default NotFound
