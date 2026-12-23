/** Light or dark: follows the system until the user chooses one of them. */
import { createContext, useContext, useEffect, useMemo, useState } from 'react'
import useMediaQuery from '@mui/material/useMediaQuery'
import CssBaseline from '@mui/material/CssBaseline'
import { ThemeProvider } from '@mui/material/styles'
import { createAppTheme, pageColor } from './theme'

// index.html reads it too, so that the first paint has the right colour.
const KEY = 'autopromptix.color-mode'

export type ColorChoice = 'system' | 'light' | 'dark'

const readChoice = (): ColorChoice => {
  const kept = localStorage.getItem(KEY)
  return kept === 'light' || kept === 'dark' ? kept : 'system'
}

const ColorModeContext = createContext<{
  choice: ColorChoice
  choose: (choice: ColorChoice) => void
}>({ choice: 'system', choose: () => {} })

export const useColorMode = () => useContext(ColorModeContext)

export const ColorModeProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [choice, setChoice] = useState(readChoice)
  const systemIsDark = useMediaQuery('(prefers-color-scheme: dark)', { noSsr: true })
  const mode = choice === 'system' ? (systemIsDark ? 'dark' : 'light') : choice
  const theme = useMemo(() => createAppTheme(mode), [mode])

  useEffect(() => {
    // For scroll bars and for the bar of the browser or of the installed app.
    document.documentElement.style.colorScheme = mode
    document.querySelector('meta[name="theme-color"]')?.setAttribute('content', pageColor(mode))
  }, [mode])

  const value = useMemo(
    () => ({
      choice,
      choose: (next: ColorChoice) => {
        if (next === 'system') localStorage.removeItem(KEY)
        else localStorage.setItem(KEY, next)
        setChoice(next)
      },
    }),
    [choice],
  )

  return (
    <ColorModeContext.Provider value={value}>
      <ThemeProvider theme={theme}>
        <CssBaseline />
        {children}
      </ThemeProvider>
    </ColorModeContext.Provider>
  )
}
