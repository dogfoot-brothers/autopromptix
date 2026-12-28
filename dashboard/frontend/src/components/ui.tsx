/** Building blocks that the pages share. dashboard/README.md describes them. */
import { useEffect } from 'react'
import {
  Alert,
  Box,
  Button,
  Card,
  CardContent,
  CircularProgress,
  SvgIconProps,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Typography,
} from '@mui/material'

type Icon = React.ComponentType<SvgIconProps>

export const Loading: React.FC = () => (
  <Box display="flex" justifyContent="center" alignItems="center" minHeight="240px">
    <CircularProgress size={36} aria-label="Loading" />
  </Box>
)

interface ErrorAlertProps {
  message: string | null
  /** Offers to try again, for data that could not be loaded. */
  onRetry?: () => void
}

/** Shows nothing while there is no message. */
export const ErrorAlert: React.FC<ErrorAlertProps> = ({ message, onRetry }) =>
  message ? (
    <Alert
      severity="error"
      sx={{ mb: 3 }}
      action={
        onRetry && (
          <Button color="inherit" size="small" onClick={onRetry}>
            Try again
          </Button>
        )
      }
    >
      {message}
    </Alert>
  ) : null

interface PageHeaderProps {
  title: string
  subtitle?: string
  icon?: Icon
  /** Shown at the right, for example a button. On a phone it comes below. */
  action?: React.ReactNode
}

/** The heading of a page, which also names the browser tab. */
export const PageHeader: React.FC<PageHeaderProps> = ({ title, subtitle, icon: Icon, action }) => {
  useEffect(() => {
    document.title = `${title} - AutoPromptix`
  }, [title])

  return (
    <Box
      sx={{
        mb: 3,
        display: 'flex',
        flexWrap: 'wrap',
        alignItems: 'flex-start',
        justifyContent: 'space-between',
        gap: 2,
      }}
    >
      <Box sx={{ minWidth: 0 }}>
        <Box display="flex" alignItems="center" gap={1.25}>
          {Icon && <Icon sx={{ color: 'text.secondary' }} />}
          <Typography variant="h4" component="h1" sx={{ overflowWrap: 'anywhere' }}>
            {title}
          </Typography>
        </Box>
        {subtitle && (
          <Typography color="text.secondary" sx={{ mt: 0.5, overflowWrap: 'anywhere' }}>
            {subtitle}
          </Typography>
        )}
      </Box>
      {action}
    </Box>
  )
}

interface SectionProps {
  title: string
  children: React.ReactNode
  /** Lets links lead to this section. */
  id?: string
  /** Shown at the right of the title. */
  action?: React.ReactNode
}

export const Section: React.FC<SectionProps> = ({ title, children, id, action }) => (
  // The margin keeps the title below the top bar when a link leads here.
  <Card id={id} component="section" aria-label={title} sx={{ mb: 3, scrollMarginTop: 72 }}>
    <CardContent sx={{ p: { xs: 2, sm: 3 }, '&:last-child': { pb: { xs: 2, sm: 3 } } }}>
      <Box
        sx={{
          mb: 1.5,
          display: 'flex',
          flexWrap: 'wrap',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 1,
        }}
      >
        <Typography variant="h6" component="h2">
          {title}
        </Typography>
        {action}
      </Box>
      {children}
    </CardContent>
  </Card>
)

interface EmptyStateProps {
  icon: Icon
  title: string
  children: React.ReactNode
  action?: React.ReactNode
}

export const EmptyState: React.FC<EmptyStateProps> = ({ icon: Icon, title, children, action }) => (
  <Card>
    <CardContent sx={{ textAlign: 'center', py: 6 }}>
      <Icon sx={{ fontSize: 40, color: 'text.secondary', mb: 1 }} />
      <Typography variant="h6" component="p" gutterBottom>
        {title}
      </Typography>
      <Typography variant="body2" color="text.secondary" component="div">
        {children}
      </Typography>
      {action && <Box sx={{ mt: 3 }}>{action}</Box>}
    </CardContent>
  </Card>
)

/** A card in a grid. */
export const HoverCard: React.FC<{ children: React.ReactNode }> = ({ children }) => (
  <Card
    sx={{
      height: '100%',
      display: 'flex',
      flexDirection: 'column',
      transition: 'border-color 0.15s',
      '&:hover': { borderColor: 'primary.main' },
    }}
  >
    {children}
  </Card>
)

export const CardDescription: React.FC<{ children?: string }> = ({ children }) => (
  <Typography
    variant="body2"
    color="text.secondary"
    sx={{ mb: 2, minHeight: 40, overflowWrap: 'anywhere' }}
  >
    {children || 'No description'}
  </Typography>
)

interface PromptTextProps {
  children: React.ReactNode
  /** Names the text for screen readers, if no heading does. */
  label?: string
}

/** Prompts and values, with their line breaks. */
export const PromptText: React.FC<PromptTextProps> = ({ children, label }) => (
  <Box
    component="pre"
    role={label && 'group'}
    aria-label={label}
    sx={{
      m: 0,
      p: 1.5,
      bgcolor: 'code',
      borderRadius: 1,
      fontFamily: 'inherit',
      fontSize: 14,
      lineHeight: 1.6,
      whiteSpace: 'pre-wrap',
      overflowWrap: 'anywhere',
    }}
  >
    {children}
  </Box>
)

export interface Column<Row> {
  label: string
  value: (row: Row) => React.ReactNode
  align?: 'right'
  /** For free text: keeps line breaks and wraps long words. */
  longText?: boolean
  /** Leaves the column out on phones, if another one says the same. */
  hideOnPhone?: boolean
}

export interface DataTableProps<Row> {
  label: string
  columns: Column<Row>[]
  rows: Row[]
  rowKey: (row: Row) => string
  /**
   * On phones, `stack` shows every row as a block with a line for each column. `table` keeps the
   * columns: for a few narrow ones.
   */
  phone?: 'stack' | 'table'
  /** Shown in place of the table if there are no rows. */
  empty?: string
}

/** Only for screen readers. */
export const visuallyHidden = {
  position: 'absolute',
  // In `sx`, a plain 1 means the whole width.
  width: '1px',
  height: '1px',
  overflow: 'hidden',
  clipPath: 'inset(50%)',
  whiteSpace: 'nowrap',
} as const

/** Turns the table into blocks. The roles in the markup keep it a table for screen readers. */
const STACKED = {
  '& table, & tbody': { display: 'block' },
  '& thead': visuallyHidden,
  '& tr': {
    display: 'block',
    py: 1,
    borderBottom: '1px solid',
    borderColor: 'divider',
    '&:last-of-type': { borderBottom: 0 },
  },
  '& td': {
    display: 'flex',
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'baseline',
    gap: 2,
    border: 0,
    px: 0,
    py: 0.5,
    textAlign: 'right',
    '&:empty': { display: 'none' },
    '&[data-label]::before': {
      content: 'attr(data-label)',
      color: 'text.secondary',
      flexShrink: 0,
      fontSize: '0.8125rem',
      fontWeight: 600,
      textAlign: 'left',
    },
  },
  '& td[data-long]': { display: 'block', textAlign: 'left', '&::before': { display: 'block' } },
}

/** Brings the columns closer together. */
const NARROW = { '& th, & td': { px: 0.5 } }

export const DataTable = <Row,>({
  label,
  columns,
  rows,
  rowKey,
  phone = 'stack',
  empty,
}: DataTableProps<Row>) => {
  const hidden = (column: Column<Row>) =>
    column.hideOnPhone ? { display: { xs: 'none', sm: 'table-cell' } } : {}

  if (empty && rows.length === 0) return <Typography color="text.secondary">{empty}</Typography>

  return (
    <TableContainer
      sx={(theme) => ({ [theme.breakpoints.down('sm')]: phone === 'stack' ? STACKED : NARROW })}
    >
      <Table size="small" aria-label={label} role="table">
        <TableHead role="rowgroup">
          <TableRow role="row">
            {columns.map((column) => (
              <TableCell
                key={column.label}
                align={column.align}
                role="columnheader"
                sx={hidden(column)}
              >
                {column.label}
              </TableCell>
            ))}
          </TableRow>
        </TableHead>
        <TableBody role="rowgroup">
          {rows.map((row) => (
            <TableRow key={rowKey(row)} role="row" sx={{ verticalAlign: 'top' }}>
              {columns.map((column) => (
                <TableCell
                  key={column.label}
                  align={column.align}
                  role="cell"
                  data-label={column.label || undefined}
                  data-long={column.longText || undefined}
                  sx={{
                    ...(column.align === 'right' && { fontVariantNumeric: 'tabular-nums' }),
                    ...(column.longText && {
                      whiteSpace: 'pre-wrap',
                      overflowWrap: 'anywhere',
                      minWidth: 140,
                    }),
                    ...hidden(column),
                  }}
                >
                  {column.value(row)}
                </TableCell>
              ))}
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </TableContainer>
  )
}
