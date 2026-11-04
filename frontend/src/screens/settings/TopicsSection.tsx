import {useEffect, useState} from 'react'
import {Button} from '@primer/react'
import {useQueryClient} from '@tanstack/react-query'
import {requestJson, useApi} from '../../api'
import {Failure, Loading} from '../../components/AsyncState'
import {SignInDialog} from '../../components/account/SignInDialog'
import {TopicPicker} from '../../components/topics/TopicPicker'
import {useFollowPendingRead} from '../../components/topics/useFollowPendingRead'
import {useSaveLatest} from '../../components/topics/useSaveLatest'
import {useTopicChoice} from '../../components/topics/useTopicChoice'
import {ME_KEY, useIdentity} from '../../identity/IdentityProvider'
import type {TopicsResponse} from '../../types'
import {SettingGroup, SettingRow} from './SettingRow'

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

interface EditorProps {
  saved: TopicsResponse
  onboarded: boolean
  onSaved: (next: TopicsResponse) => void
}

function TopicEditor({saved, onboarded, onSaved}: EditorProps) {
  const client = useQueryClient()
  const {selected, chosen, offered, toggle, hold, add} = useTopicChoice(saved.selected, saved.topics)
  const {save, retry, failed} = useSaveLatest(async (topics: string[]) => {
    const body = JSON.stringify({topics})
    onSaved(await requestJson<TopicsResponse>('/api/account/topics', {method: 'PUT', keepalive: true, body}))
    if (!onboarded) void client.invalidateQueries({queryKey: ME_KEY})
    void client.invalidateQueries({queryKey: ['owner']})
  })

  useEffect(() => {
    if (chosen !== null) save([...chosen])
  }, [chosen])

  useEffect(() => {
    if (!onboarded && !saved.dependencies_pending && selected.size > 0) hold()
  }, [onboarded, saved.dependencies_pending, selected.size])

  return (
    <section className="setting-group" aria-label="Topics">
      <div className="settings-topics">
        <TopicPicker topics={offered} selected={selected} saveCap={saved.save_cap} onToggle={toggle} onAdd={add} />
        {failed && (
          <p className="settings-topics-failed" role="alert">
            Your topics were not saved.{' '}
            <button type="button" className="link-button" onClick={retry}>
              Try again
            </button>
          </p>
        )}
      </div>
    </section>
  )
}

/** The topics Home leads with, editable with the same picker the onboarding wizard uses. Each change saves itself. */
export function TopicsSection() {
  const {me} = useIdentity()
  if (me.account === null) return <GuestTopics />
  return <AccountTopics onboarded={me.account.onboarded} />
}

function AccountTopics({onboarded}: {onboarded: boolean}) {
  const {data, error, loading, setData, refresh} = useApi<TopicsResponse>('/api/account/topics')
  useFollowPendingRead(data?.dependencies_pending ?? false, refresh)
  if (loading) return <Loading label="Opening your topics" />
  if (error || !data) return <Failure error={error ?? new Error('Your topics are unavailable.')} />
  return <TopicEditor saved={data} onboarded={onboarded} onSaved={setData} />
}
