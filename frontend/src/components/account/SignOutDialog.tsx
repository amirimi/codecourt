import {useState} from 'react'
import {Dialog, Text} from '@primer/react'
import {useIdentity} from '../../identity/IdentityProvider'

interface Props {
  everywhere: boolean
  onClose: () => void
}

export function SignOutDialog({everywhere, onClose}: Props) {
  const {signOut, signOutEverywhere} = useIdentity()
  const [status, setStatus] = useState('')
  const [busy, setBusy] = useState(false)

  async function leave() {
    setBusy(true)
    setStatus('Signing out…')
    try {
      if (everywhere) await signOutEverywhere()
      else await signOut()
    } catch (caught) {
      setBusy(false)
      setStatus(caught instanceof Error ? caught.message : 'Sign-out did not complete.')
    }
  }

  let title = 'Sign out of CodeCourt?'
  let scope = 'This browser returns to being a guest.'
  if (everywhere) {
    title = 'Sign out on every device?'
    scope = 'Every browser signed in to this account will need to sign in again.'
  }

  return (
    <Dialog
      title={title}
      onClose={onClose}
      footerButtons={[
        {content: 'Cancel', onClick: onClose, disabled: busy},
        {content: 'Sign out', buttonType: 'primary', onClick: () => void leave(), disabled: busy},
      ]}
    >
      <Text as="p">{scope}</Text>
      <p className="form-status" role="status">{status}</p>
    </Dialog>
  )
}
