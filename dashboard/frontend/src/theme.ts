/** The look of the dashboard: colours, type, spacing and states of every component, in both modes. */
import type { PaletteMode } from '@mui/material'
import { alpha, createTheme } from '@mui/material/styles'

declare module '@mui/material/styles' {
  interface Palette {
    /** Marks and lines of charts. Text in charts uses the normal text colours. */
    chart: { line: string; grid: string }
    /** Background of prompts, code and values. */
    code: string
  }
  interface PaletteOptions {
    chart: { line: string; grid: string }
    code: string
  }
}

// test/theme.test.ts checks that text can be read on every background in both modes. The chart
// colours passed the check for colour-blind readers and for contrast on `paper`.
const COLORS = {
  light: {
    primary: '#1b64be',
    success: '#1a7431',
    warning: '#8f5200',
    error: '#b8302a',
    info: '#1b64be',
    page: '#f6f7f9',
    paper: '#ffffff',
    code: '#f1f3f6',
    text: '#1a1f26',
    muted: '#566070',
    divider: '#dfe3e9',
    // Borders of fields have to be seen as well: 3:1.
    field: '#838c99',
    chart: { line: '#257de0', grid: '#e4e7ec' },
  },
  dark: {
    primary: '#84b9f3',
    success: '#62c971',
    warning: '#eeb04e',
    error: '#f58d8a',
    info: '#84b9f3',
    page: '#0f1216',
    paper: '#171b21',
    code: '#20262e',
    text: '#e8ebef',
    muted: '#a3adba',
    divider: '#2c333d',
    field: '#727d8c',
    chart: { line: '#338ced', grid: '#2c333d' },
  },
}

export const pageColor = (mode: PaletteMode) => COLORS[mode].page
/** For drawings, which cannot name colours of the theme like `sx` can. */
export const chartColors = (mode: PaletteMode) => COLORS[mode].chart

const FONT = 'system-ui, -apple-system, "Segoe UI", Roboto, "Noto Sans", sans-serif'
export const MONOSPACE = 'ui-monospace, SFMono-Regular, Menlo, Consolas, monospace'

export const createAppTheme = (mode: PaletteMode) => {
  const colors = COLORS[mode]
  const focusRing = { outline: `2px solid ${colors.primary}`, outlineOffset: 2 }

  return createTheme({
    palette: {
      mode,
      contrastThreshold: 4.5,
      primary: { main: colors.primary },
      secondary: { main: colors.muted },
      success: { main: colors.success },
      warning: { main: colors.warning },
      error: { main: colors.error },
      info: { main: colors.info },
      background: { default: colors.page, paper: colors.paper },
      text: { primary: colors.text, secondary: colors.muted },
      divider: colors.divider,
      chart: colors.chart,
      code: colors.code,
    },
    shape: { borderRadius: 8 },
    typography: {
      fontFamily: FONT,
      fontSize: 14,
      h4: { fontSize: '1.5rem', fontWeight: 600, lineHeight: 1.3, letterSpacing: '-0.01em' },
      h5: { fontSize: '1.25rem', fontWeight: 600, lineHeight: 1.35 },
      h6: { fontSize: '1.0625rem', fontWeight: 600, lineHeight: 1.4 },
      subtitle2: { fontWeight: 600 },
      body1: { fontSize: '0.9375rem' },
      button: { textTransform: 'none', fontWeight: 600 },
    },
    components: {
      MuiCssBaseline: {
        styleOverrides: {
          ':focus-visible': focusRing,
          code: { fontFamily: MONOSPACE, fontSize: '0.9em', overflowWrap: 'anywhere' },
          '@media (prefers-reduced-motion: reduce)': {
            '*, *::before, *::after': {
              animationDuration: '0.01ms !important',
              transitionDuration: '0.01ms !important',
            },
          },
        },
      },
      MuiButtonBase: {
        styleOverrides: { root: { '&.Mui-focusVisible': focusRing } },
      },
      MuiButton: {
        defaultProps: { disableElevation: true },
        styleOverrides: { root: { whiteSpace: 'nowrap', flexShrink: 0 } },
      },
      MuiPaper: {
        // MUI makes raised surfaces lighter in dark mode. Borders do that job here.
        styleOverrides: { root: { backgroundImage: 'none' } },
      },
      MuiCard: {
        defaultProps: { variant: 'outlined' },
      },
      MuiAccordion: {
        defaultProps: { disableGutters: true, elevation: 0 },
        styleOverrides: {
          root: {
            border: `1px solid ${colors.divider}`,
            '& + .MuiAccordion-root': { borderTop: 0 },
            '&::before': { display: 'none' },
          },
        },
      },
      MuiAlert: {
        styleOverrides: {
          root: { color: colors.text, border: '1px solid' },
          standardInfo: tinted(colors.info),
          standardSuccess: tinted(colors.success),
          standardWarning: tinted(colors.warning),
          standardError: tinted(colors.error),
        },
      },
      MuiOutlinedInput: {
        styleOverrides: { notchedOutline: { borderColor: colors.field } },
      },
      MuiTableCell: {
        styleOverrides: {
          root: { borderColor: colors.divider },
          head: {
            color: colors.muted,
            fontWeight: 600,
            fontSize: '0.8125rem',
            whiteSpace: 'nowrap',
          },
        },
      },
      MuiTooltip: {
        styleOverrides: { tooltip: { fontSize: '0.8125rem' } },
      },
    },
  })
}

const tinted = (color: string) => ({
  backgroundColor: alpha(color, 0.08),
  borderColor: alpha(color, 0.35),
  '& .MuiAlert-icon': { color },
})
