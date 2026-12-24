import { Box, Link, List, ListItem, Typography } from '@mui/material'
import WarningIcon from '@mui/icons-material/WarningAmber'
import TipIcon from '@mui/icons-material/LightbulbOutlined'
import { Link as RouterLink } from 'react-router-dom'
import { Insight } from '../services/api'
import { functionPath } from '../format'

const TITLES: Record<string, string> = {
  regression: 'Score dropped',
  slower: 'Slower than before',
  always_failing: 'Cases that always fail',
  unstable: 'Unstable cases',
  better_prompt: 'Better prompt found',
  pattern: 'What tends to help',
}

/** Kinds that this list does not know yet get their own name as the title. */
const titleOf = (kind: string) => {
  const words = kind.replace(/_/g, ' ')
  return TITLES[kind] ?? words.charAt(0).toUpperCase() + words.slice(1)
}

/** Findings with their meaning in words. Leave `withFunction` out on the page of a function. */
const InsightList: React.FC<{ insights: Insight[]; withFunction?: boolean }> = ({
  insights,
  withFunction,
}) => (
  <List disablePadding>
    {insights.map((insight) => {
      const warning = insight.severity === 'warning'
      const Icon = warning ? WarningIcon : TipIcon
      return (
        <ListItem
          key={`${insight.kind} ${insight.function_id} ${insight.message}`}
          disableGutters
          sx={{ alignItems: 'flex-start', gap: 1.5, py: 1 }}
        >
          <Icon
            fontSize="small"
            titleAccess={warning ? 'Warning' : 'Tip'}
            sx={{ mt: 0.25, color: warning ? 'warning.main' : 'info.main' }}
          />
          <Box sx={{ minWidth: 0 }}>
            <Typography variant="body2" sx={{ fontWeight: 600, overflowWrap: 'anywhere' }}>
              {titleOf(insight.kind)}
              {withFunction && insight.function_id && (
                <>
                  {' in '}
                  <Link component={RouterLink} to={functionPath(insight.function_id)}>
                    {insight.function_id}
                  </Link>
                </>
              )}
            </Typography>
            <Typography variant="body2" color="text.secondary" sx={{ overflowWrap: 'anywhere' }}>
              {insight.message}
            </Typography>
          </Box>
        </ListItem>
      )
    })}
  </List>
)

export default InsightList
