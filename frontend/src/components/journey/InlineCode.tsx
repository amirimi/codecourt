import {Fragment} from 'react'

/** Authored journey copy marks identifiers with backticks, the way a review comment would. */
export function InlineCode({text}: {text: string}) {
  return (
    <>
      {text.split('`').map((part, index) => {
        if (index % 2 === 1) return <code key={index}>{part}</code>
        return <Fragment key={index}>{part}</Fragment>
      })}
    </>
  )
}
