import {markEdits, tokenize, type HunkData, type HunkTokens, type TokenNode} from 'react-diff-view'
import go from '@shikijs/langs/go'
import python from '@shikijs/langs/python'
import githubDark from '@shikijs/themes/github-dark'
import githubLight from '@shikijs/themes/github-light'
import {createHighlighterCore} from 'shiki/core'
import {createJavaScriptRegexEngine} from 'shiki/engine/javascript'

export interface ShikiToken {
  content: string
  htmlStyle?: Record<string, string>
}

interface DualThemeOptions {
  lang: 'go' | 'python'
  themes: {light: 'github-light'; dark: 'github-dark'}
  defaultColor: false
}

const THEMES: DualThemeOptions['themes'] = {light: 'github-light', dark: 'github-dark'}

interface ShikiHighlighter {
  codeToTokens: (
    code: string,
    options: DualThemeOptions,
  ) => {tokens: ShikiToken[][]}
}

let highlighterPromise: Promise<ShikiHighlighter> | null = null

function getHighlighter() {
  if (!highlighterPromise) {
    highlighterPromise = createHighlighterCore({
      themes: [githubLight, githubDark],
      langs: [go, python],
      engine: createJavaScriptRegexEngine(),
    }) as Promise<ShikiHighlighter>
  }
  return highlighterPromise
}

export function shikiLanguage(language: string): 'go' | 'python' {
  return language.toLowerCase() === 'python' ? 'python' : 'go'
}

function asRefractorNodes(highlighter: ShikiHighlighter, code: string, language: 'go' | 'python') {
  const {tokens} = highlighter.codeToTokens(code, {lang: language, themes: THEMES, defaultColor: false})
  return tokens.flatMap((line, lineIndex) => {
    const nodes: TokenNode[] = line.map((token) => ({
      type: 'shiki',
      style: token.htmlStyle,
      children: [{type: 'text', value: token.content}],
    }))
    if (lineIndex < tokens.length - 1) nodes.push({type: 'text', value: '\n'})
    return nodes
  })
}

export async function highlightHunks(hunks: HunkData[], languageName: string): Promise<HunkTokens> {
  const language = shikiLanguage(languageName)
  const highlighter = await getHighlighter()
  const adapter = {
    highlight(code: string) {
      return asRefractorNodes(highlighter, code, language)
    },
  }
  return tokenize(hunks, {
    highlight: true,
    refractor: adapter as never,
    language,
    enhancers: [markEdits(hunks)],
  })
}

export async function highlightSource(code: string, languageName: string): Promise<ShikiToken[][]> {
  const highlighter = await getHighlighter()
  return highlighter.codeToTokens(code, {lang: shikiLanguage(languageName), themes: THEMES, defaultColor: false}).tokens
}
