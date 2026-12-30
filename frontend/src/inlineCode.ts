/** Authored text marks code the way a review comment does, between single or double backticks. */
const INLINE_CODE = /(`+)(.+?)\1/g

export interface TextPart {
  text: string
  code: boolean
}

export function textParts(text: string): TextPart[] {
  const parts: TextPart[] = []
  let read = 0
  for (const found of text.matchAll(INLINE_CODE)) {
    parts.push({text: text.slice(read, found.index), code: false}, {text: found[2], code: true})
    read = found.index + found[0].length
  }
  parts.push({text: text.slice(read), code: false})
  return parts.filter((part) => part.text !== '')
}

/** The same text for a tooltip, a label or a post, none of which can show code. */
export function plainText(text: string) {
  return textParts(text)
    .map((part) => part.text)
    .join('')
}
