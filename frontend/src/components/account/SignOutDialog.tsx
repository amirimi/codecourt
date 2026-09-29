import {useState} from 'react'
import {Dialog, Text} from '@primer/react'
import {ownerDrafts} from '../../investigation/draftStore'
import {useIdentity, type DraftChoice} from '../../identity/IdentityProvider'

interface Props {
  everywhere: boolean
  onClose: () => void
}

/** Sign out, deciding first what happens to unsaved drafts, which never leave this browser. */
export function SignOutDialog({everywhere, onClose}: Props) {
  const {me, signOut, signOutEverywhere} = useIdentity()
  const [status, setStatus] = useState('')
  const [busy, setBusy] = useState(false)
  const drafts = ownerDrafts(me.owner.ref).length

  async function leave(choice: DraftChoice) {
    setBusy(true)
    setStatus('Signing out…')
    try {
      if (everywhere) await signOutEverywhere(choice)
      else await signOut(choice)
    } catch (caught) {
      setBusy(false)
      setStatus(caught instanceof Error ? caught.message : 'Sign-out did not complete.')
    }
  }

  let title = 'Sign out of LiCode?'
  if (everywhere) title = 'Sign out on every device?'
  const scope = everywhere
    ? 'Every browser signed in to this account will need to sign in again.'
    : 'This browser returns to being a guest.'

  if (drafts === 0) {
    return (
      <Dialog
        title={title}
        onClose={onClose}
        footerButtons={[
          {content: 'Cancel', onClick: onClose, disabled: busy},
          {content: 'Sign out', buttonType: 'primary', onClick: () => void leave('keep'), disabled: busy},
        ]}
      >
        <Text as="p">{scope}</Text>
        <p className="form-status" role="status">{status}</p>
      </Dialog>
    )
  }
  return (
    <Dialog
      title={title}
      onClose={onClose}
      footerButtons={[
        {content: 'Cancel', onClick: onClose, disabled: busy},
        {content: 'Keep drafts and sign out', onClick: () => void leave('keep'), disabled: busy},
        {content: 'Delete drafts and sign out', buttonType: 'danger', onClick: () => void leave('delete'), disabled: busy},
      ]}
    >
      <Text as="p">
        {scope} You have {drafts} unsaved {drafts === 1 ? 'draft' : 'drafts'} in this browser. They are not in your account.
      </Text>
      <Text as="p" className="body-muted">
        Kept drafts reappear only when this account signs in on this browser again. Delete them if other people use it.
      </Text>
      <p className="form-status" role="status">{status}</p>
    </Dialog>
  )
}
