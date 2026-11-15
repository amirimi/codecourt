import {PageLayout, Stack} from '@primer/react'
import {useApi} from '../api'
import {Failure, Loading} from '../components/AsyncState'
import {PublicationLayout} from '../components/PageShell'
import {TrackEntry} from '../components/track/TrackEntry'
import type {ArchiveResponse} from '../types'
import {titled, useDocumentTitle} from '../pageTitle'

export function ArchiveScreen() {
  const {data, error, loading} = useApi<ArchiveResponse>('/api/archive')
  useDocumentTitle(titled('Practice'))

  if (loading) return <Loading label="Reading the archive" />
  if (error || !data) return <Failure error={error ?? new Error('The archive is unavailable.')} />

  return (
    <PublicationLayout width="xlarge">
      <PageLayout.Header>
        <Stack gap="condensed">
          <h1 className="display display-hero">Real changes, with receipts.</h1>
          <p className="lede">
            Every change here happened in a public repository and has a recorded outcome, revealed after your call.
          </p>
        </Stack>
      </PageLayout.Header>

      <PageLayout.Content>
        <Stack gap="normal">
          {data.tracks.map((summary) => (
            <div className="archive-track" key={summary.key}>
              <TrackEntry summary={summary} emphasis="quiet" others={[]} />
            </div>
          ))}
        </Stack>
      </PageLayout.Content>
    </PublicationLayout>
  )
}
