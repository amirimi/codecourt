import type {Journey} from '../../types'
import {InternalLink} from '../InternalLink'

/** A journey's language, as a link to the exercises in it when that language has a page. */
export function LanguageName({journey}: {journey: Journey}) {
  if (journey.language_page === null) return journey.language
  return <InternalLink to={journey.language_page.url}>{journey.language_page.label}</InternalLink>
}
