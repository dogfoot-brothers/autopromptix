import { Card, CardContent, Typography } from '@mui/material'

/** One number that matters, with its name and what it means. */
const StatTile: React.FC<{ label: string; value: React.ReactNode; note?: string }> = ({
  label,
  value,
  note,
}) => (
  <Card sx={{ height: '100%' }}>
    <CardContent sx={{ p: 2, '&:last-child': { pb: 2 } }}>
      <Typography variant="body2" color="text.secondary">
        {label}
      </Typography>
      <Typography variant="h4" component="p">
        {value}
      </Typography>
      {note && (
        <Typography variant="caption" color="text.secondary">
          {note}
        </Typography>
      )}
    </CardContent>
  </Card>
)

export default StatTile
