import {readFileSync} from 'node:fs'
import {resolve} from 'node:path'
import {describe, expect, it} from 'vitest'
import {colourOutsideTokens, contrast, tokenBlocks, tokensOf} from './tokens'

const SHEETS = ['app.css', 'diff.css']

function sheet(name: string) {
  return readFileSync(resolve(process.cwd(), 'src/styles', name), 'utf8')
}

describe('the stylesheets', () => {
  it.each(SHEETS)('%s names every colour through a token', (name) => {
    expect(colourOutsideTokens(sheet(name))).toEqual([])
  })

  it.each(SHEETS)('%s defines its colours in token blocks', (name) => {
    expect(tokenBlocks(sheet(name)).length).toBeGreaterThan(0)
  })
})

describe('finding colours outside token blocks', () => {
  it('reports a fixed colour in a rule and accepts one in a token block', () => {
    const css = ':root { --text: #1f2328; }\n.lede { color: #3d444d; }\n.card { background: rgb(1 2 3 / 0.5); }'
    expect(colourOutsideTokens(css)).toEqual(['.lede: #3d444d', '.card: rgb(1 2 3 / 0.5)'])
  })

  it('reads rules nested in media queries and keyframes', () => {
    const css = '@media (max-width: 600px) { .chip { color: #fff; } }\n@keyframes pulse { from { color: var(--text); } }'
    expect(colourOutsideTokens(css)).toEqual(['.chip: #fff'])
  })

  it('treats a theme block as a token block', () => {
    expect(colourOutsideTokens(":root[data-theme='dark'] { --text: #e7e9f3; }")).toEqual([])
  })
})

type Pair = [string, string, number]

const TEXT = 4.5
const UI = 3

const APP_PAIRS: Pair[] = [
  ['--text', '--ground', TEXT],
  ['--text', '--panel', TEXT],
  ['--text-soft', '--ground', TEXT],
  ['--text-soft', '--panel', TEXT],
  ['--text-muted', '--ground', TEXT],
  ['--text-muted', '--panel', TEXT],
  ['--text-faint', '--ground', TEXT],
  ['--text-faint', '--panel', TEXT],
  ['--accent', '--ground', TEXT],
  ['--accent', '--panel', TEXT],
  ['--on-accent', '--accent-fill', TEXT],
  ['--on-accent', '--accent-fill-hover', TEXT],
  ['--on-strong', '--strong', TEXT],
  ['--on-inverse', '--inverse', TEXT],
  ['--on-inverse-soft', '--inverse', TEXT],
  ['--on-inverse-muted', '--inverse', TEXT],
  ['--danger-text', '--panel', TEXT],
  ['--focus', '--ground', UI],
  ['--focus', '--panel', UI],
  ['--accent-fill', '--ground', UI],
]

const DIFF_PAIRS: Pair[] = [
  ['--diff-text', '--diff-ground', TEXT],
  ['--diff-gutter-text', '--diff-ground', TEXT],
  ['--diff-gutter-text', '--diff-ground-muted', TEXT],
  ['--diff-added', '--diff-ground-muted', UI],
  ['--diff-removed', '--diff-ground-muted', UI],
  ['--diff-select', '--diff-ground', UI],
]

function theme(name: string, which: 'light' | 'dark') {
  const blocks = tokenBlocks(sheet(name))
  const light = tokensOf(blocks.find((block) => block.selector === ':root')!)
  if (which === 'light') return light
  const dark = tokensOf(blocks.find((block) => block.selector === ":root[data-theme='dark']")!)
  return new Map([...light, ...dark])
}

describe.each(['light', 'dark'] as const)('the %s theme', (which) => {
  it.each(APP_PAIRS)('%s on %s reaches %s:1', (foreground, background, minimum) => {
    const tokens = theme('app.css', which)
    expect(contrast(tokens.get(foreground)!, tokens.get(background)!)).toBeGreaterThanOrEqual(minimum)
  })

  it.each(DIFF_PAIRS)('%s on %s reaches %s:1', (foreground, background, minimum) => {
    const tokens = theme('diff.css', which)
    expect(contrast(tokens.get(foreground)!, tokens.get(background)!)).toBeGreaterThanOrEqual(minimum)
  })
})

describe.each(SHEETS)('Midnight in %s', (name) => {
  it('defines every colour the light theme defines', () => {
    const blocks = tokenBlocks(sheet(name))
    const light = tokensOf(blocks.find((block) => block.selector === ':root')!)
    const dark = tokensOf(blocks.find((block) => block.selector === ":root[data-theme='dark']")!)
    const colours = [...light].filter(([, value]) => /^#|^rgb/.test(value)).map(([key]) => key)
    expect(colours.filter((key) => !dark.has(key))).toEqual([])
  })
})

describe('measuring contrast', () => {
  it('matches WCAG for black on white and for equal colours', () => {
    expect(contrast('#000000', '#ffffff')).toBeCloseTo(21, 5)
    expect(contrast('#777777', '#777777')).toBeCloseTo(1, 5)
  })
})
