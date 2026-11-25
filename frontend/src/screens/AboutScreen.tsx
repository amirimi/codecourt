import {PageLayout, Stack} from '@primer/react'
import {useApi} from '../api'
import {Failure, Loading} from '../components/AsyncState'
import {InternalLink} from '../components/InternalLink'
import {PublicationLayout} from '../components/PageShell'
import {InlineCode} from '../components/journey/InlineCode'
import type {AboutJourney, AboutResponse} from '../types'
import {ABOUT_TITLE, useDocumentTitle} from '../pageTitle'

const OWNER_URL = 'https://github.com/amirimi'

function JourneyCases({journey}: {journey: AboutJourney}) {
  const headingId = `about-${journey.key}`
  return (
    <section aria-labelledby={headingId}>
      <h2 className="corpus-heading" id={headingId}>
        <InternalLink to={journey.url}>{journey.title}</InternalLink>
      </h2>
      <ul className="about-cases">
        {journey.cases.map((entry) => (
          <li key={entry.key}>
            <InternalLink to={entry.url}>
              <InlineCode text={entry.title} />
            </InternalLink>
          </li>
        ))}
      </ul>
    </section>
  )
}

/** What LiCode is, who made it, and every case by title. No title says how its change turned out. */
export function AboutScreen() {
  const {data, error, loading} = useApi<AboutResponse>('/api/about')
  useDocumentTitle(ABOUT_TITLE)
  if (loading) return <Loading label="Opening About" />
  if (error || !data) return <Failure error={error ?? new Error('About is unavailable.')} />

  return (
    <PublicationLayout width="large">
      <PageLayout.Content>
        <Stack gap="spacious">
          <Stack as="header" gap="normal">
            <h1 className="display display-large">About LiCode</h1>
            <p className="lede">
              LiCode is a code review practice site. Each case is a change you read, decide on, and then see the outcome of. Most are real
              pull requests from open-source projects, and the rest are written for LiCode or adapted from real bugs.
            </p>
            <p className="note measure">
              <a href={OWNER_URL}>Amir Karimi</a> made LiCode in 2026. It is unrelated to Licode, the open-source WebRTC project.
            </p>
          </Stack>
          {data.journeys.map((journey) => (
            <JourneyCases key={journey.key} journey={journey} />
          ))}
        </Stack>
      </PageLayout.Content>
    </PublicationLayout>
  )
}
