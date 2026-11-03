import {useEffect, useState, type ReactNode} from 'react'
import {useQueryClient} from '@tanstack/react-query'
import {Dialog, SegmentedControl, Text} from '@primer/react'
import {describeHoldings} from '../../identity/notices'
import {ME_KEY, useIdentity} from '../../identity/IdentityProvider'
import {ownerDrafts} from '../../investigation/draftStore'
import type {Provider} from '../../identity/types'

const PROVIDER_NAMES: Record<Provider, string> = {google: 'Google', github: 'GitHub'}
const PROVIDERS: Provider[] = ['google', 'github']

interface Props {
  answer?: ReactNode
  onClose: () => void
}

/**
 * Sign in with Google or GitHub. A guest with saved work chooses whether that work joins the account. Opened from
 * Submit, it shows the answer waiting to be submitted.
 */
export function SignInDialog({answer, onClose}: Props) {
  const {me, signIn} = useIdentity()
  const client = useQueryClient()
  const [status, setStatus] = useState('')
  const [busy, setBusy] = useState(false)
  const [provider, setProvider] = useState<Provider>('google')
  const holdings = describeHoldings(me.guest_work, ownerDrafts(me.owner.ref).length)

  useEffect(() => {
    void client.invalidateQueries({queryKey: ME_KEY})
  }, [client])

  async function go(keep: boolean, chosen: Provider) {
    setBusy(true)
    setStatus(`Opening ${PROVIDER_NAMES[chosen]}…`)
    try {
      await signIn(keep, chosen)
    } catch (caught) {
      setBusy(false)
      setStatus(caught instanceof Error ? caught.message : 'Sign-in could not start.')
    }
  }

  const footer = [{content: 'Cancel', onClick: onClose, disabled: busy}]
  const prepared = answer && <p className="sign-in-answer">{answer}</p>
  let title = 'Sign in to LiCode'
  if (answer) title = 'Sign in to submit'
  if (holdings) {
    return (
      <Dialog
        title="Keep the work in this browser?"
        onClose={onClose}
        footerButtons={[
          ...footer,
          {content: 'Sign in without it', onClick: () => void go(false, provider), disabled: busy},
          {content: 'Sign in and keep it', buttonType: 'primary', onClick: () => void go(true, provider), disabled: busy},
        ]}
      >
        {prepared}
        <Text as="p">This browser holds {holdings}, not yet in any account.</Text>
        {me.github_available && (
          <SegmentedControl aria-label="Sign in with" size="small">
            {PROVIDERS.map((option) => (
              <SegmentedControl.Button key={option} selected={provider === option} onClick={() => setProvider(option)}>
                {PROVIDER_NAMES[option]}
              </SegmentedControl.Button>
            ))}
          </SegmentedControl>
        )}
        <Text as="p" className="body-muted">
          Keep it to add it to your account and reach it on any device. Where your account already has a call on the same
          item or a carry for the same motif, the account's version stays. Leave it here if this browser is shared; it stays
          with this browser and returns when you sign out.
        </Text>
        <p className="form-status" role="status">{status}</p>
      </Dialog>
    )
  }
  const github = []
  if (me.github_available) {
    github.push({content: 'Continue with GitHub', onClick: () => void go(false, 'github'), disabled: busy})
  }
  return (
    <Dialog
      title={title}
      onClose={onClose}
      footerButtons={[
        ...footer,
        ...github,
        {content: 'Continue with Google', buttonType: 'primary', onClick: () => void go(false, 'google'), disabled: busy},
      ]}
    >
      {prepared}
      <Text as="p">Your practice calls, investigations and kept checks follow your account to any device.</Text>
      <Text as="p" className="body-muted">
        From Google, LiCode keeps your name, your email and the address of your profile photo.
        {me.github_available &&
          ' From GitHub, it keeps your login and photo and reads which languages, topics and dependencies your public repositories use. It never asks for private code.'}
      </Text>
      <p className="form-status" role="status">{status}</p>
    </Dialog>
  )
}
