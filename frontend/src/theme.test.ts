import {readFileSync} from 'node:fs'
import {resolve} from 'node:path'
import {afterEach, describe, expect, it, vi} from 'vitest'
import {THEME_KEY, parseChoice, readChoice, resolveTheme, storeChoice, type ThemeChoice} from './theme'

const CASES: Array<[ThemeChoice, boolean]> = [
  ['system', false],
  ['system', true],
  ['light', false],
  ['light', true],
  ['dark', false],
  ['dark', true],
]

function firstScript() {
  const html = readFileSync(resolve(process.cwd(), 'index.html'), 'utf8')
  const head = html.slice(html.indexOf('<head>'), html.indexOf('</head>'))
  const match = /<script>([\s\S]*?)<\/script>/.exec(head)
  if (match === null) throw new Error('index.html has no inline script in its head.')
  return {script: match[1], first: html.indexOf('<script>') < html.indexOf('<script type="module"')}
}

function prefer(dark: boolean) {
  vi.stubGlobal('matchMedia', (query: string) => ({matches: dark && query === '(prefers-color-scheme: dark)'}))
}

afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  window.localStorage.clear()
  delete document.documentElement.dataset.theme
})

describe('resolving a theme', () => {
  it.each(CASES)('%s with a dark system %s', (choice, dark) => {
    let expected = 'light'
    if (choice === 'dark' || (choice === 'system' && dark)) expected = 'dark'
    expect(resolveTheme(choice, dark)).toBe(expected)
  })

  it('reads an unknown or missing stored value as System', () => {
    expect(parseChoice(null)).toBe('system')
    expect(parseChoice('sepia')).toBe('system')
    expect(parseChoice('dark')).toBe('dark')
  })
})

describe('storing the choice', () => {
  it('keeps it in this browser', () => {
    storeChoice('dark')
    expect(window.localStorage.getItem(THEME_KEY)).toBe('dark')
    expect(readChoice()).toBe('dark')
  })

  it('falls back to System when storage throws, without an error', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('blocked')
    })
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('blocked')
    })
    expect(readChoice()).toBe('system')
    expect(() => storeChoice('light')).not.toThrow()
  })
})

describe('the script that paints the first frame', () => {
  it('runs before the app and the stylesheets it brings', () => {
    expect(firstScript().first).toBe(true)
  })

  it.each(CASES)('agrees with the app for %s with a dark system %s', (choice, dark) => {
    prefer(dark)
    window.localStorage.setItem(THEME_KEY, choice)
    new Function(firstScript().script)()
    expect(document.documentElement.dataset.theme).toBe(resolveTheme(choice, dark))
  })

  it('paints by the system when storage throws', () => {
    prefer(true)
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('blocked')
    })
    new Function(firstScript().script)()
    expect(document.documentElement.dataset.theme).toBe('dark')
  })
})
