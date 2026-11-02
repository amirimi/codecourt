import {readFileSync} from 'node:fs'
import {resolve} from 'node:path'
import {describe, expect, it} from 'vitest'
import {colourOutsideTokens, tokenBlocks} from './tokens'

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
