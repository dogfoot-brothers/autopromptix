import { useState } from 'react'
import { Box, Typography } from '@mui/material'
import { RunSummary } from '../services/api'
import { formatScore, formatTime } from '../format'

const WIDTH = 720
const HEIGHT = 220
const LEFT = 36
const RIGHT = 48
const TOP = 14
const BOTTOM = 26

const LINE = '#257de0'
const TEXT = '#666666'
const GRID = '#e6e6e6'

/**
 * Score of the unchanged function in every run, oldest first.
 * The run table on the same page holds the same numbers.
 */
const ScoreChart: React.FC<{ runs: RunSummary[] }> = ({ runs }) => {
  const [active, setActive] = useState<number | null>(null)
  const points = [...runs].reverse()
  const x = (index: number) =>
    points.length === 1
      ? (LEFT + WIDTH - RIGHT) / 2
      : LEFT + (index / (points.length - 1)) * (WIDTH - LEFT - RIGHT)
  const y = (score: number) => TOP + (1 - score) * (HEIGHT - TOP - BOTTOM)

  const last = points[points.length - 1]
  const target = last.target_score
  const shown = active === null ? null : points[active]

  const pick = (event: React.MouseEvent<SVGSVGElement>) => {
    const box = event.currentTarget.getBoundingClientRect()
    const position = ((event.clientX - box.left) / box.width) * WIDTH
    const share = (position - LEFT) / (WIDTH - LEFT - RIGHT)
    setActive(Math.max(0, Math.min(points.length - 1, Math.round(share * (points.length - 1)))))
  }

  const move = (event: React.KeyboardEvent) => {
    const step = { ArrowLeft: -1, ArrowRight: 1 }[event.key]
    if (!step) return
    event.preventDefault()
    setActive((current) =>
      Math.max(0, Math.min(points.length - 1, (current ?? points.length - 1) + step)),
    )
  }

  return (
    <Box sx={{ position: 'relative', maxWidth: WIDTH }}>
      <svg
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        width="100%"
        role="img"
        tabIndex={0}
        aria-label={`Score over ${points.length} test runs, latest ${formatScore(last.initial_score)}, target ${formatScore(target)}`}
        onMouseMove={pick}
        onMouseLeave={() => setActive(null)}
        onKeyDown={move}
        onBlur={() => setActive(null)}
        style={{ display: 'block' }}
      >
        {[0, 0.5, 1].map((tick) => (
          <g key={tick}>
            <line x1={LEFT} x2={WIDTH - RIGHT} y1={y(tick)} y2={y(tick)} stroke={GRID} />
            <text x={LEFT - 8} y={y(tick) + 4} textAnchor="end" fontSize={12} fill={TEXT}>
              {tick}
            </text>
          </g>
        ))}
        <line
          x1={LEFT}
          x2={WIDTH - RIGHT}
          y1={y(target)}
          y2={y(target)}
          stroke={TEXT}
          strokeWidth={1.5}
          strokeDasharray="6 4"
        />
        <text x={LEFT + 4} y={y(target) - 6} fontSize={12} fill={TEXT}>
          Target {formatScore(target)}
        </text>
        {active !== null && (
          <line x1={x(active)} x2={x(active)} y1={TOP} y2={HEIGHT - BOTTOM} stroke={TEXT} />
        )}
        <polyline
          points={points.map((run, index) => `${x(index)},${y(run.initial_score)}`).join(' ')}
          fill="none"
          stroke={LINE}
          strokeWidth={2}
          strokeLinejoin="round"
          strokeLinecap="round"
        />
        {points.map((run, index) =>
          points.length <= 25 || index === active || run === last ? (
            <circle
              key={run.run_id}
              cx={x(index)}
              cy={y(run.initial_score)}
              r={4}
              fill={LINE}
              stroke="#ffffff"
              strokeWidth={2}
            />
          ) : null,
        )}
        <text
          x={x(points.length - 1) + 10}
          y={y(last.initial_score) + 4}
          fontSize={13}
          fontWeight={600}
          fill="#191919"
        >
          {formatScore(last.initial_score)}
        </text>
        <text x={LEFT} y={HEIGHT - 6} fontSize={12} fill={TEXT}>
          {formatTime(points[0].timestamp)}
        </text>
        {points.length > 1 && (
          <text x={WIDTH - RIGHT} y={HEIGHT - 6} textAnchor="end" fontSize={12} fill={TEXT}>
            {formatTime(last.timestamp)}
          </text>
        )}
      </svg>
      {shown && active !== null && (
        <Box
          role="status"
          sx={{
            position: 'absolute',
            top: 0,
            left: `${(x(active) / WIDTH) * 100}%`,
            transform: active > (points.length - 1) / 2 ? 'translateX(calc(-100% - 8px))' : 'translateX(8px)',
            bgcolor: 'background.paper',
            border: '1px solid',
            borderColor: 'divider',
            borderRadius: 1,
            px: 1.5,
            py: 1,
            pointerEvents: 'none',
            whiteSpace: 'nowrap',
          }}
        >
          <Typography variant="body2" sx={{ fontWeight: 600 }}>
            {formatScore(shown.initial_score)}
          </Typography>
          <Typography variant="caption" color="text.secondary" component="div">
            Target {formatScore(shown.target_score)}, {shown.case_count} cases
          </Typography>
          <Typography variant="caption" color="text.secondary" component="div">
            {formatTime(shown.timestamp)}
          </Typography>
        </Box>
      )}
    </Box>
  )
}

export default ScoreChart
