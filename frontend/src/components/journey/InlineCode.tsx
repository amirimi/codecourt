import {Fragment} from 'react'
import {textParts} from '../../inlineCode'

/** Authored copy and pull request titles with their backticked code shown as code. */
export function InlineCode({text}: {text: string}) {
  return (
    <>
      {textParts(text).map((part, index) => {
        if (part.code) return <code key={index}>{part.text}</code>
        return <Fragment key={index}>{part.text}</Fragment>
      })}
    </>
  )
}
