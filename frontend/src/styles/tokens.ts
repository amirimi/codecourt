/**
 * Reading CodeCourt's stylesheets as tests need them: which rules are token blocks, and which colours appear anywhere
 * else. A token block is `:root`, optionally narrowed to one theme, and holds only custom properties.
 */

const RULE = /([^{}]+)\{([^{}]*)\}/g
const COLOUR = /#[0-9a-fA-F]{3,8}\b|rgba?\([^)]*\)/g
const TOKEN_SELECTOR = /^:root(\[data-theme='(light|dark)'\])?$/

export interface Rule {
  selector: string
  body: string
}

function withoutComments(css: string) {
  return css.replace(/\/\*[\s\S]*?\*\//g, '')
}

export function rules(css: string): Rule[] {
  return [...withoutComments(css).matchAll(RULE)].map((match) => ({selector: match[1].trim(), body: match[2]}))
}

export function tokenBlocks(css: string): Rule[] {
  return rules(css).filter((rule) => TOKEN_SELECTOR.test(rule.selector))
}

export function colourOutsideTokens(css: string): string[] {
  return rules(css)
    .filter((rule) => !TOKEN_SELECTOR.test(rule.selector))
    .flatMap((rule) => [...rule.body.matchAll(COLOUR)].map((match) => `${rule.selector}: ${match[0]}`))
}

/** The custom properties a token block defines, by name. */
export function tokensOf(rule: Rule): Map<string, string> {
  const tokens = new Map<string, string>()
  for (const declaration of rule.body.split(';')) {
    const [name, ...value] = declaration.split(':')
    if (name.trim().startsWith('--')) tokens.set(name.trim(), value.join(':').trim())
  }
  return tokens
}

function channel(value: number) {
  const scaled = value / 255
  if (scaled <= 0.04045) return scaled / 12.92
  return ((scaled + 0.055) / 1.055) ** 2.4
}

function luminance(hex: string) {
  const digits = hex.replace('#', '')
  requireSixDigits(digits, hex)
  const [red, green, blue] = [0, 2, 4].map((start) => parseInt(digits.slice(start, start + 2), 16))
  return 0.2126 * channel(red) + 0.7152 * channel(green) + 0.0722 * channel(blue)
}

function requireSixDigits(digits: string, hex: string) {
  if (!/^[0-9a-fA-F]{6}$/.test(digits)) throw new Error(`${hex} is not a six-digit hex colour.`)
}

/** WCAG 2.2 contrast ratio between two six-digit hex colours. */
export function contrast(first: string, second: string) {
  const [lighter, darker] = [luminance(first), luminance(second)].sort((a, b) => b - a)
  return (lighter + 0.05) / (darker + 0.05)
}
