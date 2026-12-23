import {PageLayout, Stack} from '@primer/react'
import {useApi} from '../api'
import {Failure, Loading} from '../components/AsyncState'
import {InternalLink} from '../components/InternalLink'
import {PublicationLayout} from '../components/PageShell'
import {SitePageSections} from '../components/SitePageSections'
import {CaseLinks} from '../components/journey/CaseLinks'
import type {LanguageGroup, LanguageJourney, LanguageResponse} from '../types'
import {useDocumentTitle} from '../pageTitle'

type LanguageKey = 'python-code-review' | 'go-code-review'

function JourneyListing({journey}: {journey: LanguageJourney}) {
  return (
    <div>
      <h3 className="corpus-heading">
        <InternalLink to={journey.url}>{journey.title}</InternalLink>
      </h3>
      <p className="note">{journey.destination}</p>
      <CaseLinks cases={journey.cases} />
    </div>
  )
}

function GroupSection({group}: {group: LanguageGroup}) {
  return (
    <Stack as="section" gap="normal">
      <div>
        <h2 className="display display-medium">{group.heading}</h2>
        {group.text !== null && <p className="note">{group.text}</p>}
      </div>
      {group.journeys.map((journey) => (
        <JourneyListing key={journey.key} journey={journey} />
      ))}
    </Stack>
  )
}

/** What to look for when reviewing one language, then every journey in it by theme. */
export function LanguageScreen({pageKey}: {pageKey: LanguageKey}) {
  const {data, error, loading} = useApi<LanguageResponse>(`/api/languages/${pageKey}`)
  useDocumentTitle(data?.page_title ?? null)
  if (loading) return <Loading label="Opening the exercises" />
  if (error || !data) return <Failure error={error ?? new Error('These exercises are unavailable.')} />

  return (
    <PublicationLayout width="large">
      <PageLayout.Content>
        <Stack gap="spacious">
          <Stack gap="normal">
            <h1 className="display display-large">{data.heading}</h1>
            <SitePageSections sections={data.sections} />
          </Stack>
          {data.groups.map((group) => (
            <GroupSection key={group.heading} group={group} />
          ))}
        </Stack>
      </PageLayout.Content>
    </PublicationLayout>
  )
}
