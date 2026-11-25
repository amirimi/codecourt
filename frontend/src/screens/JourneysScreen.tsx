import {PageLayout, Stack} from '@primer/react'
import {useApi} from '../api'
import {Failure, Loading} from '../components/AsyncState'
import {PublicationLayout} from '../components/PageShell'
import {SiteFooter} from '../components/SiteFooter'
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
          <h1 className="display display-hero">Make the call, then see what happened.</h1>
          <p className="lede">Each journey is a run of related changes, taken one call at a time.</p>
        </Stack>
      </PageLayout.Header>

      <PageLayout.Content>
        <Stack gap="normal">
          {data.journeys.map((summary) => (
            <div className="archive-journey" key={summary.key}>
              <JourneyEntry summary={summary} emphasis="quiet" others={[]} />
            </div>
          ))}
        </Stack>
      </PageLayout.Content>
      <SiteFooter />
    </PublicationLayout>
  )
}
