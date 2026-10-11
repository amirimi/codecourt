import {useEffect, useState, type CSSProperties} from 'react'
import {highlightSource, type ShikiToken} from '../diffHighlight'

interface Props {
  source: string
  language: string
  label: string
  firstLine?: number
}

function tokenStyle(token: ShikiToken): CSSProperties {
  const fontStyle = Number(token.fontStyle ?? 0)
  return {
    color: token.color,
    fontStyle: fontStyle & 1 ? 'italic' : undefined,
    fontWeight: fontStyle & 2 ? 600 : undefined,
  }
}

function plainLines(source: string): ShikiToken[][] {
  return source.replace(/\n$/, '').split('\n').map((line) => [{content: line}])
}

function highlighted(language: string) {
  const lowered = language.toLowerCase()
  return lowered === 'python' || lowered === 'go'
}

export function SourceView({source, language, label, firstLine = 1}: Props) {
  const [lines, setLines] = useState<ShikiToken[][]>(() => plainLines(source))

  useEffect(() => {
    let current = true
    setLines(plainLines(source))
    if (!highlighted(language)) return
    highlightSource(source.replace(/\n$/, ''), language)
      .then((tokens) => {
        if (current) setLines(tokens)
      })
      .catch(() => undefined)
    return () => {
      current = false
    }
  }, [source, language])

  if (language === 'markdown') {
    return (
      <div className="source-view source-view--prose" tabIndex={0} aria-label={label}>
        <pre>{source}</pre>
      </div>
    )
  }

  return (
    <div className="source-view" tabIndex={0} aria-label={label}>
      <table>
        <tbody>
          {lines.map((line, index) => (
            <tr key={index}>
              <td className="source-line-number">{firstLine + index}</td>
              <td className="source-line">
                {line.map((token, tokenIndex) => (
                  <span key={tokenIndex} style={tokenStyle(token)}>
                    {token.content}
                  </span>
                ))}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
