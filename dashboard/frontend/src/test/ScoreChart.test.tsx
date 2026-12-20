import { fireEvent, render, screen } from '@testing-library/react'
import { expect, it } from 'vitest'
import ScoreChart from '../components/ScoreChart'
import { RunSummary } from '../services/api'

// Newest first, as the API sends them.
const runs: RunSummary[] = [0.9, 0.5, 0.2].map((score, index) => ({
  run_id: `r${index}`,
  function_id: 'f',
  timestamp: `2026-01-0${3 - index} 00:00:00`,
  initial_score: score,
  best_score: score,
  target_score: 0.8,
  case_count: 2,
}))

it('draws the runs from oldest to newest', () => {
  const { container } = render(<ScoreChart runs={runs} />)
  const points = container.querySelector('polyline')!.getAttribute('points')!.split(' ')
  const [x, y] = [0, 1].map((axis) => points.map((point) => Number(point.split(',')[axis])))
  expect(x).toEqual([...x].sort((a, b) => a - b))
  // SVG's y axis points down: a higher score has a smaller y.
  expect(y).toEqual([...y].sort((a, b) => b - a))
  expect(screen.getByText('Target 0.80')).toBeTruthy()
})

it('shows the values of a run with the keyboard', () => {
  render(<ScoreChart runs={runs} />)
  expect(screen.queryByRole('status')).toBeNull()
  const chart = screen.getByRole('img')
  fireEvent.keyDown(chart, { key: 'ArrowLeft' })
  expect(screen.getByRole('status').textContent).toContain('0.50')
  fireEvent.keyDown(chart, { key: 'ArrowRight' })
  fireEvent.keyDown(chart, { key: 'ArrowRight' })
  expect(screen.getByRole('status').textContent).toContain('0.90')
  fireEvent.blur(chart)
  expect(screen.queryByRole('status')).toBeNull()
})
