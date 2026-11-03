import {useState} from 'react'
import {Button, Spinner} from '@primer/react'
import {ArrowLeftIcon, ArrowRightIcon} from '@primer/octicons-react'
import {useQueryClient} from '@tanstack/react-query'
import {useNavigate} from 'react-router-dom'
import {trackEvent} from '../../analytics'
import {requestJson, useApi} from '../../api'
import {TopicPicker} from '../../components/topics/TopicPicker'
import {useFollowPendingRead} from '../../components/topics/useFollowPendingRead'
import {ME_KEY} from '../../identity/IdentityProvider'
import type {Account} from '../../identity/types'
import {destinationLabel, welcomePath, type WelcomeStep} from '../../identity/welcome'
import {titled, useDocumentTitle} from '../../pageTitle'
import type {TopicsResponse} from '../../types'
import {WelcomeFrame} from './WelcomeFrame'

interface Props {
  account: Account
  steps: WelcomeStep[]
  next: string
}

type Finish = 'continue' | 'skip'

function ledeFor(payload: TopicsResponse, account: Account) {
  if (payload.source === 'github' && account.github !== null) {
    return `From what @${account.github.login} pushed in the last two years.`
  }
  return 'Pick the ones you work with. Home leads with them.'
}

function TopicChoice({payload, account, steps, next}: Props & {payload: TopicsResponse}) {
  const client = useQueryClient()
  const navigate = useNavigate()
  const [selected, setSelected] = useState<ReadonlySet<string>>(() => new Set(payload.selected))
  const [busy, setBusy] = useState(false)
  const [status, setStatus] = useState('')

  function toggle(key: string) {
    const changed = new Set(selected)
    if (changed.has(key)) {
      changed.delete(key)
    } else {
      changed.add(key)
    }
    setSelected(changed)
  }

  async function finish(action: Finish) {
    let topics = [...selected]
    if (action === 'skip') topics = []
    setBusy(true)
    setStatus('')
    try {
      await requestJson<TopicsResponse>('/api/account/topics', {method: 'PUT', body: JSON.stringify({topics})})
      trackEvent({name: 'onboarding', step: 'topics', action})
      await client.invalidateQueries({queryKey: ME_KEY})
      await client.invalidateQueries({queryKey: ['owner']})
      navigate(next, {replace: true})
    } catch (caught) {
      setBusy(false)
      let message = 'Your topics were not saved.'
      if (caught instanceof Error) message = caught.message
      setStatus(message)
    }
  }

  return (
    <WelcomeFrame
      steps={steps}
      current="topics"
      title="Choose what to practise."
      lede={ledeFor(payload, account)}
      actions={
        <>
          {steps.includes('github') && (
            <Button
              variant="invisible"
              leadingVisual={ArrowLeftIcon}
              onClick={() => navigate(welcomePath('github', next), {replace: true})}
              disabled={busy}
            >
              Back
            </Button>
          )}
          <p className="form-status" role="status">{status}</p>
          <div className="welcome-actions-end">
            <span className="mono welcome-count" aria-live="polite">
              {selected.size} selected
            </span>
            <Button variant="invisible" onClick={() => void finish('skip')} disabled={busy}>
              Skip
            </Button>
            <Button
              variant="primary"
              trailingVisual={ArrowRightIcon}
              onClick={() => void finish('continue')}
              disabled={busy || selected.size === 0}
            >
              {destinationLabel(next)}
            </Button>
          </div>
        </>
      }
    >
      <TopicPicker topics={payload.topics} selected={selected} onToggle={toggle} />
    </WelcomeFrame>
  )
}

/** Choose topics from the list LiCode offers this account, then return to the page sign-in started from. */
export function TopicsStep({account, steps, next}: Props) {
  const {data, error, loading, refresh} = useApi<TopicsResponse>('/api/account/topics')
  useFollowPendingRead(data?.dependencies_pending ?? false, refresh)
  useDocumentTitle(titled('Choose topics'))
  if (loading || error || !data) {
    let body = <Spinner size="medium" srText="Finding your topics" />
    if (error) body = <p className="form-status" role="alert">{error.message}</p>
    return (
      <WelcomeFrame steps={steps} current="topics" title="Choose what to practise." lede="" actions={null}>
        <div className="welcome-pending">{body}</div>
      </WelcomeFrame>
    )
  }
  return <TopicChoice payload={data} account={account} steps={steps} next={next} />
}
