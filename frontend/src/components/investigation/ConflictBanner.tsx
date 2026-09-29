import {useEffect, useRef} from 'react'
import {Button} from '@primer/react'
import type {Conflict} from '../../investigation/useInvestigation'

interface Props {
  conflict: Conflict
  onShowCurrent: () => void
}

/**
 * A refusal because this page was out of date. It names what changed, keeps whatever the engineer typed or
 * chose, and changes the page only when they ask to see the newer state. Nothing is resent for them.
 */
export function ConflictBanner({conflict, onShowCurrent}: Props) {
  const heading = useRef<HTMLParagraphElement>(null)

  useEffect(() => {
    heading.current?.focus()
  }, [conflict])

  return (
    <section className="conflict-banner" role="alert" aria-labelledby="conflict-heading">
      <p className="conflict-title" id="conflict-heading" ref={heading} tabIndex={-1}>
        {conflict.message}
      </p>
      <ul>
        {conflict.reasons.map((reason) => (
          <li key={reason}>{reason}</li>
        ))}
      </ul>
      <p className="note">
        What you typed, chose or drafted is still here. Show the current state, check it, then submit again if it still
        holds.
      </p>
      <Button size="small" variant="primary" onClick={onShowCurrent}>
        Show the current state
      </Button>
    </section>
  )
}
