import {useEffect, useState} from 'react'
import {Banner} from '@primer/react'
import {useIdentity} from '../../identity/IdentityProvider'
import type {Notice} from '../../identity/types'

export const NOTICE_MS = 8_000

/** A confirmation closes by itself. A warning or a failure stays until the reader dismisses it. */
function closesItself(notice: Notice) {
  return notice.variant === 'success' || notice.variant === 'info'
}

export function IdentityNotice() {
  const {notice, dismissNotice} = useIdentity()
  const [held, setHeld] = useState(false)

  useEffect(() => {
    if (notice === null || held || !closesItself(notice)) return
    const timer = window.setTimeout(dismissNotice, NOTICE_MS)
    return () => window.clearTimeout(timer)
  }, [notice, held])

  if (notice === null) return null
  return (
    <div
      className="identity-notice"
      onMouseEnter={() => setHeld(true)}
      onMouseLeave={() => setHeld(false)}
      onFocus={() => setHeld(true)}
      onBlur={() => setHeld(false)}
    >
      <Banner
        title={notice.title}
        description={notice.description}
        variant={notice.variant}
        onDismiss={dismissNotice}
        aria-label="Account notice"
      />
    </div>
  )
}
