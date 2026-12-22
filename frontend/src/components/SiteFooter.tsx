import {MarkGithubIcon} from '@primer/octicons-react'
import {InternalLink} from './InternalLink'
import type {PublicationWidth} from './PageShell'

const OWNER = 'Amir Karimi'
const BLOG_URL = 'https://amirkarimi.substack.com'
const REPOSITORY_URL = 'https://github.com/amirimi/codecourt'
const FOUNDED = 2026

/** Who runs CodeCourt, how to reach them, and the rules. It closes every page except the ones where someone is working on code. */
export function SiteFooter({width}: {width: PublicationWidth}) {
  return (
    <footer className="site-footer" data-width={width}>
      <div className="site-footer-row">
        <p>
          © {FOUNDED} {OWNER}
        </p>
        <nav aria-label="Footer">
          <InternalLink to="/about">About us</InternalLink>
          <InternalLink to="/contact">Contact us</InternalLink>
          <InternalLink to="/privacy">Privacy</InternalLink>
          <InternalLink to="/terms">Terms</InternalLink>
          <a href={BLOG_URL}>
            Blog
          </a>
          <a href={REPOSITORY_URL} aria-label="CodeCourt on GitHub">
            <MarkGithubIcon size={16} />
          </a>
        </nav>
      </div>
    </footer>
  )
}
