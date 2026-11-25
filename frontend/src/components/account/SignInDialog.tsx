import {useEffect, useRef, useState, type ReactNode, type RefObject} from 'react'
import {useQueryClient} from '@tanstack/react-query'
import {Button, Checkbox, Dialog, FormControl} from '@primer/react'
import {describeHoldings} from '../../identity/notices'
import {ME_KEY, useIdentity} from '../../identity/IdentityProvider'
import {ownerDrafts} from '../../investigation/draftStore'
import type {Provider} from '../../identity/types'
import {ProviderMark} from './ProviderMark'

const PROVIDER_NAMES: Record<Provider, string> = {google: 'Google', github: 'GitHub'}

interface Props {
  answer?: ReactNode
  onClose: () => void
}

interface ProviderButtonProps {
  provider: Provider
  opening: Provider | null
  buttonRef?: RefObject<HTMLButtonElement | null>
  onChoose: (provider: Provider) => void
}

/** Stays focusable while a provider opens, so a keyboard user keeps their place if it fails to. */
function ProviderButton({provider, opening, buttonRef, onChoose}: ProviderButtonProps) {
  let label = `Continue with ${PROVIDER_NAMES[provider]}`
  if (opening === provider) label = `Opening ${PROVIDER_NAMES[provider]}…`
  return (
    <Button
      ref={buttonRef}
      block
      className="sign-in-provider"
      leadingVisual={<ProviderMark provider={provider} />}
      aria-disabled={opening !== null}
      onClick={() => onChoose(provider)}
    >
      {label}
    </Button>
  )
}

function KeepWork({holdings, keep, onChange}: {holdings: string; keep: boolean; onChange: (keep: boolean) => void}) {
  return (
    <FormControl>
      <Checkbox checked={keep} onChange={(event) => onChange(event.target.checked)} />
      <FormControl.Label>Add {holdings} from this browser to my account</FormControl.Label>
      <FormControl.Caption>Clear this on a shared browser.</FormControl.Caption>
    </FormControl>
  )
}

function Assurance({github}: {github: boolean}) {
  return (
    <div className="sign-in-assurance">
      {github && <p>LiCode never asks for private code.</p>}
      <p>
        <a href="/privacy" target="_blank" rel="noreferrer">
          Privacy
        </a>{' '}
        ·{' '}
        <a href="/terms" target="_blank" rel="noreferrer">
          Terms
        </a>
      </p>
    </div>
  )
}

/**
 * Sign in with GitHub or Google. A guest with saved work chooses whether that work joins the account. Opened from
 * Submit, it shows the answer waiting to be submitted.
 */
export function SignInDialog({answer, onClose}: Props) {
  const {me, signIn} = useIdentity()
  const client = useQueryClient()
  const first = useRef<HTMLButtonElement>(null)
  const [opening, setOpening] = useState<Provider | null>(null)
  const [failure, setFailure] = useState('')
  const [keep, setKeep] = useState(true)
  const holdings = describeHoldings(me.guest_work, ownerDrafts(me.owner.ref).length)
  const held = holdings !== ''

  useEffect(() => {
    void client.invalidateQueries({queryKey: ME_KEY})
  }, [client])

  async function choose(provider: Provider) {
    if (opening !== null) return
    setOpening(provider)
    setFailure('')
    try {
      await signIn(held && keep, provider)
    } catch (caught) {
      setOpening(null)
      setFailure(caught instanceof Error ? caught.message : 'Sign-in could not start.')
    }
  }

  const providers: Provider[] = ['google']
  if (me.github_available) providers.unshift('github')
  function startOn(provider: Provider) {
    if (provider === providers[0]) return first
    return undefined
  }

  let title = 'Sign in to LiCode'
  let lead: ReactNode = <p>Your work follows you to any device.</p>
  if (answer) {
    title = 'Sign in to submit'
    lead = <p className="sign-in-answer">{answer}</p>
  }
  let status = failure
  if (opening !== null) status = `Opening ${PROVIDER_NAMES[opening]}…`

  return (
    <Dialog
      title={title}
      onClose={onClose}
      width="480px"
      position={{narrow: 'bottom', regular: 'center'}}
      initialFocusRef={first}
      className="sign-in-dialog"
    >
      <div className="sign-in-body">
        {lead}
        {held && <KeepWork holdings={holdings} keep={keep} onChange={setKeep} />}
        <div className="sign-in-providers">
          {providers.map((provider) => (
            <ProviderButton
              key={provider}
              provider={provider}
              opening={opening}
              buttonRef={startOn(provider)}
              onChoose={(chosen) => void choose(chosen)}
            />
          ))}
        </div>
        <p className="sign-in-status" data-failed={failure !== ''} role="status">
          {status}
        </p>
        <Assurance github={me.github_available} />
      </div>
    </Dialog>
  )
}
