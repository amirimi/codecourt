import {useState} from 'react'
import {Button} from '@primer/react'
import {useIdentity} from '../../identity/IdentityProvider'
import {describeHoldings} from '../../identity/notices'
import {ownerDrafts} from '../../investigation/draftStore'
import {SignInDialog} from './SignInDialog'

/** A quiet offer to keep guest work across devices. Shown on overview pages only, never inside a task. */
export function KeepWorkPrompt() {
  const {me} = useIdentity()
  const [open, setOpen] = useState(false)
  const holdings = describeHoldings(me.guest_work, ownerDrafts(me.owner.ref).length)
  if (me.account !== null || !me.sign_in_available || !holdings) return null
  return (
    <div className="quiet keep-work">
      <p className="note">
        This browser holds {holdings}, saved here only. Sign in to keep it and continue on another device.
      </p>
      <Button size="small" onClick={() => setOpen(true)}>
        Keep my work
      </Button>
      {open && <SignInDialog onClose={() => setOpen(false)} />}
    </div>
  )
}
