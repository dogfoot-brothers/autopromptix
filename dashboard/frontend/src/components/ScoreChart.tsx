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

interface Point {
  key: string
  /** 0 to 1, or to `max`. */
  score: number
  /** Text below the chart, for example the time. */
  name: string
  details: string
}

interface LineChartProps {
  label: string
  /** Oldest first. */
  points: Point[]
  target?: number
  /** Upper end of the scale. */
  max?: number
  /** How values are written. */
  format?: (value: number) => string
  /** The same for the scale, where little space is left. */
  formatTick?: (value: number) => string
}

/** A score over time. The page also has to show the numbers in a table. */
export const LineChart: React.FC<LineChartProps> = ({
  label,
  points,
  target,
  max = 1,
  format = formatScore,
  formatTick = String,
}) => {
  const [active, setActive] = useState<number | null>(null)
  const x = (index: number) =>
    points.length === 1
      ? (LEFT + WIDTH - RIGHT) / 2
      : LEFT + (index / (points.length - 1)) * (WIDTH - LEFT - RIGHT)
  const y = (score: number) => TOP + (1 - score / max) * (HEIGHT - TOP - BOTTOM)

  const last = points[points.length - 1]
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
        aria-label={label}
        onMouseMove={pick}
        onMouseLeave={() => setActive(null)}
        onKeyDown={move}
        onBlur={() => setActive(null)}
        style={{ display: 'block' }}
      >
        {[0, max / 2, max].map((tick) => (
          <g key={tick}>
            <line x1={LEFT} x2={WIDTH - RIGHT} y1={y(tick)} y2={y(tick)} stroke={GRID} />
            <text x={LEFT - 8} y={y(tick) + 4} textAnchor="end" fontSize={12} fill={TEXT}>
              {formatTick(tick)}
            </text>
          </g>
        ))}
        {target !== undefined && (
          <>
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
          </>
        )}
        {active !== null && (
          <line x1={x(active)} x2={x(active)} y1={TOP} y2={HEIGHT - BOTTOM} stroke={TEXT} />
        )}
        <polyline
          points={points.map((point, index) => `${x(index)},${y(point.score)}`).join(' ')}
          fill="none"
          stroke={LINE}
          strokeWidth={2}
          strokeLinejoin="round"
          strokeLinecap="round"
        />
        {points.map((point, index) =>
          points.length <= 25 || index === active || point === last ? (
            <circle
              key={point.key}
              cx={x(index)}
              cy={y(point.score)}
              r={4}
              fill={LINE}
              stroke="#ffffff"
              strokeWidth={2}
            />
          ) : null,
        )}
        <text
          x={x(points.length - 1) + 10}
          y={y(last.score) + 4}
          fontSize={13}
          fontWeight={600}
          fill="#191919"
        >
          {format(last.score)}
        </text>
        <text x={LEFT} y={HEIGHT - 6} fontSize={12} fill={TEXT}>
          {points[0].name}
        </text>
        {points.length > 1 && (
          <text x={WIDTH - RIGHT} y={HEIGHT - 6} textAnchor="end" fontSize={12} fill={TEXT}>
            {last.name}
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
            {format(shown.score)}
          </Typography>
          <Typography variant="caption" color="text.secondary" component="div">
            {shown.details}
          </Typography>
          <Typography variant="caption" color="text.secondary" component="div">
            {shown.name}
          </Typography>
        </Box>
      )}
    </Box>
  )
}

/** Score of the unchanged function in every run. `runs` come newest first. */
const ScoreChart: React.FC<{ runs: RunSummary[] }> = ({ runs }) => {
  const [latest] = runs
  return (
    <LineChart
      label={`Score over ${runs.length} test runs, latest ${formatScore(latest.initial_score)}, target ${formatScore(latest.target_score)}`}
      target={latest.target_score}
      points={[...runs].reverse().map((run) => ({
        key: run.run_id,
        score: run.initial_score,
        name: formatTime(run.timestamp),
        details: `Target ${formatScore(run.target_score)}, ${run.case_count} cases`,
      }))}
    />
  )
}

export default ScoreChart
