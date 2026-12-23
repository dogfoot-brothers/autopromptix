import { Box, Button, Typography } from '@mui/material'
import DoneIcon from '@mui/icons-material/CheckCircle'
import { Link } from 'react-router-dom'
import CopyButton from './CopyButton'
import { PromptText, Section } from './ui'
import { MONOSPACE } from '../theme'

const EXAMPLE = `import autopromptix
from autopromptix import use_prompt

@autopromptix.test(
    test_cases=[("I love it", "positive"), ("It broke", "negative")],
    target_score=0.9,
)
def classify_review(text):
    prompt = use_prompt("Classify the review as positive or negative.")
    return call_your_model(prompt, text)
`
const SERVE = 'autopromptix serve --load your_module.py'

const Code: React.FC<{ children: string }> = ({ children }) => (
  <Box
    sx={{
      mt: 1,
      '& pre': { fontFamily: MONOSPACE, fontSize: 13, whiteSpace: 'pre', overflowX: 'auto' },
    }}
  >
    <PromptText>{children}</PromptText>
    <CopyButton text={children} sx={{ mt: 0.5 }} />
  </Box>
)

interface StepProps {
  number: number
  title: string
  done?: boolean
  children?: React.ReactNode
}

const Step: React.FC<StepProps> = ({ number, title, done, children }) => (
  <Box component="li" sx={{ display: 'flex', gap: 1.5, py: 1.25 }}>
    {done ? (
      <DoneIcon titleAccess="Done" sx={{ color: 'success.main', width: 26, height: 26 }} />
    ) : (
      <Box
        aria-hidden
        sx={{
          width: 26,
          height: 26,
          flexShrink: 0,
          display: 'grid',
          placeItems: 'center',
          borderRadius: '50%',
          border: '1px solid',
          borderColor: 'text.secondary',
          fontSize: 13,
          fontWeight: 600,
        }}
      >
        {number}
      </Box>
    )}
    <Box sx={{ minWidth: 0, flexGrow: 1 }}>
      <Typography sx={{ fontWeight: 600 }}>{title}</Typography>
      {!done && children}
    </Box>
  </Box>
)

/** Leads from an empty server to the first result. */
const GettingStarted: React.FC<{ hasFunctions: boolean }> = ({ hasFunctions }) => (
  <Section title="Get your first result">
    <Typography variant="body2" color="text.secondary">
      AutoPromptix runs your AI functions with test cases, scores the answers and looks for better
      prompts.
    </Typography>
    <Box component="ol" sx={{ listStyle: 'none', m: 0, mt: 1, p: 0 }}>
      <Step number={1} title="Mark a function in your code" done={hasFunctions}>
        <Typography variant="body2" color="text.secondary">
          Add test cases, and pass the prompt through <code>use_prompt()</code>, so that other
          prompts can be tried.
        </Typography>
        <Code>{EXAMPLE}</Code>
      </Step>
      <Step number={2} title="Start the server with your file" done={hasFunctions}>
        <Code>{SERVE}</Code>
      </Step>
      <Step number={3} title="Run the first test">
        <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>
          {hasFunctions
            ? 'Open one of your functions and choose "Run test".'
            : 'Your functions appear here then. Open one and choose "Run test".'}
        </Typography>
        {hasFunctions && (
          <Button component={Link} to="/functions" variant="contained">
            Show my functions
          </Button>
        )}
      </Step>
    </Box>
  </Section>
)

export default GettingStarted
