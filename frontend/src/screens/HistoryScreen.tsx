import {PageLayout, Stack} from '@primer/react'
import {useApi} from '../api'
import {CallRow} from '../components/ActivityRow'
import {Failure, Loading} from '../components/AsyncState'
import {InternalLink} from '../components/InternalLink'
import {PublicationLayout} from '../components/PageShell'
import type {HistoryResponse} from '../types'
import {titled, useDocumentTitle} from '../pageTitle'

export function HistoryScreen() {
  const {data, error, loading} = useApi<HistoryResponse>('/api/history')
  useDocumentTitle(titled('History'))
  if (loading) return <Loading label="Reading your history" />
  if (error || !data) return <Failure error={error ?? new Error('History is unavailable.')} />

  return (
    <PublicationLayout width="large">
      <PageLayout.Header>
        <h1 className="display display-large">Every call you have kept.</h1>
      </PageLayout.Header>
      <PageLayout.Content>
        <Stack gap="normal">
          {data.entries.length === 0 && (
            <div className="quiet">
              <p className="note">
                Nothing yet. <InternalLink to="/journeys">Choose a journey</InternalLink>.
              </p>
            </div>
          )}
          {data.entries.length > 0 && (
            <ul className="activity-list" aria-label="Your work, newest first">
              {data.entries.map((entry) => (
                <CallRow key={entry.id} entry={entry} />
              ))}
            </ul>
          )}
        </Stack>
      </PageLayout.Content>
    </PublicationLayout>
  )
}
