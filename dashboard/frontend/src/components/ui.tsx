/** Building blocks that the pages share. */
import {
  Alert,
  Box,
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
  <Box display="flex" justifyContent="center" alignItems="center" minHeight="400px">
    <CircularProgress size={60} />
  </Box>
)

/** Shows nothing while there is no message. */
export const ErrorAlert: React.FC<{ message: string | null }> = ({ message }) =>
  message ? (
    <Alert severity="error" sx={{ mb: 3 }}>
      {message}
    </Alert>
  ) : null

interface PageHeaderProps {
  title: string
  subtitle?: string
  icon?: Icon
  /** Shown at the right, for example a button. */
  action?: React.ReactNode
}

export const PageHeader: React.FC<PageHeaderProps> = ({ title, subtitle, icon: Icon, action }) => (
  <Box sx={{ mb: 3 }}>
    <Box display="flex" alignItems="center" justifyContent="space-between" gap={2}>
      <Box display="flex" alignItems="center" gap={2}>
        {Icon && <Icon sx={{ fontSize: 32, color: 'primary.main' }} />}
        <Typography variant="h4" component="h1" sx={{ fontWeight: 600, overflowWrap: 'anywhere' }}>
          {title}
        </Typography>
      </Box>
      {action}
    </Box>
    {subtitle && (
      <Typography color="text.secondary" sx={{ mt: 1 }}>
        {subtitle}
      </Typography>
    )}
  </Box>
)

export const Section: React.FC<{ title: string; children: React.ReactNode }> = ({
  title,
  children,
}) => (
  <Card sx={{ mb: 3 }}>
    <CardContent sx={{ p: 3 }}>
      <Typography variant="h6" component="h2" gutterBottom>
        {title}
      </Typography>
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
      <Icon sx={{ fontSize: 80, color: 'text.disabled', mb: 2 }} />
      <Typography variant="h6" color="text.secondary" gutterBottom>
        {title}
      </Typography>
      <Typography variant="body2" color="text.secondary">
        {children}
      </Typography>
      {action && <Box sx={{ mt: 3 }}>{action}</Box>}
    </CardContent>
  </Card>
)

/** A card in a grid that lifts under the pointer. */
export const HoverCard: React.FC<{ children: React.ReactNode }> = ({ children }) => (
  <Card
    sx={{
      height: '100%',
      transition: 'transform 0.2s, box-shadow 0.2s',
      '&:hover': { transform: 'translateY(-2px)', boxShadow: '0 8px 25px rgba(0,0,0,0.15)' },
    }}
  >
    {children}
  </Card>
)

export const CardDescription: React.FC<{ children?: string }> = ({ children }) => (
  <Typography
    variant="body2"
    color="text.secondary"
    sx={{ mb: 3, minHeight: 40, lineHeight: 1.4 }}
  >
    {children || 'No description available'}
  </Typography>
)

/** Prompts and values, with their line breaks. */
export const PromptText: React.FC<{ children: string }> = ({ children }) => (
  <Box
    component="pre"
    sx={{
      m: 0,
      p: 1.5,
      bgcolor: 'grey.100',
      borderRadius: 1,
      fontFamily: 'inherit',
      fontSize: 14,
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
}

interface DataTableProps<Row> {
  label: string
  columns: Column<Row>[]
  rows: Row[]
  rowKey: (row: Row) => string
}

export const DataTable = <Row,>({ label, columns, rows, rowKey }: DataTableProps<Row>) => (
  <TableContainer>
    <Table size="small" aria-label={label}>
      <TableHead>
        <TableRow>
          {columns.map((column) => (
            <TableCell key={column.label} align={column.align}>
              {column.label}
            </TableCell>
          ))}
        </TableRow>
      </TableHead>
      <TableBody>
        {rows.map((row) => (
          <TableRow key={rowKey(row)} sx={{ verticalAlign: 'top' }}>
            {columns.map((column) => (
              <TableCell
                key={column.label}
                align={column.align}
                sx={
                  column.longText
                    ? { whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', minWidth: 140 }
                    : undefined
                }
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
