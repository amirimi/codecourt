import type {CaseLink} from '../../types'
import {InternalLink} from '../InternalLink'
import {InlineCode} from './InlineCode'

/** Every case of a journey by its public title. No title says how its change turned out. */
export function CaseLinks({cases}: {cases: CaseLink[]}) {
  return (
    <ul className="case-links">
      {cases.map((entry) => (
        <li key={entry.key}>
          <InternalLink to={entry.url}>
            <InlineCode text={entry.title} />
          </InternalLink>
        </li>
      ))}
    </ul>
  )
}
