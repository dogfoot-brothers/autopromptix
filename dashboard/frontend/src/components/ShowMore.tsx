import { useState } from 'react'
import { Button } from '@mui/material'

/** The first entries of a long list, and a button for the rest. */
export const useShowMore = <T,>(items: T[], first: number, name: string) => {
  const [all, setAll] = useState(false)
  return {
    shown: all ? items : items.slice(0, first),
    button: items.length > first && (
      <Button size="small" onClick={() => setAll(!all)} sx={{ mt: 1 }}>
        {all ? 'Show fewer' : `Show all ${items.length} ${name}`}
      </Button>
    ),
  }
}
