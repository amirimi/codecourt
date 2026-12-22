import {useEffect} from 'react'
import {PageLayout, Stack} from '@primer/react'
import {useLocation} from 'react-router-dom'
import {useApi} from '../api'
import {Failure, Loading} from '../components/AsyncState'
import {PublicationLayout} from '../components/PageShell'
import {SitePageSections} from '../components/SitePageSections'
import type {SitePageResponse} from '../types'
import {useDocumentTitle} from '../pageTitle'

type SitePageKey = 'contact' | 'privacy' | 'terms' | 'how-to-practice-code-review'

/** Bring the section an address names into view once the page holds it. */
function useNamedSection(ready: boolean) {
  const {hash} = useLocation()
  useEffect(() => {
    if (ready && hash !== '') document.getElementById(hash.slice(1))?.scrollIntoView()
  }, [ready, hash])
}

/** Contact, Privacy, Terms or the guide. */
export function SitePageScreen({pageKey}: {pageKey: SitePageKey}) {
  const {data, error, loading} = useApi<SitePageResponse>(`/api/pages/${pageKey}`)
  useDocumentTitle(data?.page_title ?? null)
  useNamedSection(data !== null)
  if (loading) return <Loading label="Opening the page" />
  if (error || !data) return <Failure error={error ?? new Error('This page is unavailable.')} />

  return (
    <PublicationLayout width="large">
      <PageLayout.Content>
        <Stack gap="normal">
          <h1 className="display display-large">{data.heading}</h1>
          {data.author !== null && <p className="note">By {data.author}</p>}
          {data.updated !== null && (
            <p className="mono site-page-date">
              Last updated <time dateTime={data.updated}>{data.updated}</time>
            </p>
          )}
          <SitePageSections sections={data.sections} />
        </Stack>
      </PageLayout.Content>
    </PublicationLayout>
  )
}
