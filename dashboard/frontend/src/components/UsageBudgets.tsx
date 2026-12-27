/** Budgets and prices: everybody sees them, admins change them. */
import { useState } from 'react'
import {
  Box,
  Button,
  Checkbox,
  Chip,
  FormControlLabel,
  LinearProgress,
  MenuItem,
  TextField,
  Typography,
} from '@mui/material'
import {
  addBudget,
  Budget,
  deleteBudget,
  deletePrice,
  getBudgets,
  getFunctions,
  getPrices,
  setPrice,
} from '../services/api'
import { useAttempt, useLoad } from '../hooks'
import { useSession } from '../session'
import { formatMoney, formatTokens } from '../usageFormat'
import { DataTable, ErrorAlert, Section } from './ui'

const FORM = { mt: 2, display: 'flex', gap: 2, flexWrap: 'wrap', alignItems: 'flex-start' }

export const STATES = {
  ok: { label: 'OK', color: 'success' },
  warning: { label: 'Nearly used up', color: 'warning' },
  exceeded: { label: 'Used up', color: 'error' },
  unknown: { label: 'Usage unknown', color: 'error' },
} as const

export const Spent: React.FC<{ budget: Budget }> = ({ budget }) => {
  if (budget.spent === null) return <>Starts anew with every run</>
  const { spent, amount, unit, unknown, state, description } = budget
  const text = unit === 'cost' ? formatMoney(spent) : `${formatTokens(spent)} tokens`
  return (
    <Box sx={{ minWidth: 160 }}>
      {unknown && 'at least '}
      {text} ({Math.round((spent / amount) * 100)}%)
      <LinearProgress
        variant="determinate"
        value={Math.min(100, (spent / amount) * 100)}
        color={state === 'ok' ? 'primary' : STATES[state].color}
        aria-label={`Used of ${description}`}
        sx={{ mt: 0.5, height: 6, borderRadius: 3 }}
      />
    </Box>
  )
}

const loadBudgets = async () => {
  const [budgets, functions] = await Promise.all([getBudgets(), getFunctions()])
  return { budgets, functions }
}

export const Budgets: React.FC = () => {
  const { can } = useSession()
  const { data, error: loadError, reload } = useLoad(loadBudgets)
  const { error, attempt } = useAttempt()
  const [amount, setAmount] = useState('')
  const [unit, setUnit] = useState('tokens')
  const [period, setPeriod] = useState('day')
  const [covers, setCovers] = useState<'tests' | 'calls'>('tests')
  const [functionId, setFunctionId] = useState('')
  const [warnAt, setWarnAt] = useState('80')
  const [allowUnknown, setAllowUnknown] = useState(false)

  const change = (action: () => Promise<unknown>) =>
    attempt(async () => {
      await action()
      await reload()
    })

  const add = (event: React.FormEvent) => {
    event.preventDefault()
    change(async () => {
      await addBudget({
        amount: Number(amount),
        unit,
        period,
        function_id: functionId,
        warn_at: Number(warnAt) / 100,
        unknown_usage: allowUnknown ? 'allow' : 'stop',
        covers,
      })
      setAmount('')
    })
  }

  return (
    <Section title="Budgets">
      <Typography variant="body2" color="text.secondary" gutterBottom>
        Tests, scoring, prompt improvements and generated test cases stop before the next LLM call
        when a budget is used up. A budget for ordinary calls of your functions only warns: they are
        never stopped. Days and months are in UTC.
      </Typography>
      <ErrorAlert message={error ?? loadError} />
      {data?.budgets.length === 0 && <Typography>There are no budgets yet.</Typography>}
      {data && data.budgets.length > 0 && (
        <DataTable
          label="Budgets"
          rows={data.budgets}
          rowKey={(budget) => String(budget.id)}
          columns={[
            { label: 'Budget', longText: true, value: (budget) => budget.description },
            { label: 'Used', value: (budget) => <Spent budget={budget} /> },
            {
              label: 'State',
              value: ({ state }) => (
                <Chip size="small" variant="outlined" {...STATES[state]} />
              ),
            },
            { label: 'Warns at', align: 'right', value: (b) => `${Math.round(b.warn_at * 100)}%` },
            {
              label: 'Unknown usage',
              value: (budget) => (budget.unknown_usage === 'allow' ? 'goes on' : 'stops'),
            },
            {
              label: 'When used up',
              value: (budget) => (budget.covers === 'calls' ? 'warns' : 'stops'),
            },
            ...(can('admin')
              ? [
                  {
                    label: '',
                    align: 'right' as const,
                    value: (budget: Budget) => (
                      <Button
                        size="small"
                        color="error"
                        aria-label={`Delete the budget ${budget.description}`}
                        onClick={() => change(() => deleteBudget(budget.id))}
                      >
                        Delete
                      </Button>
                    ),
                  },
                ]
              : []),
          ]}
        />
      )}
      {can('admin') && (
        <Box component="form" onSubmit={add} sx={FORM}>
          <TextField
            size="small"
            type="number"
            label="Amount"
            value={amount}
            onChange={(event) => setAmount(event.target.value)}
            inputProps={{ min: 0, step: 'any' }}
            sx={{ width: 140 }}
            required
          />
          <TextField
            select
            size="small"
            label="Unit"
            value={unit}
            onChange={(event) => setUnit(event.target.value)}
            sx={{ minWidth: 120 }}
          >
            <MenuItem value="tokens">Tokens</MenuItem>
            <MenuItem value="cost">US dollars</MenuItem>
          </TextField>
          <TextField
            select
            size="small"
            label="For"
            value={covers}
            onChange={(event) => {
              const chosen = event.target.value as 'tests' | 'calls'
              setCovers(chosen)
              // Ordinary calls belong to no run.
              if (chosen === 'calls' && period === 'run') setPeriod('day')
            }}
            sx={{ minWidth: 160 }}
          >
            <MenuItem value="tests">Testing</MenuItem>
            <MenuItem value="calls">Ordinary calls (only warns)</MenuItem>
          </TextField>
          <TextField
            select
            size="small"
            label="For each"
            value={period}
            onChange={(event) => setPeriod(event.target.value)}
            sx={{ minWidth: 120 }}
          >
            <MenuItem value="run" disabled={covers === 'calls'}>
              Run
            </MenuItem>
            <MenuItem value="day">Day</MenuItem>
            <MenuItem value="month">Month</MenuItem>
          </TextField>
          <TextField
            select
            size="small"
            label="Function"
            value={functionId}
            onChange={(event) => setFunctionId(event.target.value)}
            SelectProps={{ displayEmpty: true }}
            InputLabelProps={{ shrink: true }}
            sx={{ minWidth: 160 }}
          >
            <MenuItem value="">All functions</MenuItem>
            {data?.functions.map(({ id }) => (
              <MenuItem key={id} value={id}>
                {id}
              </MenuItem>
            ))}
          </TextField>
          <TextField
            size="small"
            type="number"
            label="Warn at (%)"
            value={warnAt}
            onChange={(event) => setWarnAt(event.target.value)}
            inputProps={{ min: 1, max: 100 }}
            sx={{ width: 120 }}
            required
          />
          {covers === 'tests' && (
            <FormControlLabel
              label="Go on when usage or prices are unknown"
              control={
                <Checkbox
                  checked={allowUnknown}
                  onChange={(event) => setAllowUnknown(event.target.checked)}
                />
              }
            />
          )}
          <Button type="submit" variant="outlined">
            Add budget
          </Button>
        </Box>
      )}
    </Section>
  )
}

const PRICE_FIELDS = [
  { name: 'input', label: 'Input' },
  { name: 'output', label: 'Output' },
  { name: 'cached', label: 'Cached input' },
  { name: 'write', label: 'Cache write' },
] as const

const NO_PRICE = { model: '', input: '', output: '', cached: '', write: '' }

interface PricesProps {
  missing: string[]
  /** Costs are computed from the prices, so the page has to load them again. */
  onChange: () => Promise<void>
}

export const Prices: React.FC<PricesProps> = ({ missing, onChange }) => {
  const { can } = useSession()
  const { data: prices, error: loadError, reload } = useLoad(getPrices)
  const { error, attempt } = useAttempt()
  const [form, setForm] = useState(NO_PRICE)

  const change = (action: () => Promise<unknown>) =>
    attempt(async () => {
      await action()
      await Promise.all([reload(), onChange()])
    })

  const save = (event: React.FormEvent) => {
    event.preventDefault()
    const optional = (value: string) => (value === '' ? null : Number(value))
    change(async () => {
      await setPrice({
        model: form.model,
        input_price: Number(form.input),
        output_price: Number(form.output),
        cached_input_price: optional(form.cached),
        cache_write_price: optional(form.write),
      })
      setForm(NO_PRICE)
    })
  }

  const money = (price: number | null) => (price === null ? '-' : formatMoney(price))

  return (
    <Section title="Prices">
      <Typography variant="body2" color="text.secondary" gutterBottom>
        US dollars for a million tokens. Copy them from your provider: AutoPromptix does not know
        any. They also apply to earlier usage.
      </Typography>
      {missing.length > 0 && (
        <Typography variant="body2" gutterBottom>
          Without a price: {missing.join(', ')}
        </Typography>
      )}
      <ErrorAlert message={error ?? loadError} />
      {prices && prices.length > 0 && (
        <DataTable
          label="Prices"
          rows={prices}
          rowKey={(price) => price.model}
          columns={[
            { label: 'Model', longText: true, value: (price) => price.model },
            { label: 'Input', align: 'right', value: (price) => money(price.input_price) },
            { label: 'Output', align: 'right', value: (price) => money(price.output_price) },
            {
              label: 'Cached input',
              align: 'right',
              value: (price) => money(price.cached_input_price),
            },
            {
              label: 'Cache write',
              align: 'right',
              value: (price) => money(price.cache_write_price),
            },
            ...(can('admin')
              ? [
                  {
                    label: '',
                    align: 'right' as const,
                    value: ({ model }: { model: string }) => (
                      <Button
                        size="small"
                        color="error"
                        aria-label={`Delete the price of ${model}`}
                        onClick={() => change(() => deletePrice(model))}
                      >
                        Delete
                      </Button>
                    ),
                  },
                ]
              : []),
          ]}
        />
      )}
      {can('admin') && (
        <Box component="form" onSubmit={save} sx={FORM}>
          <TextField
            size="small"
            label="Model"
            value={form.model}
            onChange={(event) => setForm({ ...form, model: event.target.value })}
            required
          />
          {PRICE_FIELDS.map(({ name, label }) => (
            <TextField
              key={name}
              size="small"
              type="number"
              label={label}
              value={form[name]}
              onChange={(event) => setForm({ ...form, [name]: event.target.value })}
              inputProps={{ min: 0, step: 'any' }}
              sx={{ width: 140 }}
              required={name === 'input' || name === 'output'}
            />
          ))}
          <Button type="submit" variant="outlined">
            Save price
          </Button>
        </Box>
      )}
    </Section>
  )
}
