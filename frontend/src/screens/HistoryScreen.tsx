import {PageLayout, Stack} from '@primer/react'
import {useApi} from '../api'
import {CallRow, InvestigationRow} from '../components/ActivityRow'
import {Failure, Loading} from '../components/AsyncState'
import {HistoryTabs} from '../components/HistoryTabs'
import {InternalLink} from '../components/InternalLink'
import {KeepWorkPrompt} from '../components/account/KeepWorkPrompt'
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
        <Stack gap="condensed">
          <HistoryTabs active="activity" />
          <h1 className="display display-large">Everything you have worked on.</h1>
        </Stack>
      </PageLayout.Header>
      <PageLayout.Content>
        <Stack gap="normal">
          <KeepWorkPrompt />
          {data.entries.length === 0 && (
            <div className="quiet">
              <p className="note">
                Nothing yet. <InternalLink to="/journeys">Choose a journey</InternalLink>.
              </p>
            </div>
          )}
          {data.entries.length > 0 && (
            <ul className="activity-list" aria-label="Your work, newest first">
              {data.entries.map((entry) => {
                if (entry.kind === 'call') return <CallRow key={entry.id} entry={entry} />
                return <InvestigationRow key={entry.id} summary={entry} action="Open" />
              })}
            </ul>
          )}
        </Stack>
      </PageLayout.Content>
    </PublicationLayout>
  )
}
