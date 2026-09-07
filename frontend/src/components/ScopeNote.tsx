import type {Scope} from '../types'
import {InternalLink} from './InternalLink'

export function ScopeNote({scope}: {scope: Scope}) {
  if (!scope.active) return null
  return (
    <p className="scope-note">
      Scoped run · {scope.item_count} {scope.item_count === 1 ? 'item' : 'items'} in this set ·{' '}
      <InternalLink to={scope.archive_url}>view filters</InternalLink>
    </p>
  )
}
