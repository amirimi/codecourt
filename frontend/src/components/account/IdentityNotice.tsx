import {Banner} from '@primer/react'
import {useIdentity} from '../../identity/IdentityProvider'

export function IdentityNotice() {
  const {notice, dismissNotice} = useIdentity()
  if (notice === null) return null
  return (
    <div className="identity-notice">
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
