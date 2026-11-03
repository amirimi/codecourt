import {useState} from 'react'
import {Button} from '@primer/react'
import {CheckIcon} from '@primer/octicons-react'
import {useQueryClient} from '@tanstack/react-query'
import {requestJson, useApi} from '../../api'
import {Failure, Loading} from '../../components/AsyncState'
import {SignInDialog} from '../../components/account/SignInDialog'
import {TopicPicker} from '../../components/topics/TopicPicker'
import {useFollowPendingRead} from '../../components/topics/useFollowPendingRead'
import {useTopicChoice} from '../../components/topics/useTopicChoice'
import {useIdentity} from '../../identity/IdentityProvider'
import type {TopicsResponse} from '../../types'
import {SettingGroup, SettingRow} from './SettingRow'

function sameTopics(first: ReadonlySet<string>, second: readonly string[]) {
  return first.size === second.length && second.every((key) => first.has(key))
}

function GuestTopics() {
  const {me} = useIdentity()
  const [signingIn, setSigningIn] = useState(false)
  return (
    <SettingGroup title="Topics">
      <SettingRow label="Topics follow your account." status="Sign in to choose what Home leads with.">
        {me.sign_in_available && <Button variant="primary" onClick={() => setSigningIn(true)}>Sign in</Button>}
      </SettingRow>
      {signingIn && <SignInDialog onClose={() => setSigningIn(false)} />}
    </SettingGroup>
  )
}

function TopicEditor({saved, onSaved}: {saved: TopicsResponse; onSaved: (next: TopicsResponse) => void}) {
  const client = useQueryClient()
  const {selected, toggle: choose, add, withAdded, reset} = useTopicChoice(saved.selected)
  const [busy, setBusy] = useState(false)
  const [status, setStatus] = useState('')
  const [justSaved, setJustSaved] = useState(false)
  const unchanged = sameTopics(selected, saved.selected)
  const offered = withAdded(saved.topics)

  function toggle(key: string) {
    choose(key)
    setJustSaved(false)
  }

  async function save() {
    setBusy(true)
    setStatus('')
    try {
      const next = await requestJson<TopicsResponse>('/api/account/topics', {
        method: 'PUT',
        body: JSON.stringify({topics: [...selected]}),
      })
      onSaved(next)
      reset()
      setJustSaved(true)
      await client.invalidateQueries({queryKey: ['owner']})
    } catch (caught) {
      let message = 'Your topics were not saved.'
      if (caught instanceof Error) message = caught.message
      setStatus(message)
    } finally {
      setBusy(false)
    }
  }

  let saveVisual
  let saveLabel = 'Save topics'
  if (justSaved && unchanged) {
    saveVisual = CheckIcon
    saveLabel = 'Saved'
  }
  return (
    <section className="setting-group" aria-labelledby="topics-title">
      <h2 className="setting-group-title" id="topics-title">Your topics</h2>
      <div className="settings-topics">
        <TopicPicker
          topics={offered}
          selected={selected}
          onToggle={toggle}
          onAdd={async (text, asTyped) => {
            setJustSaved(false)
            return add(text, asTyped)
          }}
        />
      </div>
      <div className="settings-topics-actions">
        <p className="form-status" role="status">{status}</p>
        <Button variant="primary" leadingVisual={saveVisual} onClick={() => void save()} disabled={busy || unchanged}>
          {saveLabel}
        </Button>
      </div>
    </section>
  )
}

/** The topics Home leads with, editable with the same picker the onboarding wizard uses. */
export function TopicsSection() {
  const {me} = useIdentity()
  if (me.account === null) return <GuestTopics />
  return <AccountTopics />
}

function AccountTopics() {
  const {data, error, loading, setData, refresh} = useApi<TopicsResponse>('/api/account/topics')
  useFollowPendingRead(data?.dependencies_pending ?? false, refresh)
  if (loading) return <Loading label="Opening your topics" />
  if (error || !data) return <Failure error={error ?? new Error('Your topics are unavailable.')} />
  return <TopicEditor saved={data} onSaved={setData} />
}
