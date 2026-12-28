import { useState } from 'react'
import { Alert, Box, Button, Checkbox, FormControlLabel, TextField, Typography } from '@mui/material'
import {
  CaseFields,
  casesFromCalls,
  changePoolCases,
  Classification,
  classifyCases,
  GeneratedCases,
  generateCases,
  PoolDetails,
  Priorities,
  prioritizeCases,
} from '../services/api'
import { shortValue } from '../format'
import { useAttempt } from '../hooks'
import PoolCaseDialog from './PoolCaseDialog'
import { CASE_COLUMNS, CaseLabels } from './PoolCases'
import { Column, DataTable, ErrorAlert } from './ui'

/** Proposals with their position, which identifies them. */
interface Item<T> {
  index: number
  value: T
}

interface ProposalsProps<T> {
  label: string
  proposals: T[]
  columns: Column<T>[]
  accepted: Set<number>
  onAccept: (accepted: Set<number>) => void
}

/** A table in which a person ticks what is right. Nothing is ticked at first. */
const Proposals = <T,>({ label, proposals, columns, accepted, onAccept }: ProposalsProps<T>) => {
  const toggle = (index: number) => {
    const next = new Set(accepted)
    if (!next.delete(index)) next.add(index)
    onAccept(next)
  }
  const all = accepted.size === proposals.length

  return (
    <>
      <FormControlLabel
        control={
          <Checkbox
            checked={all}
            indeterminate={accepted.size > 0 && !all}
            onChange={() => onAccept(new Set(all ? [] : proposals.keys()))}
          />
        }
        label="Select all"
      />
      <DataTable<Item<T>>
        label={label}
        rows={proposals.map((value, index) => ({ index, value }))}
        rowKey={({ index }) => String(index)}
        columns={[
          {
            label: 'Accept',
            value: ({ index }) => (
              <Checkbox
                size="small"
                checked={accepted.has(index)}
                onChange={() => toggle(index)}
                inputProps={{ 'aria-label': `Accept proposal ${index + 1}` }}
              />
            ),
          },
          ...columns.map((column) => ({
            ...column,
            value: ({ value }: Item<T>) => column.value(value),
          })),
        ]}
      />
    </>
  )
}

interface Props {
  pool: PoolDetails
  reload: () => Promise<void>
}

/** Runs one action at a time. */
const useWork = () => {
  const [busy, setBusy] = useState(false)
  const { error, attempt } = useAttempt()
  const work = async (action: () => Promise<void>) => {
    setBusy(true)
    await attempt(action)
    setBusy(false)
  }
  return { busy, error, work }
}

interface NewCasesProps extends Props {
  explanation: string
  /** What the button says. */
  action: string
  /** What the version of the pool is called afterwards. */
  what: string
  find: (count: number) => Promise<GeneratedCases>
  /** The settings that only this kind of proposal has. */
  children: React.ReactNode
}

/** Proposes new cases. They enter the pool only when a person accepts them. */
const NewCases: React.FC<NewCasesProps> = (props) => {
  const { pool, reload, explanation, action, what, find, children } = props
  const [count, setCount] = useState('10')
  const [cases, setCases] = useState<Partial<CaseFields>[]>([])
  const [accepted, setAccepted] = useState(new Set<number>())
  const [message, setMessage] = useState<{ text: string; warning: boolean } | null>(null)
  const [editing, setEditing] = useState<number | null>(null)
  const { busy, error, work } = useWork()

  const generate = (event: React.FormEvent) => {
    event.preventDefault()
    work(async () => {
      const found = await find(Number(count))
      setCases(found.cases)
      setAccepted(new Set())
      setMessage({ text: found.message, warning: Boolean(found.is_mock) })
    })
  }

  const accept = () =>
    work(async () => {
      const add = cases.filter((_, index) => accepted.has(index))
      await changePoolCases(pool.name, { add, note: `${what} accepted: ${add.length}` })
      setCases(cases.filter((_, index) => !accepted.has(index)))
      setAccepted(new Set())
      setMessage({ text: `Cases added: ${add.length}`, warning: false })
      await reload()
    })

  return (
    <Box>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
        {explanation}
      </Typography>
      <Box
        component="form"
        onSubmit={generate}
        sx={{ display: 'flex', flexWrap: 'wrap', gap: 2, mb: 2, alignItems: 'flex-start' }}
      >
        <TextField
          size="small"
          label="Number of cases"
          type="number"
          inputProps={{ min: 1, max: 50 }}
          value={count}
          onChange={(event) => setCount(event.target.value)}
          sx={{ width: 140 }}
        />
        {children}
        <Button type="submit" variant="contained" disabled={busy}>
          {busy ? 'Please wait' : action}
        </Button>
      </Box>
      <ErrorAlert message={error} />
      {message && (
        <Alert severity={message.warning ? 'warning' : 'info'} sx={{ mb: 2 }}>
          {message.text}
        </Alert>
      )}
      {cases.length > 0 && (
        <>
          <Proposals
            label="Proposed cases"
            proposals={cases}
            accepted={accepted}
            onAccept={setAccepted}
            columns={[
              ...CASE_COLUMNS,
              {
                label: 'Actions',
                value: (item) => (
                  <Button size="small" onClick={() => setEditing(cases.indexOf(item))}>
                    Correct
                  </Button>
                ),
              },
            ]}
          />
          <Button
            variant="contained"
            onClick={accept}
            disabled={busy || accepted.size === 0}
            sx={{ mt: 2 }}
          >
            Add {accepted.size} accepted
          </Button>
        </>
      )}
      {editing !== null && (
        <PoolCaseDialog
          title={`Proposal ${editing + 1}`}
          initial={cases[editing]}
          onClose={() => setEditing(null)}
          onSave={async (fields) => {
            setCases(cases.map((old, index) => (index === editing ? fields : old)))
            setAccepted(new Set(accepted).add(editing))
          }}
        />
      )}
    </Box>
  )
}

/** The LLM writes new cases. */
export const GenerateCases: React.FC<Props> = (props) => {
  const [instructions, setInstructions] = useState('')
  return (
    <NewCases
      {...props}
      explanation="The LLM writes cases from the description and the prompt of the function that uses this pool, and from the cases that exist. Its expected outputs can be wrong, so nothing is added before you accept it."
      action="Generate"
      what="Generated cases"
      find={(count) => generateCases(props.pool.name, count, instructions)}
    >
      <TextField
        size="small"
        label="What they should be about (optional)"
        multiline
        value={instructions}
        onChange={(event) => setInstructions(event.target.value)}
        sx={{ flexGrow: 1, minWidth: 240 }}
      />
    </NewCases>
  )
}

/** Takes new cases from what the function was really asked. */
export const CasesFromCalls: React.FC<Props> = (props) => {
  const [functionId, setFunctionId] = useState('')
  const [onlyFailed, setOnlyFailed] = useState(false)
  return (
    <NewCases
      {...props}
      explanation="Proposes inputs that the function was really called with, without an LLM: calls that raised an error first, then different kinds of input. The expected output is what the function answered, so correct it where the answer was wrong."
      action="Look at calls"
      what="Cases from calls"
      find={(count) => casesFromCalls(props.pool.name, count, functionId.trim(), onlyFailed)}
    >
      <TextField
        size="small"
        label="Function (default: the one that uses the pool)"
        value={functionId}
        onChange={(event) => setFunctionId(event.target.value)}
        sx={{ flexGrow: 1, minWidth: 240 }}
      />
      <FormControlLabel
        control={
          <Checkbox
            checked={onlyFailed}
            onChange={(event) => setOnlyFailed(event.target.checked)}
          />
        }
        label="Only calls that raised an error"
      />
    </NewCases>
  )
}

interface CaseChangesProps<T> extends Props {
  explanation: string
  label: string
  overwriteLabel: string
  /** What the version of the pool is called afterwards. */
  what: string
  /** Each is a button. The first is the usual one. */
  ways: { label: string; find: (overwrite: boolean) => Promise<{ changes: T[]; message: string }> }[]
  columns: Column<T>[]
  toUpdate: (change: T) => Partial<CaseFields>
}

/** Proposes changes of existing cases. A person ticks those to make. */
const CaseChanges = <T extends { id: string }>(props: CaseChangesProps<T>) => {
  const { pool, reload, explanation, label, overwriteLabel, what, ways, columns, toUpdate } = props
  const [found, setFound] = useState<{ changes: T[]; message: string } | null>(null)
  const [version, setVersion] = useState(pool.version)
  const [accepted, setAccepted] = useState(new Set<number>())
  const [overwrite, setOverwrite] = useState(false)
  const { busy, error, work } = useWork()

  const accept = () =>
    work(async () => {
      const update = (found?.changes ?? [])
        .filter((_, index) => accepted.has(index))
        .map((change) => ({ id: change.id, ...toUpdate(change) }))
      await changePoolCases(pool.name, {
        update,
        note: `${what}: ${update.length}`,
        base_version: version,
      })
      setFound(null)
      await reload()
    })

  return (
    <Box>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
        {explanation}
      </Typography>
      <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 2, mb: 2, alignItems: 'center' }}>
        {ways.map((way, index) => (
          <Button
            key={way.label}
            variant={index === 0 ? 'contained' : 'outlined'}
            disabled={busy}
            onClick={() =>
              work(async () => {
                setVersion(pool.version)
                setFound(await way.find(overwrite))
                setAccepted(new Set())
              })
            }
          >
            {busy && index === 0 ? 'Please wait' : way.label}
          </Button>
        ))}
        <FormControlLabel
          control={
            <Checkbox
              checked={overwrite}
              onChange={(event) => setOverwrite(event.target.checked)}
            />
          }
          label={overwriteLabel}
        />
      </Box>
      <ErrorAlert message={error} />
      {found && (
        <Alert severity="info" sx={{ mb: 2 }}>
          {found.message}
        </Alert>
      )}
      {found && found.changes.length > 0 && (
        <>
          <Proposals
            label={label}
            proposals={found.changes}
            accepted={accepted}
            onAccept={setAccepted}
            columns={columns}
          />
          <Button
            variant="contained"
            onClick={accept}
            disabled={busy || accepted.size === 0}
            sx={{ mt: 2 }}
          >
            Change {accepted.size} accepted
          </Button>
        </>
      )}
    </Box>
  )
}

/** Proposes categories and tags, by the LLM or by rules. */
export const ClassifyCases: React.FC<Props> = (props) => {
  const by = (method: 'auto' | 'rules') => async (overwrite: boolean) => {
    const found = await classifyCases(props.pool.name, method, overwrite)
    const start = found.method === 'rules' ? 'By rules, without an LLM: ' : ''
    return { ...found, message: start + found.message }
  }
  return (
    <CaseChanges<Classification['changes'][number]>
      {...props}
      explanation="Categories and tags show which kinds of input the pool covers. Rules look at the form of the input: its length, its language, whether it is a question. The LLM also understands what it is about."
      label="Proposed categories"
      overwriteLabel="Also cases that have a category"
      what="Cases classified"
      ways={[
        { label: 'Classify', find: by('auto') },
        { label: 'By rules only', find: by('rules') },
      ]}
      columns={[
        { label: 'Input', longText: true, value: (change) => shortValue(change.input) },
        { label: 'Before', value: ({ before }) => <CaseLabels value={before} /> },
        { label: 'After', value: ({ category, tags }) => <CaseLabels value={{ category, tags }} /> },
      ]}
      toUpdate={({ category, tags }) => ({ category, tags })}
    />
  )
}

/** Proposes which cases matter most, from what the recorded test runs show. */
export const PrioritizeCases: React.FC<Props> = (props) => (
  <CaseChanges<Priorities['changes'][number]>
    {...props}
    explanation="Cases with a high priority run first, and can run alone, for example on every commit. High: what failed lately, attempts to change the instructions, and one case of every kind. Low: repetitions, and what passed in every run. This needs no LLM."
    label="Proposed priorities"
    overwriteLabel="Also cases with another priority than normal"
    what="Priorities changed"
    ways={[{ label: 'Propose priorities', find: (o) => prioritizeCases(props.pool.name, o) }]}
    columns={[
      { label: 'Input', longText: true, value: (change) => shortValue(change.input) },
      { label: 'Before', value: (change) => change.before },
      { label: 'After', value: (change) => change.priority },
      { label: 'Why', longText: true, value: (change) => change.why },
    ]}
    toUpdate={({ priority }) => ({ priority })}
  />
)
