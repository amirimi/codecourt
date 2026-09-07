import {CheckIcon} from '@primer/octicons-react'
import {Stack} from '@primer/react'
import {InternalLink} from './InternalLink'
import type {FacetGroup, FacetOption} from '../types'

function Option({option}: {option: FacetOption}) {
  return (
    <Stack
      className={option.selected ? 'facet-option facet-option--on' : 'facet-option'}
      direction="horizontal"
      justify="space-between"
      align="center"
      gap="condensed"
    >
      <InternalLink to={option.href} muted={!option.selected}>
        {option.selected && <CheckIcon size={12} />} {option.label}
      </InternalLink>
      <span className="facet-count">{option.count}</span>
    </Stack>
  )
}

interface Props {
  facets: FacetGroup[]
  stackFilter: {count: number; selected: boolean; href: string} | null
  hiddenFacets?: string[]
}

export function FacetRail({facets, stackFilter, hiddenFacets = []}: Props) {
  return (
    <Stack gap="spacious" className="facet-list">
      {stackFilter && (
        <Stack gap="condensed">
          <h2 className="eyebrow">Your stack</h2>
          <Option option={{value: 'stack', label: 'Projects you import', ...stackFilter}} />
        </Stack>
      )}
      {facets
        .filter((facet) => !hiddenFacets.includes(facet.key))
        .map((facet) => {
          const options = facet.options.filter((option) => option.count > 0 || option.selected)
          if (options.length === 0) return null
          return (
            <Stack key={facet.key} gap="condensed">
              <h2 className="eyebrow">{facet.label}</h2>
              <Stack gap="none">
                {options.map((option) => <Option key={option.value} option={option} />)}
              </Stack>
            </Stack>
          )
        })}
    </Stack>
  )
}
