import {Button, PageLayout, Stack, Text} from '@primer/react'
import {ArrowRightIcon, XIcon} from '@primer/octicons-react'
import {useLocation, useNavigate} from 'react-router-dom'
import {useApi} from '../api'
import {Failure, Loading} from '../components/AsyncState'
import {ChangeList, ChangeRow} from '../components/ChangeList'
import {FacetRail} from '../components/FacetRail'
import {PublicationLayout} from '../components/PageShell'
import {TrackEntry} from '../components/track/TrackEntry'
import type {ArchiveResponse} from '../types'
import {titled, useDocumentTitle} from '../pageTitle'

function resultSentence(count: number) {
  if (count === 0) return 'No items match'
  if (count === 1) return 'One item matches'
  if (count === 2) return 'Two items match'
  return `${count} items match`
}

export function ArchiveScreen() {
  const location = useLocation()
  const navigate = useNavigate()
  const {data, error, loading} = useApi<ArchiveResponse>(`/api/archive${location.search}`)
  useDocumentTitle(titled('Practice'))

  if (loading) return <Loading label="Reading the archive" />
  if (error || !data) return <Failure error={error ?? new Error('The archive is unavailable.')} />

  return (
    <PublicationLayout width="xlarge">
      <PageLayout.Header>
        <Stack gap="condensed">
          <p className="eyebrow">Practice · historical changes</p>
          <h1 className="display display-hero">Real changes, with receipts.</h1>
          <p className="lede">
            Every change here happened in a public repository and has a recorded outcome, revealed after your call.
            Combine facets, then carry that exact selection through a continuous run.
          </p>
          <p className="stat-strip">
            {data.item_count} changes in this set · {data.response_count} calls recorded ·{' '}
            {data.reviewed_count} judged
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
          {data.active_filters.length > 0 && (
            <Stack direction="horizontal" gap="condensed" wrap="wrap" align="center" aria-label="Active filters">
              {data.active_filters.map((filter) => (
                <Button
                  key={`${filter.facet}-${filter.value}`}
                  size="small"
                  trailingVisual={XIcon}
                  onClick={() => navigate(filter.href)}
                >
                  {filter.facet}: {filter.value}
                </Button>
              ))}
              <Button size="small" variant="invisible" onClick={() => navigate('/archive')}>Clear all</Button>
            </Stack>
          )}

          <ChangeList
            heading={resultSentence(data.items.length)}
            headingId="results-heading"
            action={
              data.start_url && (
                <Button size="small" variant="primary" trailingVisual={ArrowRightIcon} onClick={() => navigate(data.start_url!)}>
                  Start this run
                </Button>
              )
            }
          >
            {data.items.map((item) => (
              <ChangeRow key={item.slug} card={item} note={item.reviewed ? `motif · ${item.motif}` : undefined} />
            ))}
          </ChangeList>

          {data.items.length === 0 && (
            <Stack gap="condensed">
              <h2 className="display display-medium">There is no change behind this combination.</h2>
              <Text className="body-muted">Remove a facet to widen the set.</Text>
            </Stack>
          )}
          {data.reviewed_all && (
            <Stack gap="condensed">
              <h2 className="display display-medium">Every item in this set is already in your history.</h2>
              <Text className="body-muted">Nothing is reset or silently repeated. Widen the set to continue.</Text>
            </Stack>
          )}
        </Stack>
      </PageLayout.Content>

      <PageLayout.Pane position="end" width="medium" divider="line" aria-label="Filters">
        <FacetRail facets={data.facets} stackFilter={data.stack_filter} />
      </PageLayout.Pane>
    </PublicationLayout>
  )
}
