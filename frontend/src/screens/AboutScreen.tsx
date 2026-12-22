import {PageLayout, Stack} from '@primer/react'
import {useApi} from '../api'
import {Failure, Loading} from '../components/AsyncState'
import {InternalLink} from '../components/InternalLink'
import {PublicationLayout} from '../components/PageShell'
import {SitePageSections} from '../components/SitePageSections'
import {CaseLinks} from '../components/journey/CaseLinks'
import type {AboutJourney, AboutResponse} from '../types'
import {ABOUT_TITLE, useDocumentTitle} from '../pageTitle'

function JourneyCases({journey}: {journey: AboutJourney}) {
  const headingId = `about-${journey.key}`
  return (
    <section aria-labelledby={headingId}>
      <h2 className="corpus-heading" id={headingId}>
        <InternalLink to={journey.url}>{journey.title}</InternalLink>
      </h2>
      <CaseLinks cases={journey.cases} />
    </section>
  )
}

/** What CodeCourt is, who runs it, and every case by title. */
export function AboutScreen() {
  const {data, error, loading} = useApi<AboutResponse>('/api/about')
  useDocumentTitle(ABOUT_TITLE)
  if (loading) return <Loading label="Opening About" />
  if (error || !data) return <Failure error={error ?? new Error('About is unavailable.')} />

  return (
    <PublicationLayout width="large">
      <PageLayout.Content>
        <Stack gap="spacious">
          <Stack gap="normal">
            <h1 className="display display-large">{data.page.heading}</h1>
            <SitePageSections sections={data.page.sections} />
          </Stack>
          {data.journeys.map((journey) => (
            <JourneyCases key={journey.key} journey={journey} />
          ))}
        </Stack>
      </PageLayout.Content>
    </PublicationLayout>
  )
}
