import { useEffect, useRef, useState } from 'react'
import { Box, Typography, useTheme } from '@mui/material'
import { RunSummary } from '../services/api'
import { formatDate, formatScore, formatTime } from '../format'
import { chartColors } from '../theme'

// The drawing is as wide as its place, so that text keeps its size on phones.
const MAX_WIDTH = 720
const HEIGHT = 220
const LEFT = 36
const RIGHT = 48
const TOP = 14
const BOTTOM = 26

interface Point {
  key: string
  /** 0 to 1, or to `max`. */
  score: number
  /** Text below the chart, for example the time. */
  name: string
  /** Used on narrow screens, if the name is long. */
  shortName?: string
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

/** The width of the element with `ref`. */
export const useWidth = () => {
  const ref = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(MAX_WIDTH)
  useEffect(() => {
    if (!ref.current || !('ResizeObserver' in window)) return
    const observer = new ResizeObserver(([entry]) => setWidth(Math.round(entry.contentRect.width)))
    observer.observe(ref.current)
    return () => observer.disconnect()
  }, [])
  return { ref, width }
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
  const { ref, width } = useWidth()
  const { palette } = useTheme()
  const { line, grid } = chartColors(palette.mode)
  const muted = palette.text.secondary
  const x = (index: number) =>
    points.length === 1
      ? (LEFT + width - RIGHT) / 2
      : LEFT + (index / (points.length - 1)) * (width - LEFT - RIGHT)
  const y = (score: number) => TOP + (1 - score / max) * (HEIGHT - TOP - BOTTOM)

  const last = points[points.length - 1]
  const nameOf = (point: Point) => (width < 480 && point.shortName) || point.name
  const shown = active === null ? null : points[active]

  const pick = (event: React.MouseEvent<SVGSVGElement>) => {
    const box = event.currentTarget.getBoundingClientRect()
    const position = ((event.clientX - box.left) / box.width) * width
    const share = (position - LEFT) / (width - LEFT - RIGHT)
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
    <Box ref={ref} sx={{ position: 'relative', maxWidth: MAX_WIDTH }}>
      <svg
        viewBox={`0 0 ${width} ${HEIGHT}`}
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
            <line x1={LEFT} x2={width - RIGHT} y1={y(tick)} y2={y(tick)} stroke={grid} />
            <text x={LEFT - 8} y={y(tick) + 4} textAnchor="end" fontSize={12} fill={muted}>
              {formatTick(tick)}
            </text>
          </g>
        ))}
        {target !== undefined && (
          <>
            <line
              x1={LEFT}
              x2={width - RIGHT}
              y1={y(target)}
              y2={y(target)}
              stroke={muted}
              strokeWidth={1.5}
              strokeDasharray="6 4"
            />
            <text x={LEFT + 4} y={y(target) - 6} fontSize={12} fill={muted}>
              Target {formatScore(target)}
            </text>
          </>
        )}
        {active !== null && (
          <line x1={x(active)} x2={x(active)} y1={TOP} y2={HEIGHT - BOTTOM} stroke={muted} />
        )}
        <polyline
          points={points.map((point, index) => `${x(index)},${y(point.score)}`).join(' ')}
          fill="none"
          stroke={line}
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
              fill={line}
              stroke={palette.background.paper}
              strokeWidth={2}
            />
          ) : null,
        )}
        <text
          x={x(points.length - 1) + 10}
          y={y(last.score) + 4}
          fontSize={13}
          fontWeight={600}
          fill={palette.text.primary}
        >
          {format(last.score)}
        </text>
        <text x={LEFT} y={HEIGHT - 6} fontSize={12} fill={muted}>
          {nameOf(points[0])}
        </text>
        {points.length > 1 && (
          <text x={width - RIGHT} y={HEIGHT - 6} textAnchor="end" fontSize={12} fill={muted}>
            {nameOf(last)}
          </text>
        )}
      </svg>
      {shown && active !== null && (
        <Box
          role="status"
          sx={{
            position: 'absolute',
            top: 0,
            left: `${(x(active) / width) * 100}%`,
            transform:
              active > (points.length - 1) / 2
                ? 'translateX(calc(-100% - 8px))'
                : 'translateX(8px)',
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
        shortName: formatDate(run.timestamp),
        details: `Target ${formatScore(run.target_score)}, ${run.case_count} cases`,
      }))}
    />
  )
}

export default ScoreChart
