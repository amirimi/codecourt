import {Button, Label, PageLayout, Stack} from '@primer/react'
import {ArrowRightIcon, CheckIcon, CodeIcon} from '@primer/octicons-react'
import {useNavigate} from 'react-router-dom'
import {useApi} from '../api'
import {Failure, Loading} from '../components/AsyncState'
import {InternalLink} from '../components/InternalLink'
import type {FacetGroup, HomeResponse, ReviewCard} from '../types'

function responseNote(count: number) {
  if (count === 0) return 'no responses yet'
  if (count === 1) return '1 response'
  return `${count} responses`
}

function Tally({card}: {card: ReviewCard}) {
  return (
    <span className="tally">
      <b>+{card.additions}</b> <b>−{card.deletions}</b>
    </span>
  )
}

function CorpusRow({card, featured}: {card: ReviewCard; featured: boolean}) {
  return (
    <li className="corpus-row">
      <p className="corpus-title"><InternalLink to={card.url}>{card.title}</InternalLink></p>
      <p className="corpus-meta">
        {card.repository} · {card.language} · {card.tier} · {card.file_count}{' '}
        {card.file_count === 1 ? 'file' : 'files'} · {responseNote(card.response_count)}
        {featured && ' · featured'}
      </p>
      <span className="corpus-numbers">
        <Tally card={card} />
        {card.reviewed && <span className="corpus-state"><CheckIcon size={12} /> Reviewed</span>}
      </span>
    </li>
  )
}

function FacetList({facet}: {facet: FacetGroup}) {
  const options = facet.options.filter((option) => option.count > 0)
  if (options.length === 0) return null
  return (
    <Stack gap="condensed" className="facet-list">
      <h2 className="eyebrow">{facet.label}</h2>
      <Stack gap="none">
        {options.map((option) => (
          <Stack key={option.value} direction="horizontal" justify="space-between" gap="condensed" align="center">
            <InternalLink to={option.href} muted>{option.label}</InternalLink>
            <span className="facet-count">{option.count}</span>
          </Stack>
        ))}
      </Stack>
    </Stack>
  )
}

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

          <section className="tool-surface" aria-labelledby="corpus-heading">
            <header className="tool-surface-head">
              <h2 className="corpus-heading" id="corpus-heading">
                {data.item_count} changes, each with a verifiable commit
              </h2>
              <Label variant="secondary">{data.item_count - data.reviewed_count} unjudged</Label>
            </header>
            <ul className="corpus-list">
              {data.corpus.map((card) => (
                <CorpusRow key={card.slug} card={card} featured={card.slug === featured.slug} />
              ))}
            </ul>
          </section>
        </Stack>
      </PageLayout.Content>

      <PageLayout.Pane position="end" width="medium" divider="line" aria-label="Browse the corpus by facet">
        <Stack gap="spacious">
          {data.stack_filter && data.stack_filter.count > 0 && (
            <Stack gap="condensed">
              <h2 className="eyebrow">Your stack</h2>
              <Stack direction="horizontal" justify="space-between" gap="condensed" align="center">
                <InternalLink to={data.stack_filter.href} muted>Projects you import</InternalLink>
                <span className="facet-count">{data.stack_filter.count}</span>
              </Stack>
            </Stack>
          )}
          {data.facets
            .filter((facet) => facet.key !== 'motif')
            .map((facet) => <FacetList key={facet.key} facet={facet} />)}
        </Stack>
      </PageLayout.Pane>
    </PageLayout>
  )
}
