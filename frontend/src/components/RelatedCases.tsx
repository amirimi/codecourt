import {Stack} from '@primer/react'
import {InternalLink} from './InternalLink'
import type {RelatedCase} from '../types'

export function RelatedCases({cases, motif}: {cases: RelatedCase[]; motif: string}) {
  if (cases.length === 0) return null
  return (
    <div className="quiet">
      <Stack gap="condensed">
        <p className="eyebrow">The same question on a pending change</p>
        <p className="note">
          This practice change taught “{motif}”. An authored pending change asks the same reviewer question with no
          recorded outcome. You predict, run a bounded check, and keep what it shows.
        </p>
        <ul className="case-lines">
          {cases.map((related) => (
            <li key={related.key} className="case-line">
              <div>
                <p className="entry-title">{related.title}</p>
                <p className="note">{related.provenance}</p>
              </div>
              <InternalLink to={related.url}>Investigate →</InternalLink>
            </li>
          ))}
        </ul>
      </Stack>
    </div>
  )
}
