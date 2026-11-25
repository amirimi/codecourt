import {PageLayout, Stack} from '@primer/react'
import {useApi} from '../api'
import {Failure, Loading} from '../components/AsyncState'
import {PublicationLayout} from '../components/PageShell'
import type {SitePageResponse, SitePageSection, SitePageSegment} from '../types'
import {useDocumentTitle} from '../pageTitle'

type SitePageKey = 'contact' | 'privacy' | 'terms'

function SegmentText({segment}: {segment: SitePageSegment}) {
  if (segment.href === null) return <>{segment.text}</>
  return <a href={segment.href}>{segment.text}</a>
}

function SectionText({section}: {section: SitePageSection}) {
  return (
    <section className="site-page-section">
      {section.heading !== null && <h2>{section.heading}</h2>}
      {section.paragraphs.map((paragraph, index) => (
        <p key={index}>
          {paragraph.map((segment, position) => (
            <SegmentText key={position} segment={segment} />
          ))}
        </p>
      ))}
    </section>
  )
}

/** Contact, Privacy or Terms, in the words the server also writes into the page. */
export function SitePageScreen({pageKey}: {pageKey: SitePageKey}) {
  const {data, error, loading} = useApi<SitePageResponse>(`/api/pages/${pageKey}`)
  useDocumentTitle(data?.page_title ?? null)
  if (loading) return <Loading label="Opening the page" />
  if (error || !data) return <Failure error={error ?? new Error('This page is unavailable.')} />

  return (
    <PublicationLayout width="large">
      <PageLayout.Content>
        <Stack gap="normal">
          <h1 className="display display-large">{data.heading}</h1>
          {data.updated !== null && (
            <p className="mono site-page-date">
              Last updated <time dateTime={data.updated}>{data.updated}</time>
            </p>
          )}
          {data.sections.map((section, index) => (
            <SectionText key={index} section={section} />
          ))}
        </Stack>
      </PageLayout.Content>
    </PublicationLayout>
  )
}
