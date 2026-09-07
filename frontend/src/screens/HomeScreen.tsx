import {Button, Label, PageLayout, Stack, Text} from '@primer/react'
import {ArrowRightIcon, CheckIcon} from '@primer/octicons-react'
import {useNavigate} from 'react-router-dom'
import {useApi} from '../api'
import {Failure, Loading} from '../components/AsyncState'
import {InternalLink} from '../components/InternalLink'
import type {FacetGroup, HomeResponse, ReviewCard} from '../types'

function responseNote(count: number) {
  if (count === 0) return 'No responses yet'
  if (count === 1) return '1 response'
  return `${count} responses`
}

function CorpusRow({card, featured}: {card: ReviewCard; featured: boolean}) {
  return (
    <article className="index-row">
      <Stack gap="condensed">
        <Stack direction="horizontal" gap="normal" align="center" wrap="wrap" className="meta-row">
        <span>{card.repository}</span>
        <span>{card.language}</span>
        <Label variant="secondary">{card.tier}</Label>
        <span>
          {card.file_count} {card.file_count === 1 ? 'file' : 'files'} · +{card.additions} −{card.deletions}
        </span>
          <span>{responseNote(card.response_count)}</span>
          {featured && <span>Featured</span>}
          {card.reviewed && <Label variant="secondary"><CheckIcon size={12} /> Reviewed</Label>}
        </Stack>
        <h3><InternalLink to={card.url}>{card.title}</InternalLink></h3>
        <p>{card.purpose}</p>
      </Stack>
    </article>
  )
}

function FacetList({facet}: {facet: FacetGroup}) {
  return (
    <Stack gap="condensed">
      <h2 className="eyebrow">{facet.label}</h2>
      <Stack gap="none">
        {facet.options
          .filter((option) => option.count > 0)
          .map((option) => (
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
        <Stack gap="normal">
          <p className="eyebrow">REAL CHANGES. YOUR CALL BEFORE HINDSIGHT.</p>
          <h1 className="display display-hero measure">Would you have merged it?</h1>
          <p className="lede measure">
            Every change here was taken from public repository history. Some were reverted, hotfixed, or
            drew a CVE. Some were rejected in review. Some merged and caused no known problem. You decide
            first; the record comes after.
          </p>
        </Stack>
      </PageLayout.Header>

      <PageLayout.Content>
        <Stack gap="spacious">
          <Stack as="section" gap="normal" aria-labelledby="featured-heading">
            <p className="eyebrow">START HERE</p>
            <h2 className="display display-large" id="featured-heading">{featured.title}</h2>
            <Stack direction="horizontal" gap="normal" align="center" wrap="wrap" className="meta-row">
              <span>{featured.repository}</span>
              <span>{featured.language}</span>
              <Label variant="secondary">{featured.tier}</Label>
              <span>
                {featured.file_count} {featured.file_count === 1 ? 'file' : 'files'} · +{featured.additions} −{featured.deletions}
              </span>
              <span>{responseNote(featured.response_count)}</span>
            </Stack>
            <p className="lede measure">{featured.purpose}</p>
            <Stack direction="horizontal" gap="condensed" wrap="wrap">
              <Button variant="primary" size="large" trailingVisual={ArrowRightIcon} onClick={() => navigate(featured.url)}>
                {featured.reviewed ? 'Open the reveal' : 'Read the diff and decide'}
              </Button>
              {data.start_url && !featured.reviewed && (
                <Button size="large" onClick={() => navigate(data.start_url!)}>
                  Start a run through everything
                </Button>
              )}
            </Stack>
          </Stack>

          <hr className="rule" />

          <Stack as="section" gap="none" aria-labelledby="corpus-heading">
            <div className="section-head">
              <Stack gap="condensed">
              <p className="eyebrow">THE CORPUS</p>
              <h2 className="display display-medium" id="corpus-heading">
                {data.item_count} changes, each with a verifiable commit.
              </h2>
                <Text size="small" className="meta-row">
                  {data.reviewed_count} judged in this browser · {responseNote(data.response_count)} recorded across everyone
                </Text>
              </Stack>
            </div>
            {data.corpus.map((card) => (
              <CorpusRow key={card.slug} card={card} featured={card.slug === featured.slug} />
            ))}
          </Stack>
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
