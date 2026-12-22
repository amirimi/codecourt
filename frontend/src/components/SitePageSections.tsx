import type {SitePageBlock, SitePageSection, SitePageSegment} from '../types'
import {InternalLink} from './InternalLink'
import {InlineCode} from './journey/InlineCode'

function SegmentText({segment}: {segment: SitePageSegment}) {
  const text = <InlineCode text={segment.text} />
  if (segment.href === null) return text
  if (segment.href.startsWith('/')) return <InternalLink to={segment.href}>{text}</InternalLink>
  return <a href={segment.href}>{text}</a>
}

function Block({block}: {block: SitePageBlock}) {
  switch (block.kind) {
    case 'paragraph':
      return (
        <p>
          {block.segments.map((segment, index) => (
            <SegmentText key={index} segment={segment} />
          ))}
        </p>
      )
    case 'code':
      return (
        <figure className="site-page-code">
          <figcaption className="mono">{block.label}</figcaption>
          <pre tabIndex={0}>
            <code>{block.code}</code>
          </pre>
        </figure>
      )
  }
}

/** The authored sections of a site page, in the words the server also writes into it. */
export function SitePageSections({sections}: {sections: SitePageSection[]}) {
  return (
    <>
      {sections.map((section, index) => (
        <section key={index} className="site-page-section" id={section.anchor ?? undefined}>
          {section.heading !== null && (
            <h2>
              <InlineCode text={section.heading} />
            </h2>
          )}
          {section.blocks.map((block, position) => (
            <Block key={position} block={block} />
          ))}
        </section>
      ))}
    </>
  )
}
