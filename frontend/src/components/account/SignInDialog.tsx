import {useEffect, useState} from 'react'
import {useQueryClient} from '@tanstack/react-query'
import {Dialog, Text} from '@primer/react'
import {describeHoldings} from '../../identity/notices'
import {ME_KEY, useIdentity} from '../../identity/IdentityProvider'
import {ownerDrafts} from '../../investigation/draftStore'

interface Props {
  onClose: () => void
}

/** Sign in with Google. A guest with saved work chooses whether that work joins the account. */
export function SignInDialog({onClose}: Props) {
  const {me, signIn} = useIdentity()
  const client = useQueryClient()
  const [status, setStatus] = useState('')
  const [busy, setBusy] = useState(false)
  const holdings = describeHoldings(me.guest_work, ownerDrafts(me.owner.ref).length)

  useEffect(() => {
    void client.invalidateQueries({queryKey: ME_KEY})
  }, [client])

  async function go(keep: boolean) {
    setBusy(true)
    setStatus('Opening Google…')
    try {
      await signIn(keep)
    } catch (caught) {
      setBusy(false)
      setStatus(caught instanceof Error ? caught.message : 'Sign-in could not start.')
    }
  }

  const footer = [{content: 'Cancel', onClick: onClose, disabled: busy}]
  if (holdings) {
    return (
      <Dialog
        title="Keep the work in this browser?"
        onClose={onClose}
        footerButtons={[
          ...footer,
          {content: 'Sign in without it', onClick: () => void go(false), disabled: busy},
          {content: 'Sign in and keep it', buttonType: 'primary', onClick: () => void go(true), disabled: busy},
        ]}
      >
        <Text as="p">This browser holds {holdings}, not yet in any account.</Text>
        <Text as="p" className="body-muted">
          Keep it to add it to your account and reach it on any device. Where your account already has a call on the same
          item or a carry for the same motif, the account's version stays. Leave it here if this browser is shared; it stays
          with this browser and returns when you sign out.
        </Text>
        <p className="form-status" role="status">{status}</p>
      </Dialog>
    )
  }
  return (
    <Dialog
      title="Sign in to LiCode"
      onClose={onClose}
      footerButtons={[
        ...footer,
        {content: 'Continue with Google', buttonType: 'primary', onClick: () => void go(false), disabled: busy},
      ]}
    >
      <Text as="p">Your practice calls, investigations and kept checks follow your Google account to any device.</Text>
      <Text as="p" className="body-muted">LiCode keeps only your name, your email and the address of your profile photo from Google.</Text>
      <p className="form-status" role="status">{status}</p>
    </Dialog>
  )
}
