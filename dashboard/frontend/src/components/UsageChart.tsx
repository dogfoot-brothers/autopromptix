import { useState } from 'react'
import { Box, Typography, useTheme } from '@mui/material'
import { chartColors } from '../theme'
import { axisMaximum } from '../usageFormat'
import { useWidth } from './ScoreChart'

const MAX_WIDTH = 720
const HEIGHT = 220
const LEFT = 56
const RIGHT = 8
const TOP = 14
const BOTTOM = 26
const GAP = 2
const MAX_COLUMN = 24

export interface Column {
  id: string
  /** The day or the time. */
  label: string
  value: number
  /** The value in words, also when it is unknown. */
  text: string
  details: string
}

interface Props {
  label: string
  /** One for each day or call, oldest first. */
  columns: Column[]
  /** Below the first and the last column, if their labels are too long for a phone. */
  ends?: [string, string]
  /** For the axis. */
  format: (value: number) => string
}

/** A column for each day or call. The page also has to show the numbers in a table. */
const UsageChart: React.FC<Props> = ({ label, columns, ends, format }) => {
  const [active, setActive] = useState<number | null>(null)
  const { ref, width: total } = useWidth()
  const { palette } = useTheme()
  const { line, grid } = chartColors(palette.mode)
  const muted = palette.text.secondary
  const maximum = axisMaximum(Math.max(...columns.map((column) => column.value)))
  const slot = (total - LEFT - RIGHT) / columns.length
  const width = Math.min(slot - GAP, MAX_COLUMN)
  const center = (index: number) => LEFT + (index + 0.5) * slot
  const y = (value: number) => TOP + (1 - value / maximum) * (HEIGHT - TOP - BOTTOM)
  const base = y(0)
  const limit = (index: number) => Math.max(0, Math.min(columns.length - 1, index))
  const shown = active === null ? undefined : columns[active]

  /** Rounded at the top only, since the column starts at the axis. */
  const shape = (index: number, value: number) => {
    const [left, right] = [center(index) - width / 2, center(index) + width / 2]
    const radius = Math.min(4, width / 2, base - y(value))
    return (
      `M${left},${base}V${y(value) + radius}Q${left},${y(value)} ${left + radius},${y(value)}` +
      `H${right - radius}Q${right},${y(value)} ${right},${y(value) + radius}V${base}Z`
    )
  }

  // The whole height reacts, not only its column.
  const pick = (event: React.MouseEvent<SVGSVGElement>) => {
    const box = event.currentTarget.getBoundingClientRect()
    const position = ((event.clientX - box.left) / box.width) * total
    setActive(limit(Math.floor((position - LEFT) / slot)))
  }

  const move = (event: React.KeyboardEvent) => {
    const step = { ArrowLeft: -1, ArrowRight: 1 }[event.key]
    if (!step) return
    event.preventDefault()
    setActive((current) => limit(current === null ? columns.length - 1 : current + step))
  }

  return (
    <Box ref={ref} sx={{ position: 'relative', maxWidth: MAX_WIDTH }}>
      <svg
        viewBox={`0 0 ${total} ${HEIGHT}`}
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
        {[0, maximum / 2, maximum].map((tick) => (
          <g key={tick}>
            <line x1={LEFT} x2={total - RIGHT} y1={y(tick)} y2={y(tick)} stroke={grid} />
            <text x={LEFT - 8} y={y(tick) + 4} textAnchor="end" fontSize={12} fill={muted}>
              {format(tick)}
            </text>
          </g>
        ))}
        {columns.map(
          ({ id, value }, index) =>
            value > 0 && (
              <path
                key={id}
                d={shape(index, value)}
                fill={line}
                opacity={active === null || active === index ? 1 : 0.5}
              />
            ),
        )}
        <text x={LEFT} y={HEIGHT - 6} fontSize={12} fill={muted}>
          {ends ? ends[0] : columns[0].label}
        </text>
        <text x={total - RIGHT} y={HEIGHT - 6} textAnchor="end" fontSize={12} fill={muted}>
          {ends ? ends[1] : columns[columns.length - 1].label}
        </text>
      </svg>
      {shown && active !== null && (
        <Box
          role="status"
          sx={{
            position: 'absolute',
            top: 0,
            left: `${(center(active) / total) * 100}%`,
            transform:
              active > (columns.length - 1) / 2
                ? 'translateX(calc(-100% - 16px))'
                : 'translateX(16px)',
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
            {shown.text}
          </Typography>
          <Typography variant="caption" color="text.secondary" component="div">
            {shown.details}
          </Typography>
          <Typography variant="caption" color="text.secondary" component="div">
            {shown.label}
          </Typography>
        </Box>
      )}
    </Box>
  )
}

export default UsageChart
