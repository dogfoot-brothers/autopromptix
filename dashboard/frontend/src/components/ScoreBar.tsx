import { Box } from '@mui/material'
import { formatScore } from '../format'

/** A score as a number and as a bar, with a mark where the target is. */
const ScoreBar: React.FC<{ score: number; target?: number }> = ({ score, target }) => (
  <Box sx={{ display: 'inline-flex', alignItems: 'center', gap: 1 }}>
    <Box component="span" sx={{ fontWeight: 600, fontVariantNumeric: 'tabular-nums' }}>
      {formatScore(score)}
    </Box>
    <Box
      aria-hidden
      sx={{ position: 'relative', width: 72, height: 8, borderRadius: 1, bgcolor: 'chart.grid' }}
    >
      <Box
        sx={{
          width: `${Math.min(1, Math.max(0, score)) * 100}%`,
          height: '100%',
          borderRadius: 1,
          bgcolor: 'chart.line',
        }}
      />
      {target !== undefined && (
        <Box
          sx={{
            position: 'absolute',
            left: `calc(${target * 100}% - 1px)`,
            top: -3,
            bottom: -3,
            width: 2,
            bgcolor: 'text.primary',
          }}
        />
      )}
    </Box>
    {target !== undefined && (
      <Box
        component="span"
        sx={{ color: 'text.secondary', fontSize: '0.8125rem', whiteSpace: 'nowrap' }}
      >
        target {formatScore(target)}
      </Box>
    )}
  </Box>
)

export default ScoreBar
