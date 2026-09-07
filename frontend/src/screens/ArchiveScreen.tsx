import {useMemo} from 'react'
import {Button, Checkbox, FormControl, Label, Stack} from '@primer/react'
import {ArrowRightIcon, CheckIcon, FilterIcon} from '@primer/octicons-react'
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
      <Checkbox
        checked={option.selected}
        onChange={() => navigate(option.href)}
      />
      <FormControl.Label>{option.label} <span className="facet-count">{option.count}</span></FormControl.Label>
    </FormControl>
  )
}

function ArchiveRow({item}: {item: ArchiveItem}) {
  return (
    <article className="archive-row">
      <div className="archive-row-meta">
        <span>{item.repository}</span>
        <span>{item.language}</span>
        <Label variant="secondary">{item.tier}</Label>
        {item.reviewed && <Label variant="secondary"><CheckIcon size={12} /> Reviewed</Label>}
      </div>
      <h3><InternalLink to={item.url}>{item.title}</InternalLink></h3>
      <p>{item.purpose}</p>
    </article>
  )
}

export function ArchiveScreen() {
  const location = useLocation()
  const navigate = useNavigate()
  const {data, error, loading} = useApi<ArchiveResponse>(`/api/archive${location.search}`)
  const grouped = useMemo(() => {
    const output = new Map<string, ArchiveItem[]>()
    data?.items.forEach((item) => output.set(item.motif, [...(output.get(item.motif) ?? []), item]))
    return output
  }, [data])

  if (loading) return <Loading label="Reading the archive" />
  if (error || !data) return <Failure error={error ?? new Error('The archive is unavailable.')} />

  return (
    <main className="publication-page archive-page">
      <header className="publication-heading">
        <div>
          <p className="eyebrow">THE ARCHIVE</p>
          <h1>Real changes, with receipts.</h1>
        </div>
        <p>Browse the corpus, combine facets, and carry that exact selection through a continuous run.</p>
      </header>

      <div className="archive-layout">
        <aside className="filter-panel" aria-labelledby="filters-heading">
          <h2 id="filters-heading"><FilterIcon size={18} /> Filters</h2>
          {data.stack_filter && (
            <fieldset>
              <legend>Your stack</legend>
              <FormControl>
                <Checkbox
                  checked={data.stack_filter.selected}
                  onChange={() => navigate(data.stack_filter!.href)}
                />
                <FormControl.Label>Your stack <span className="facet-count">{data.stack_filter.count}</span></FormControl.Label>
              </FormControl>
            </fieldset>
          )}
          {data.facets.map((facet) => (
            <fieldset key={facet.key}>
              <legend>{facet.label}</legend>
              <Stack gap="condensed">
                {facet.options.map((option) => <FilterOption key={option.value} option={option} />)}
              </Stack>
            </fieldset>
          ))}
        </aside>

        <section className="archive-results" aria-labelledby="results-heading">
          <header className="archive-results-heading">
            <div>
              <p className="eyebrow">CURRENT SET</p>
              <h2 id="results-heading">{resultSentence(data.items.length)}</h2>
              {data.items.length > 0 && data.items.length < 3 && <p>Small sets are expected in this corpus; the run contains only these matches.</p>}
            </div>
            {data.start_url && (
              <Button variant="primary" trailingVisual={ArrowRightIcon} onClick={() => navigate(data.start_url!)}>
                Start this run
              </Button>
            )}
          </header>

          {data.active_filters.length > 0 && (
            <div className="active-filters" aria-label="Active filters">
              {data.active_filters.map((filter) => (
                <Button key={`${filter.facet}-${filter.value}`} size="small" onClick={() => navigate(filter.href)}>
                  {filter.facet}: {filter.value} ×
                </Button>
              ))}
              <Button size="small" variant="invisible" onClick={() => navigate('/archive')}>Clear all</Button>
            </div>
          )}

          {data.items.length === 0 && (
            <section className="plain-empty-state">
              <h3>There is no change behind this combination.</h3>
              <p>Remove a facet to widen the set.</p>
            </section>
          )}
          {data.reviewed_all && (
            <section className="plain-empty-state">
              <h3>Every item in this set is already in this browser’s history.</h3>
              <p>Nothing is reset or silently repeated.</p>
            </section>
          )}
          {[...grouped.entries()].map(([motif, items]) => (
            <section className="archive-group" key={motif}>
              <header><p className="eyebrow">REVIEW MOTIF</p><h2>{motif}</h2></header>
              {items.map((item) => <ArchiveRow key={item.slug} item={item} />)}
            </section>
          ))}
        </section>
      </div>
    </main>
  )
}
