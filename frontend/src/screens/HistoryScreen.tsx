import {PageLayout, Stack} from '@primer/react'
import {useApi} from '../api'
import {InvestigationRow, PracticeResumeRow, PracticeRow} from '../components/ActivityRow'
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
  const empty = data.investigations.length === 0 && data.practice.length === 0 && !data.practice_in_progress

  return (
    <PublicationLayout width="large">
      <PageLayout.Header>
        <Stack gap="condensed">
          <HistoryTabs active="activity" />
          <h1 className="display display-large">Everything you have worked on.</h1>
          <p className="lede">
            Investigations and the evidence kept from them, then practice calls and the outcomes they were set against. The
            two stay separate because they establish different things.
          </p>
        </Stack>
      </PageLayout.Header>
      <PageLayout.Content>
        <Stack gap="normal">
          <KeepWorkPrompt />
          {empty && (
            <div className="quiet">
              <p className="note">
                Nothing yet. <InternalLink to="/investigate">Start an investigation</InternalLink> or{' '}
                <InternalLink to="/archive">practise on a historical change</InternalLink>.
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
          <section className="tool-surface" aria-labelledby="practice-heading">
            <header className="tool-surface-head">
              <h2 className="corpus-heading" id="practice-heading">
                Practice · {data.practice.length} {data.practice.length === 1 ? 'call' : 'calls'}
              </h2>
            </header>
            {data.practice.length === 0 && !data.practice_in_progress ? (
              <p className="note tool-surface-empty">No practice calls yet. Each one is set against a recorded outcome.</p>
            ) : (
              <ul className="activity-list">
                {data.practice_in_progress && <PracticeResumeRow entry={data.practice_in_progress} />}
                {data.practice.map((entry) => (
                  <PracticeRow key={entry.slug} entry={entry} />
                ))}
              </ul>
            )}
          </section>
        </Stack>
      </PageLayout.Content>
    </PublicationLayout>
  )
}
