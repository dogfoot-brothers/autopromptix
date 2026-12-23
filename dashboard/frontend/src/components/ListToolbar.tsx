import { Box, InputAdornment, MenuItem, TextField, Typography } from '@mui/material'
import SearchIcon from '@mui/icons-material/Search'

interface Choice {
  label: string
  value: string
  onChange: (value: string) => void
  options: { value: string; label: string }[]
}

interface Props {
  /** What is searched, for example "Search functions". */
  label: string
  search: string
  onSearch: (text: string) => void
  /** Filters and the order. */
  choices: Choice[]
  shown: number
  total: number
}

/** Search, filters and order above a list. Keep their values with `useUrlState`. */
const ListToolbar: React.FC<Props> = ({ label, search, onSearch, choices, shown, total }) => (
  <Box
    role="search"
    sx={{ mb: 2, display: 'flex', flexWrap: 'wrap', gap: 1.5, alignItems: 'center' }}
  >
    <TextField
      size="small"
      type="search"
      label={label}
      value={search}
      onChange={(event) => onSearch(event.target.value)}
      InputProps={{
        startAdornment: (
          <InputAdornment position="start">
            <SearchIcon fontSize="small" />
          </InputAdornment>
        ),
      }}
      sx={{ flex: '1 1 240px', maxWidth: { sm: 360 } }}
    />
    {choices.map((choice) => (
      <TextField
        key={choice.label}
        select
        size="small"
        label={choice.label}
        value={choice.value}
        onChange={(event) => choice.onChange(event.target.value)}
        sx={{ flex: { xs: '1 1 130px', sm: '0 0 auto' }, minWidth: { sm: 160 } }}
      >
        {choice.options.map((option) => (
          <MenuItem key={option.value} value={option.value}>
            {option.label}
          </MenuItem>
        ))}
      </TextField>
    ))}
    <Typography variant="body2" color="text.secondary" role="status">
      {shown === total ? `${total} in total` : `${shown} of ${total}`}
    </Typography>
  </Box>
)

export default ListToolbar
