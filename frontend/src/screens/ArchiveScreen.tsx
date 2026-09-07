import {Button, Checkbox, FormControl, Label, PageLayout, Stack, Text} from '@primer/react'
import {ArrowRightIcon, CheckIcon} from '@primer/octicons-react'
import {useLocation, useNavigate} from 'react-router-dom'
import {useApi} from '../api'
import {Failure, Loading} from '../components/AsyncState'
import {InternalLink} from '../components/InternalLink'
import type {ArchiveItem, ArchiveResponse, FacetOption} from '../types'

function resultSentence(count: number) {
  if (count === 0) return 'No items match.'
  if (count === 1) return 'One item matches.'
  if (count === 2) return 'Two items match.'
  return `${count} items match.`
}

function FilterOption({option}: {option: FacetOption}) {
  const navigate = useNavigate()
  return (
    <FormControl disabled={option.count === 0 && !option.selected}>
      <Checkbox checked={option.selected} onChange={() => navigate(option.href)} />
      <FormControl.Label>{option.label} <span className="facet-count">{option.count}</span></FormControl.Label>
    </FormControl>
  )
}

function ArchiveRow({item}: {item: ArchiveItem}) {
  return (
    <article className="index-row">
      <Stack gap="condensed">
        <Stack direction="horizontal" gap="normal" align="center" wrap="wrap" className="meta-row">
          <span>{item.repository}</span>
          <span>{item.language}</span>
          <Label variant="secondary">{item.tier}</Label>
          {item.reviewed && <Label variant="secondary"><CheckIcon size={12} /> Reviewed</Label>}
        </Stack>
        <h3><InternalLink to={item.url}>{item.title}</InternalLink></h3>
        <p>{item.purpose}</p>
        {item.reviewed && <Text size="small" className="body-muted">Motif · {item.motif}</Text>}
      </Stack>
    </article>
  )
}

export function ArchiveScreen() {
  const location = useLocation()
  const navigate = useNavigate()
  const {data, error, loading} = useApi<ArchiveResponse>(`/api/archive${location.search}`)

  if (loading) return <Loading label="Reading the archive" />
  if (error || !data) return <Failure error={error ?? new Error('The archive is unavailable.')} />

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
          <p className="eyebrow">THE ARCHIVE</p>
          <h1 className="display display-hero">Real changes, with receipts.</h1>
          <p className="lede measure">
            Browse the corpus, combine facets, and carry that exact selection through a continuous run.
          </p>
        </Stack>
      </PageLayout.Header>

      <PageLayout.Pane position="start" width="medium" divider="line" aria-label="Filters">
        <Stack gap="spacious">
          {data.stack_filter && (
            <Stack gap="condensed">
              <h2 className="eyebrow">Your stack</h2>
              <FormControl>
                <Checkbox
                  checked={data.stack_filter.selected}
                  onChange={() => navigate(data.stack_filter!.href)}
                />
                <FormControl.Label>Your stack <span className="facet-count">{data.stack_filter.count}</span></FormControl.Label>
              </FormControl>
            </Stack>
          )}
          {data.facets.map((facet) => (
            <Stack key={facet.key} gap="condensed">
              <h2 className="eyebrow">{facet.label}</h2>
              <Stack gap="condensed">
                {facet.options.map((option) => <FilterOption key={option.value} option={option} />)}
              </Stack>
            </Stack>
          ))}
        </Stack>
      </PageLayout.Pane>

      <PageLayout.Content>
        <Stack gap="normal">
          <Stack direction="horizontal" justify="space-between" align="start" gap="normal" wrap="wrap">
            <Stack gap="condensed">
              <p className="eyebrow">CURRENT SET</p>
              <h2 className="display display-large">{resultSentence(data.items.length)}</h2>
              {data.items.length > 0 && data.items.length < 3 && (
                <Text size="small" className="body-muted">
                  Small sets are expected in this corpus; the run contains only these matches.
                </Text>
              )}
            </Stack>
            {data.start_url && (
              <Button variant="primary" size="large" trailingVisual={ArrowRightIcon} onClick={() => navigate(data.start_url!)}>
                Start this run
              </Button>
            )}
          </Stack>

          {data.active_filters.length > 0 && (
            <Stack direction="horizontal" gap="condensed" wrap="wrap" aria-label="Active filters">
              {data.active_filters.map((filter) => (
                <Button key={`${filter.facet}-${filter.value}`} size="small" onClick={() => navigate(filter.href)}>
                  {filter.facet}: {filter.value} ×
                </Button>
              ))}
              <Button size="small" variant="invisible" onClick={() => navigate('/archive')}>Clear all</Button>
            </Stack>
          )}

          {data.items.length === 0 && (
            <Stack gap="condensed">
              <h3 className="display display-medium">There is no change behind this combination.</h3>
              <Text className="body-muted">Remove a facet to widen the set.</Text>
            </Stack>
          )}
          {data.reviewed_all && (
            <Stack gap="condensed">
              <h3 className="display display-medium">Every item in this set is already in this browser’s history.</h3>
              <Text className="body-muted">Nothing is reset or silently repeated.</Text>
            </Stack>
          )}

          <Stack gap="none">
            {data.items.map((item) => <ArchiveRow key={item.slug} item={item} />)}
          </Stack>
        </Stack>
      </PageLayout.Content>
    </PageLayout>
  )
}
