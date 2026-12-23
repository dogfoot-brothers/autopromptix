import { Box, Typography } from '@mui/material'
import { alpha } from '@mui/material/styles'
import BetterIcon from '@mui/icons-material/CheckCircle'
import { diffWords, Part } from '../diff'
import { formatChange, formatScore } from '../format'
import CopyButton from './CopyButton'
import { PromptText } from './ui'

/** The parts of one side. New words are underlined, dropped ones crossed out, both also tinted. */
const Marked: React.FC<{ parts: Part[]; without: Part['kind'] }> = ({ parts, without }) => (
  <>
    {parts
      .filter((part) => part.kind !== without)
      .map((part, index) =>
        part.kind === 'same' ? (
          <span key={index}>{part.text}</span>
        ) : (
          <Box
            key={index}
            component={part.kind === 'added' ? 'ins' : 'del'}
            sx={(theme) => ({
              borderRadius: 0.5,
              bgcolor: alpha(theme.palette[part.kind === 'added' ? 'success' : 'error'].main, 0.18),
            })}
          >
            {part.text}
          </Box>
        ),
      )}
  </>
)

interface Props {
  current: string
  better: string
  currentScore: number
  betterScore: number
  /** Name of the function to change, for the instructions. */
  functionName: string
  /** Whether the code has changed since: then `current` is what was tested. */
  outdated?: boolean
}

/** The prompt in the code next to the better one, and how to take that over. */
const PromptComparison: React.FC<Props> = ({
  current,
  better,
  currentScore,
  betterScore,
  functionName,
  outdated,
}) => {
  const name = outdated ? 'In your code at that time' : 'In your code'
  const parts = diffWords(current, better)
  return (
    <Box>
      <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { md: '1fr 1fr' } }}>
        <Box sx={{ minWidth: 0 }}>
          <Typography variant="subtitle2" sx={{ mb: 0.5, minHeight: 24 }}>
            {name}: {formatScore(currentScore)}
          </Typography>
          <PromptText label={name}>
            <Marked parts={parts} without="added" />
          </PromptText>
        </Box>
        <Box sx={{ minWidth: 0 }}>
          <Typography
            variant="subtitle2"
            sx={{ mb: 0.5, minHeight: 24, display: 'flex', alignItems: 'center', gap: 0.5 }}
          >
            <BetterIcon fontSize="small" sx={{ color: 'success.main' }} />
            Better prompt: {formatScore(betterScore)} ({formatChange(betterScore - currentScore)})
          </Typography>
          <PromptText label="Better prompt">
            <Marked parts={parts} without="removed" />
          </PromptText>
        </Box>
      </Box>
      <Box sx={{ mt: 1.5, display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 1.5 }}>
        <CopyButton text={better} label="Copy better prompt" variant="contained" size="medium" />
        <Typography variant="body2" color="text.secondary" sx={{ flex: '1 1 260px' }}>
          AutoPromptix never changes your code. Paste the prompt over the old one in{' '}
          <code>{functionName}()</code>, restart the server and run the test again.
        </Typography>
      </Box>
    </Box>
  )
}

export default PromptComparison
