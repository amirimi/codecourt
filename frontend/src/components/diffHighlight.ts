import {markEdits, tokenize, type HunkData, type HunkTokens, type TokenNode} from 'react-diff-view'
import go from '@shikijs/langs/go'
import python from '@shikijs/langs/python'
import githubLight from '@shikijs/themes/github-light'
import {createHighlighterCore} from 'shiki/core'
import {createJavaScriptRegexEngine} from 'shiki/engine/javascript'

export interface ShikiToken {
  content: string
  color?: string
  fontStyle?: number
}

interface ShikiHighlighter {
  codeToTokens: (
    code: string,
    options: {lang: 'go' | 'python'; theme: 'github-light'},
  ) => {tokens: ShikiToken[][]}
}

let highlighterPromise: Promise<ShikiHighlighter> | null = null

function getHighlighter() {
  if (!highlighterPromise) {
    highlighterPromise = createHighlighterCore({
      themes: [githubLight],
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
  const {tokens} = highlighter.codeToTokens(code, {lang: language, theme: 'github-light'})
  return tokens.flatMap((line, lineIndex) => {
    const nodes: TokenNode[] = line.map((token) => ({
      type: 'shiki',
      color: token.color,
      fontStyle: token.fontStyle,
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
  return highlighter.codeToTokens(code, {lang: shikiLanguage(languageName), theme: 'github-light'}).tokens
}
