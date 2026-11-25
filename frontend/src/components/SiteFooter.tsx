import {PageLayout} from '@primer/react'
import {InternalLink} from './InternalLink'

/** The way to About, at the foot of Home and Journeys. */
export function SiteFooter() {
  return (
    <PageLayout.Footer className="site-footer">
      <InternalLink to="/about">About</InternalLink>
    </PageLayout.Footer>
  )
}
