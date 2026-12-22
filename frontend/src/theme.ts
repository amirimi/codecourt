/**
 * Which colour theme a browser shows. The person chooses System, Light or Midnight, and the choice stays in this
 * browser. System follows `prefers-color-scheme`. The inline script at the top of `index.html` repeats `resolveTheme`
 * so the first frame already has the right colours, and `theme.test.ts` runs both against the same cases.
 */

export type ThemeChoice = 'system' | 'light' | 'dark'
export type Theme = 'light' | 'dark'

export const THEME_KEY = 'codecourt-theme'
export const THEME_CHOICES: readonly ThemeChoice[] = ['system', 'light', 'dark']
export const DARK_QUERY = '(prefers-color-scheme: dark)'

export function parseChoice(value: string | null): ThemeChoice {
  return THEME_CHOICES.find((choice) => choice === value) ?? 'system'
}

export function resolveTheme(choice: ThemeChoice, systemDark: boolean): Theme {
  if (choice === 'dark') return 'dark'
  if (choice === 'system' && systemDark) return 'dark'
  return 'light'
}

export function readChoice(): ThemeChoice {
  try {
    return parseChoice(window.localStorage.getItem(THEME_KEY))
  } catch {
    return 'system'
  }
}

export function storeChoice(choice: ThemeChoice) {
  try {
    window.localStorage.setItem(THEME_KEY, choice)
  } catch {
    return
  }
}

export function systemIsDark() {
  return window.matchMedia(DARK_QUERY).matches
}

export function applyTheme(theme: Theme) {
  document.documentElement.dataset.theme = theme
}
