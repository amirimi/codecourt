import {useState} from 'react'
import {Button} from '@primer/react'
import {ArrowRightIcon, EyeIcon, LockIcon, MarkGithubIcon, UnlinkIcon} from '@primer/octicons-react'
import {useNavigate} from 'react-router-dom'
import {journeyEvent} from '../../analytics'
import {useIdentity} from '../../identity/IdentityProvider'
import type {Account} from '../../identity/types'
import {welcomePath, type WelcomeStep} from '../../identity/welcome'
import {titled, useDocumentTitle} from '../../pageTitle'
import {WelcomeFrame} from './WelcomeFrame'

interface Props {
  account: Account
  steps: WelcomeStep[]
  next: string
}

function Terms() {
  return (
    <ul className="welcome-terms" aria-label="What CodeCourt reads">
      <li>
        <EyeIcon size={16} aria-hidden="true" />
        Public repositories only. Private code stays out of reach.
      </li>
      <li>
        <LockIcon size={16} aria-hidden="true" />
        No access asked of GitHub, and no token kept.
      </li>
      <li>
        <UnlinkIcon size={16} aria-hidden="true" />
        Disconnect any time in Settings.
      </li>
    </ul>
  )
}

/** Offer GitHub to an account that signed up with Google, so its topics can come from its own repositories. */
export function GitHubStep({account, steps, next}: Props) {
  const {connectGitHub} = useIdentity()
  const navigate = useNavigate()
  const [status, setStatus] = useState('')
  const [busy, setBusy] = useState(false)
  const topics = welcomePath('topics', next)
  useDocumentTitle(titled('Connect GitHub'))

  async function connect() {
    setBusy(true)
    setStatus('Opening GitHub…')
    journeyEvent({name: 'onboarding', step: 'github', action: 'continue'})
    try {
      await connectGitHub(topics)
    } catch (caught) {
      setBusy(false)
      let message = 'GitHub could not be reached.'
      if (caught instanceof Error) message = caught.message
      setStatus(message)
    }
  }

  function skip() {
    journeyEvent({name: 'onboarding', step: 'github', action: 'skip'})
    navigate(topics, {replace: true})
  }

  if (account.github !== null) {
    return (
      <WelcomeFrame
        steps={steps}
        current="github"
        title="GitHub is connected."
        lede={`CodeCourt read the public repositories of @${account.github.login}.`}
        actions={
          <div className="welcome-actions-end">
            <Button variant="primary" trailingVisual={ArrowRightIcon} onClick={() => navigate(topics, {replace: true})}>
              Continue
            </Button>
          </div>
        }
      />
    )
  }

  return (
    <WelcomeFrame
      steps={steps}
      current="github"
      title="Practise on the code you write."
      lede="Connect GitHub and CodeCourt suggests topics from the languages and tags of your public repositories."
      actions={
        <>
          <p className="form-status" role="status">{status}</p>
          <div className="welcome-actions-end">
            <Button variant="invisible" onClick={skip} disabled={busy}>
              Skip
            </Button>
            <Button variant="primary" leadingVisual={MarkGithubIcon} onClick={() => void connect()} disabled={busy}>
              Connect GitHub
            </Button>
          </div>
        </>
      }
    >
      <Terms />
    </WelcomeFrame>
  )
}
