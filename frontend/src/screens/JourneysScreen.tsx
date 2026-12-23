import {PageLayout, Stack} from '@primer/react'
import {useApi} from '../api'
import {Failure, Loading} from '../components/AsyncState'
import {PublicationLayout} from '../components/PageShell'
import {InternalLink} from '../components/InternalLink'
import {CaseLinks} from '../components/journey/CaseLinks'
import {JourneyEntry} from '../components/journey/JourneyEntry'
import type {JourneysResponse} from '../types'
import {JOURNEYS_TITLE, useDocumentTitle} from '../pageTitle'

export function JourneysScreen() {
  const {data, error, loading} = useApi<JourneysResponse>('/api/journeys')
  useDocumentTitle(JOURNEYS_TITLE)

  if (loading) return <Loading label="Opening the journeys" />
  if (error || !data) return <Failure error={error ?? new Error('The journeys are unavailable.')} />

  return (
    <PublicationLayout width="xlarge">
      <PageLayout.Header>
        <Stack gap="condensed">
          <h1 className="display display-hero">Code review exercises</h1>
          <p className="lede">
            Each journey is a run of related changes, taken one call at a time. Browse{' '}
            <InternalLink to="/python-code-review">Python exercises</InternalLink> or{' '}
            <InternalLink to="/go-code-review">Go exercises</InternalLink>,{' '}
            <InternalLink to="/how-to-practice-code-review">see a worked example</InternalLink> or{' '}
            <a href="/cases.atom">subscribe to new cases</a>.
          </p>
        </Stack>
      </PageLayout.Header>

      <PageLayout.Content>
        <Stack gap="normal">
          {data.journeys.map((summary) => (
            <div className="archive-journey" key={summary.key}>
              <JourneyEntry summary={summary} emphasis="quiet" others={[]}>
                <CaseLinks cases={summary.cases} />
              </JourneyEntry>
            </div>
          ))}
        </Stack>
      </PageLayout.Content>
    </PublicationLayout>
  )
}
