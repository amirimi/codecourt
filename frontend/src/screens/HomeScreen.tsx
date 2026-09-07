import {Button, Label, PageLayout, Stack} from '@primer/react'
import {ArrowRightIcon, CodeIcon} from '@primer/octicons-react'
import {useNavigate} from 'react-router-dom'
import {useApi} from '../api'
import {Failure, Loading} from '../components/AsyncState'
import {ChangeList, ChangeRow, Tally, responseNote} from '../components/ChangeList'
import {FacetRail} from '../components/FacetRail'
import type {HomeResponse} from '../types'

export function HomeScreen() {
  const navigate = useNavigate()
  const {data, error, loading} = useApi<HomeResponse>('/api/home')
  if (loading) return <Loading label="Opening the corpus" />
  if (error || !data) return <Failure error={error ?? new Error('The corpus is unavailable.')} />
  const {featured} = data

  return (
    <PageLayout
      containerWidth="xlarge"
      padding="none"
      rowGap="normal"
      columnGap="normal"
      className="register-publication"
    >
      <PageLayout.Header>
        <Stack gap="condensed">
          <p className="eyebrow">REAL CHANGES. YOUR CALL BEFORE HINDSIGHT.</p>
          <h1 className="display display-large">Would you have merged it?</h1>
          <p className="home-lede">
            You are accountable for every change you approve, including the ones a model wrote. Each item
            here is a real change from public history — later reverted, hotfixed, CVE-linked, rejected in
            review, or merged with no known problem. Decide first. The record comes after.
          </p>
          <p className="stat-strip">
            {data.item_count} changes · {data.response_count} responses recorded ·{' '}
            {data.reviewed_count} judged in this browser
          </p>
        </Stack>
      </PageLayout.Header>

      <PageLayout.Content>
        <Stack gap="normal">
          <section className="tool-surface" aria-labelledby="featured-heading">
            <header className="tool-surface-head">
              <span className="eyebrow">START HERE</span>
              <span className="corpus-meta">{featured.repository} · {featured.language} · {featured.tier}</span>
            </header>
            <div className="featured-body">
              <Stack gap="condensed">
                <h2 id="featured-heading" className="featured-title">{featured.title}</h2>
                <p className="corpus-meta">
                  <CodeIcon size={14} /> {featured.file_count} {featured.file_count === 1 ? 'file' : 'files'} changed{' '}
                  <Tally card={featured} /> · {responseNote(featured.response_count)}
                </p>
                <p className="featured-purpose">{featured.purpose}</p>
                <Stack direction="horizontal" gap="condensed" wrap="wrap">
                  <Button variant="primary" trailingVisual={ArrowRightIcon} onClick={() => navigate(featured.url)}>
                    {featured.reviewed ? 'Open the reveal' : 'Read the diff and decide'}
                  </Button>
                  {data.start_url && (
                    <Button onClick={() => navigate(data.start_url!)}>Run the whole set</Button>
                  )}
                </Stack>
              </Stack>
            </div>
          </section>

          <ChangeList
            heading={`${data.item_count} changes, each with a verifiable commit`}
            headingId="corpus-heading"
            action={<Label variant="secondary">{data.item_count - data.reviewed_count} unjudged</Label>}
          >
            {data.corpus.map((card) => (
              <ChangeRow
                key={card.slug}
                card={card}
                note={card.slug === featured.slug ? 'featured' : undefined}
              />
            ))}
          </ChangeList>
        </Stack>
      </PageLayout.Content>

      <PageLayout.Pane position="end" width="medium" divider="line" aria-label="Browse the corpus by facet">
        <FacetRail facets={data.facets} stackFilter={data.stack_filter} hiddenFacets={['motif']} />
      </PageLayout.Pane>
    </PageLayout>
  )
}
