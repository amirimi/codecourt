import {PageLayout, Stack} from '@primer/react'
import {useApi} from '../api'
import {InvestigationRow} from '../components/ActivityRow'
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
  const empty = data.investigations.length === 0

  return (
    <PublicationLayout width="large">
      <PageLayout.Header>
        <Stack gap="condensed">
          <HistoryTabs active="activity" />
          <h1 className="display display-large">Everything you have worked on.</h1>
          <p className="lede">Investigations and the evidence kept from them.</p>
        </Stack>
      </PageLayout.Header>
      <PageLayout.Content>
        <Stack gap="normal">
          <KeepWorkPrompt />
          {empty && (
            <div className="quiet">
              <p className="note">
                Nothing yet. <InternalLink to="/investigate">Start an investigation</InternalLink>.
              </p>
            </div>
          )}
          <section className="tool-surface" aria-labelledby="investigations-heading">
            <header className="tool-surface-head">
              <h2 className="corpus-heading" id="investigations-heading">
                Investigations · {data.investigations.length} · {data.kept_count} kept{' '}
                {data.kept_count === 1 ? 'check' : 'checks'}
              </h2>
            </header>
            {data.investigations.length === 0 ? (
              <p className="note tool-surface-empty">
                No investigation has a recorded step yet. Kept checks appear here with the investigation that produced them.
              </p>
            ) : (
              <ul className="activity-list">
                {data.investigations.map((summary) => (
                  <InvestigationRow key={summary.id} summary={summary} action="Open" />
                ))}
              </ul>
            )}
          </section>
        </Stack>
      </PageLayout.Content>
    </PublicationLayout>
  )
}
