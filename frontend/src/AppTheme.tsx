import {createContext, useContext, useEffect, useState, type ReactNode} from 'react'
import {ThemeProvider} from '@primer/react'
import {
  DARK_QUERY,
  THEME_KEY,
  applyTheme,
  parseChoice,
  readChoice,
  resolveTheme,
  storeChoice,
  systemIsDark,
  type Theme,
  type ThemeChoice,
} from './theme'

const PRIMER_MODE: Record<Theme, 'day' | 'night'> = {light: 'day', dark: 'night'}

interface ThemeState {
  choice: ThemeChoice
  theme: Theme
  choose: (choice: ThemeChoice) => void
}

const ThemeContext = createContext<ThemeState | null>(null)

export function useTheme(): ThemeState {
  const state = useContext(ThemeContext)
  if (state === null) throw new Error('useTheme is used outside AppTheme.')
  return state
}

/**
 * The browser's theme for the whole app: it sets `data-theme` on the page and Primer's colour mode together, follows
 * the system while the choice is System, and follows a choice made in another tab.
 */
export function AppTheme({children}: {children: ReactNode}) {
  const [choice, setChoice] = useState<ThemeChoice>(readChoice)
  const [systemDark, setSystemDark] = useState(systemIsDark)
  const theme = resolveTheme(choice, systemDark)

  useEffect(() => applyTheme(theme), [theme])

  useEffect(() => {
    const query = window.matchMedia(DARK_QUERY)
    const follow = (event: MediaQueryListEvent) => setSystemDark(event.matches)
    query.addEventListener('change', follow)
    return () => query.removeEventListener('change', follow)
  }, [])

  useEffect(() => {
    const follow = (event: StorageEvent) => {
      if (event.key === THEME_KEY) setChoice(parseChoice(event.newValue))
    }
    window.addEventListener('storage', follow)
    return () => window.removeEventListener('storage', follow)
  }, [])

  function choose(next: ThemeChoice) {
    storeChoice(next)
    setChoice(next)
  }

  return (
    <ThemeContext.Provider value={{choice, theme, choose}}>
      <ThemeProvider colorMode={PRIMER_MODE[theme]} dayScheme="light" nightScheme="dark">
        {children}
      </ThemeProvider>
    </ThemeContext.Provider>
  )
}
